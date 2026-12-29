"""Tests de la logique du simulateur, sans API (python -m pytest tests -q)."""

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from anomalies import AnomalyDetector  # noqa: E402
from automations import AutomationEngine, time_trigger_crossed  # noqa: E402
from physics import (EnergyAccumulator, SimClock, device_kwh,  # noqa: E402
                     next_temperature, room_heating)

T0 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)
NO_NOISE = random.Random(0)


def local(hour: int, minute: int = 0) -> datetime:
    """Une heure locale de la machine, comme le voit le déclencheur horaire."""
    return datetime(2026, 12, 29, hour, minute).astimezone()


# --- horloge ---------------------------------------------------------------
def test_mode_accelere_une_heure_par_tour():
    clock = SimClock(fast=True, loop_interval_s=2.5, sim_seconds_per_tick=3600, start=T0)
    for _ in range(24):
        clock.advance()
    assert clock.now - T0 == timedelta(days=1)


def test_to_sim_multiplie_le_temps_apres_le_lancement():
    clock = SimClock(fast=True, loop_interval_s=2.5, sim_seconds_per_tick=3600, start=T0)
    assert clock.to_sim(T0 - timedelta(hours=9)) == T0 - timedelta(hours=9)
    # 10 s réelles = 4 h simulées (facteur 1440)
    assert clock.to_sim(T0 + timedelta(seconds=10)) == T0 + timedelta(hours=4)


# --- température -----------------------------------------------------------
def test_chauffage_monte_vers_la_consigne_sans_la_depasser(monkeypatch):
    monkeypatch.setattr(config, "TEMP_NOISE_C", 0.0)
    assert next_temperature(20.0, True, 21.0, hours=1, rng=NO_NOISE) == 21.0
    assert next_temperature(20.0, True, 30.0, hours=1, rng=NO_NOISE) == 21.5


def test_sans_chauffage_la_piece_refroidit(monkeypatch):
    monkeypatch.setattr(config, "TEMP_NOISE_C", 0.0)
    assert next_temperature(20.0, False, None, hours=2, rng=NO_NOISE) == 19.0
    assert next_temperature(10.2, False, None, hours=2, rng=NO_NOISE) == config.OUTDOOR_TEMP_C


def test_room_heating_lit_le_thermostat_de_la_piece():
    devices = [
        {"room_id": 1, "type": "light", "state": "on", "value": 80},
        {"room_id": 1, "type": "thermostat", "state": "on", "value": 22},
        {"room_id": 2, "type": "thermostat", "state": "off", "value": 19},
    ]
    assert room_heating(devices, 1) == (True, 22)
    assert room_heating(devices, 2) == (False, None)


# --- énergie ---------------------------------------------------------------
def test_un_releve_par_heure_terminee():
    acc = EnergyAccumulator()
    acc.add(T0 + timedelta(minutes=10), 1, 0.2)
    acc.add(T0 + timedelta(minutes=50), 1, 0.3)
    assert acc.pop_finished(T0 + timedelta(minutes=59)) == []
    finished = acc.pop_finished(T0 + timedelta(hours=1, minutes=1))
    assert finished == [(T0, {1: 0.5})]
    assert device_kwh(1500, 1) == 1.5


# --- automatisations -------------------------------------------------------
def test_declencheur_horaire():
    assert time_trigger_crossed("23:00", local(22, 30), local(23, 0))
    assert not time_trigger_crossed("23:00", local(23, 0), local(23, 30))
    assert not time_trigger_crossed("23:00", local(21), local(22))


def test_declencheur_temperature_au_franchissement_seulement():
    engine = AutomationEngine()
    auto = {"id": 1, "name": "Coupure", "enabled": True,
            "trigger": {"type": "temperature", "room_id": 1, "operator": "above", "threshold": 24},
            "action": {"device_id": 3, "state": "off"}}
    froid = {1: {"id": 1, "temperature": 22}}
    chaud = {1: {"id": 1, "temperature": 25}}
    assert engine.due([auto], froid, T0, T0) == []
    assert engine.due([auto], chaud, T0, T0) == [auto]
    assert engine.due([auto], chaud, T0, T0) == []      # toujours chaud : pas de répétition
    engine.due([auto], froid, T0, T0)
    assert engine.due([auto], chaud, T0, T0) == [auto]  # re-franchi : redéclenche


def test_automatisation_desactivee_ne_se_declenche_pas():
    engine = AutomationEngine()
    auto = {"id": 2, "name": "Off", "enabled": False,
            "trigger": {"type": "time", "at": "23:00"},
            "action": {"device_id": 1, "state": "off"}}
    assert engine.due([auto], {}, local(22), local(23)) == []


# --- anomalies -------------------------------------------------------------
def test_alerte_temperature_une_seule_fois_tant_que_ca_dure():
    detector = AnomalyDetector()
    salon = {"id": 1, "name": "Salon", "temperature": 28.5}
    assert len(detector.check_rooms([salon])) == 1
    assert detector.check_rooms([salon]) == []
    salon["temperature"] = 22
    detector.check_rooms([salon])
    salon["temperature"] = 29
    assert detector.check_rooms([salon])[0]["level"] == "critical"


def test_alerte_equipement_allume_plus_de_8h():
    detector = AnomalyDetector()
    lampe = {"id": 1, "room_id": 1, "name": "Lampe plafond", "state": "on",
             "on_since": "2026-12-29T01:00:00Z"}
    alerts = detector.check_devices([lampe], T0, to_sim=lambda t: t, room_names={1: "Salon"})
    assert len(alerts) == 1 and alerts[0]["device_id"] == 1
    assert "Lampe plafond (Salon)" in alerts[0]["message"]
    lampe["on_since"] = "2026-12-29T05:00:00Z"
    assert AnomalyDetector().check_devices([lampe], T0, to_sim=lambda t: t) == []


def test_alerte_pic_de_consommation():
    detector = AnomalyDetector()
    assert detector.check_energy_hour(T0, 1.0) == []
    assert len(detector.check_energy_hour(T0, 2.6)) == 1
