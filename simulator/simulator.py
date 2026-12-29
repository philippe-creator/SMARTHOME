"""Simulateur SmartHome : rend la maison vivante.

À chaque tour (toutes les 5 s, ou 2,5 s en mode accéléré) :
  1. lit l'état réel via GET /rooms et GET /devices (jamais de copie locale)
  2. fait dériver la température et l'humidité  -> PATCH /rooms/{id}
  3. cumule la conso des équipements allumés    -> POST /energy/readings (1 point/heure)
  4. exécute les automatisations                -> PATCH /devices/{id}
  5. détecte les anomalies                      -> POST /alerts

Lancement :
  python simulator.py          mode normal
  python simulator.py --fast   mode accéléré : une journée en une minute
"""

import argparse
import logging
import sys

from apscheduler.schedulers.blocking import BlockingScheduler

import config
from anomalies import AnomalyDetector
from api_client import ApiClient, ApiError
from automations import AutomationEngine
from physics import (EnergyAccumulator, SimClock, device_kwh, floor_hour,
                     next_humidity, next_temperature, room_heating)

log = logging.getLogger("simulator")


class Simulator:
    def __init__(self, api: ApiClient, clock: SimClock):
        self.api = api
        self.clock = clock
        self.energy = EnergyAccumulator()
        self.automations = AutomationEngine()
        self.anomalies = AnomalyDetector()

    # ----------------------------------------------------------------------
    def tick(self) -> None:
        """Un tour de simulation. Une erreur d'API n'arrête pas la boucle."""
        start, end = self.clock.advance()
        hours = (end - start).total_seconds() / 3600
        try:
            rooms = self.api.get_rooms()
            devices = self.api.get_devices()

            rooms = self._update_rooms(rooms, devices, hours)
            self._record_energy(devices, start, end, hours)
            devices = self._run_automations(rooms, devices, start, end)
            self._detect_anomalies(rooms, devices, end)
        except ApiError as exc:
            log.warning("tour ignoré : %s", exc)

    # ----------------------------------------------------------------------
    def _update_rooms(self, rooms: list[dict], devices: list[dict], hours: float) -> list[dict]:
        updated = []
        for room in rooms:
            heating, setpoint = room_heating(devices, room["id"])
            temperature = next_temperature(room["temperature"], heating, setpoint, hours)
            humidity = next_humidity(room["humidity"])
            updated.append(self.api.patch_room(room["id"], temperature, humidity))
        summary = " | ".join(
            f"{r['name']} {r['temperature']:.2f} °C {r['humidity']:.0f} %" for r in updated
        )
        log.info("[%s] %s", self._sim_label(), summary)
        return updated

    def _record_energy(self, devices: list[dict], start, end, hours: float) -> None:
        for device in devices:
            if device["state"] == "on":
                self.energy.add(start, device["id"], device_kwh(device["power_w"], hours))
        self._flush_energy(self.energy.pop_finished(end))

    def _flush_energy(self, finished) -> None:
        for hour, per_device in finished:
            for device_id, kwh in per_device.items():
                self.api.post_energy_reading(device_id, hour, kwh)
            total = sum(per_device.values())
            log.info("relevé envoyé : %s -> %.3f kWh",
                     hour.astimezone().strftime("%d/%m %Hh"), total)
            for alert in self.anomalies.check_energy_hour(hour, total):
                self._send_alert(alert)

    def _run_automations(self, rooms, devices, start, end) -> list[dict]:
        automations = self.api.get_automations()
        rooms_by_id = {room["id"]: room for room in rooms}
        devices_by_id = {device["id"]: device for device in devices}

        for automation in self.automations.due(automations, rooms_by_id, start, end):
            action = automation["action"]
            device = devices_by_id.get(action["device_id"])
            if device is None:
                log.warning("automatisation '%s' : équipement %s introuvable",
                            automation["name"], action["device_id"])
                continue
            if device["state"] == action["state"]:
                log.info("automatisation '%s' : %s déjà %s, rien à faire",
                         automation["name"], device["name"], action["state"])
                continue
            devices_by_id[device["id"]] = self.api.patch_device(device["id"], action["state"])
            log.info("automatisation '%s' -> %s %s",
                     automation["name"], device["name"], action["state"])
            room = rooms_by_id.get(device["room_id"], {}).get("name", "")
            self._send_alert({
                "level": "info",
                "message": f"Automatisation « {automation['name']} » : "
                           f"{device['name']} ({room}) passé(e) à {action['state']}",
                "room_id": device["room_id"],
                "device_id": device["id"],
            })
        return list(devices_by_id.values())

    def _detect_anomalies(self, rooms, devices, now) -> None:
        alerts = self.anomalies.check_rooms(rooms)
        room_names = {room["id"]: room["name"] for room in rooms}
        alerts += self.anomalies.check_devices(devices, now, self.clock.to_sim, room_names)
        for alert in alerts:
            self._send_alert(alert)

    def _send_alert(self, alert: dict) -> None:
        self.api.post_alert(**alert)
        log.info("ALERTE %s : %s", alert["level"], alert["message"])

    # ----------------------------------------------------------------------
    def stop(self) -> None:
        """À l'arrêt : envoyer la conso de l'heure en cours pour ne rien perdre."""
        try:
            self._flush_energy(self.energy.pop_all())
        except ApiError as exc:
            log.warning("relevés de fin non envoyés : %s", exc)

    def _sim_label(self) -> str:
        return self.clock.now.astimezone().strftime("%d/%m %H:%M")


# ==========================================================================
def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Simulateur de la maison SmartHome")
    parser.add_argument("--fast", action="store_true",
                        help="mode accéléré : une journée simulée en une minute")
    parser.add_argument("--api", default=config.API_URL,
                        help=f"adresse de l'API (défaut : {config.API_URL})")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    # APScheduler est bavard à chaque exécution : on ne garde que ses avertissements.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)

    fast = args.fast or config.ACCELERATED
    interval = config.FAST_LOOP_INTERVAL_S if fast else config.LOOP_INTERVAL_S
    sim_step = config.FAST_SIM_SECONDS_PER_TICK if fast else config.LOOP_INTERVAL_S

    api = ApiClient(args.api)
    try:
        health = api.health()
    except ApiError as exc:
        log.error("%s\nLance d'abord l'API : cd backend puis python -m uvicorn main:app --reload", exc)
        return 1
    log.info("API OK (%s pièces, %s équipements) - mode %s, un tour toutes les %s s",
             health["rooms"], health["devices"], "ACCÉLÉRÉ" if fast else "normal", interval)

    simulator = Simulator(api, SimClock(fast, interval, sim_step))
    scheduler = BlockingScheduler()
    scheduler.add_job(simulator.tick, "interval", seconds=interval,
                      max_instances=1, coalesce=True, id="tick")
    simulator.tick()  # premier tour tout de suite, sans attendre l'intervalle
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        simulator.stop()
        log.info("simulateur arrêté")
    return 0


if __name__ == "__main__":
    sys.exit(main())
