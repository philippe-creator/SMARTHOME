# -*- coding: utf-8 -*-
"""Tests du contrat d'API SmartHome."""

import pytest


# --------------------------------------------------------------------- base
def test_tables_creees(seeded):
    import sqlite3

    con = sqlite3.connect(seeded)
    tables = {row[0] for row in con.execute(
        "select name from sqlite_master where type='table'"
    )}
    assert {"rooms", "devices", "alerts",
            "automations", "energy_readings"} <= tables


def test_seed_contenu(client):
    assert client.get("/health").json() == {
        "status": "ok", "rooms": 2, "devices": 5
    }


def test_seed_relancable(seeded):
    """Relancer le seed ne cree pas de doublon."""
    from database import SessionLocal
    import seed

    db = SessionLocal()
    try:
        assert seed.seed_rooms(db) == 0
        assert seed.seed_devices(db) == 0
        assert seed.seed_alerts(db) == 0
        assert seed.seed_automations(db) == 0
    finally:
        db.close()


# -------------------------------------------------------------------- pieces
def test_get_rooms(client):
    rooms = client.get("/rooms").json()
    assert [r["name"] for r in rooms] == ["Salon", "Chambre"]
    assert set(rooms[0]) == {"id", "name", "temperature", "humidity"}


def test_get_room_avec_devices(client):
    room = client.get("/rooms/1").json()
    assert room["name"] == "Salon"
    assert len(room["devices"]) == 3
    assert {d["name"] for d in room["devices"]} == {
        "Lampe plafond", "Thermostat", "T\u00e9l\u00e9vision"
    }


def test_get_room_inconnue(client):
    reponse = client.get("/rooms/999")
    assert reponse.status_code == 404
    assert reponse.json() == {"detail": "Room not found"}


# --------------------------------------------------------------- equipements
def test_get_devices_et_champs_du_contrat(client):
    devices = client.get("/devices").json()
    assert len(devices) == 5
    assert set(devices[0]) == {
        "id", "room_id", "name", "type", "state", "value", "unit", "power_w",
        "on_since",          # ajoute le 23/12/2026, valide par l'equipe
    }


def test_filtre_room_id(client):
    assert len(client.get("/devices", params={"room_id": 2}).json()) == 2
    assert client.get("/devices", params={"room_id": 999}).json() == []


def test_get_device_inconnu(client):
    assert client.get("/devices/999").status_code == 404


def test_patch_device_renvoie_objet_complet(client):
    avant = client.get("/devices/3").json()
    assert avant["state"] == "off"

    apres = client.patch("/devices/3", json={"state": "on"})
    assert apres.status_code == 200
    corps = apres.json()
    assert corps["state"] == "on"
    assert set(corps) == set(avant)          # objet complet, pas un fragment
    assert corps["name"] == "T\u00e9l\u00e9vision"

    client.patch("/devices/3", json={"state": "off"})


def test_patch_device_value(client):
    corps = client.patch("/devices/1", json={"value": 42}).json()
    assert corps["value"] == 42
    client.patch("/devices/1", json={"value": 80})


def test_patch_device_pourcentage_hors_bornes(client):
    reponse = client.patch("/devices/1", json={"value": 150})
    assert reponse.status_code == 400


def test_patch_device_corps_vide(client):
    assert client.patch("/devices/1", json={}).status_code == 400


def test_patch_device_etat_invalide(client):
    assert client.patch("/devices/1", json={"state": "maybe"}).status_code == 422


def test_patch_device_inconnu(client):
    assert client.patch("/devices/999", json={"state": "on"}).status_code == 404


def test_persistance_apres_redemarrage(client, seeded):
    """La modification doit survivre a un nouveau moteur SQLAlchemy."""
    client.patch("/devices/4", json={"state": "on"})

    import sqlite3
    con = sqlite3.connect(seeded)
    etat = con.execute("select state from devices where id=4").fetchone()[0]
    con.close()
    assert etat == "on"

    client.patch("/devices/4", json={"state": "off"})


# ------------------------------------------------------------------- energie
@pytest.mark.parametrize("period", ["day", "week", "month"])
def test_energy_periodes(client, period):
    corps = client.get("/energy", params={"period": period}).json()
    assert corps["period"] == period
    assert corps["unit"] == "kWh"
    assert corps["total"] > 0
    assert len(corps["points"]) > 0
    assert set(corps["points"][0]) == {"t", "value"}
    assert corps["points"][0]["t"].endswith("Z")


def test_energy_croissant_avec_la_periode(client):
    jour = client.get("/energy", params={"period": "day"}).json()["total"]
    semaine = client.get("/energy", params={"period": "week"}).json()["total"]
    mois = client.get("/energy", params={"period": "month"}).json()["total"]
    assert jour < semaine < mois


def test_energy_points_ordonnes(client):
    points = client.get("/energy", params={"period": "week"}).json()["points"]
    assert [p["t"] for p in points] == sorted(p["t"] for p in points)


def test_energy_periode_invalide(client):
    assert client.get("/energy", params={"period": "year"}).status_code == 422


# ------------------------------------------------------------------- alertes
def test_get_alerts(client):
    alertes = client.get("/alerts").json()
    assert len(alertes) == 4
    assert set(alertes[0]) == {
        "id", "level", "message", "room_id", "device_id", "created_at", "read"
    }
    assert alertes[0]["created_at"].endswith("Z")


def test_filtre_alertes_non_lues(client):
    non_lues = client.get("/alerts", params={"read": "false"}).json()
    assert non_lues and all(a["read"] is False for a in non_lues)


def test_patch_alert_marque_lue(client):
    cible = client.get("/alerts", params={"read": "false"}).json()[0]
    corps = client.patch(f"/alerts/{cible['id']}", json={"read": True}).json()
    assert corps["read"] is True
    client.patch(f"/alerts/{cible['id']}", json={"read": False})


def test_patch_alert_inconnue(client):
    assert client.patch("/alerts/999", json={"read": True}).status_code == 404


# ------------------------------------------------------------ automatisations
def test_crud_automations(client):
    depart = len(client.get("/automations").json())

    creation = client.post("/automations", json={
        "name": "Test nuit",
        "trigger": {"type": "time", "at": "22:30"},
        "action": {"device_id": 1, "state": "off"},
    })
    assert creation.status_code == 201
    auto = creation.json()
    assert auto["enabled"] is True
    assert auto["trigger"] == {"type": "time", "at": "22:30"}

    desactivee = client.patch(f"/automations/{auto['id']}", json={"enabled": False})
    assert desactivee.json()["enabled"] is False

    assert len(client.get("/automations").json()) == depart + 1

    assert client.delete(f"/automations/{auto['id']}").status_code == 204
    assert len(client.get("/automations").json()) == depart
    assert client.delete(f"/automations/{auto['id']}").status_code == 404


def test_automation_trigger_temperature(client):
    creation = client.post("/automations", json={
        "name": "Test temperature",
        "trigger": {"type": "temperature", "room_id": 1,
                    "operator": "above", "threshold": 24},
        "action": {"device_id": 3, "state": "off"},
    })
    assert creation.status_code == 201
    client.delete(f"/automations/{creation.json()['id']}")


def test_automation_refuse_cible_inconnue(client):
    reponse = client.post("/automations", json={
        "name": "Cible fantome",
        "trigger": {"type": "time", "at": "10:00"},
        "action": {"device_id": 999, "state": "off"},
    })
    assert reponse.status_code == 400


def test_automation_refuse_heure_invalide(client):
    reponse = client.post("/automations", json={
        "name": "Heure fausse",
        "trigger": {"type": "time", "at": "25:99"},
        "action": {"device_id": 1, "state": "off"},
    })
    assert reponse.status_code == 422


def test_automation_inconnue(client):
    assert client.patch("/automations/999", json={"enabled": True}).status_code == 404


# ----------------------------------------------------------------------- CORS
def test_cors_front_autorise(client):
    reponse = client.get("/rooms", headers={"Origin": "http://localhost:5173"})
    assert reponse.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_preflight_patch(client):
    reponse = client.options("/devices/1", headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "PATCH",
    })
    assert reponse.status_code == 200
    assert "PATCH" in reponse.headers["access-control-allow-methods"]


def test_cors_origine_inconnue(client):
    reponse = client.get("/rooms", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in reponse.headers


# ------------------------------------- routes PROPOSEES (hors contrat v1)
def test_post_energy_reading_propose(client):
    """POST /energy/readings : absent de docs/api.md, en attente de validation."""
    from datetime import datetime, timedelta, timezone

    t = (datetime.now(timezone.utc) - timedelta(minutes=5)).replace(microsecond=0)
    avant = client.get("/energy", params={"period": "day"}).json()["total"]

    reponse = client.post("/energy/readings", json={
        "device_id": 1, "t": t.isoformat(), "kwh": 0.25,
    })
    assert reponse.status_code == 201
    assert reponse.json()["total"] > avant


def test_post_energy_reading_device_inconnu(client):
    from datetime import datetime, timezone

    reponse = client.post("/energy/readings", json={
        "device_id": 999,
        "t": datetime.now(timezone.utc).isoformat(),
        "kwh": 0.1,
    })
    assert reponse.status_code == 400


def test_post_alert_propose_puis_lecture(client):
    """POST /alerts : absent de docs/api.md, en attente de validation."""
    creation = client.post("/alerts", json={
        "level": "warning", "message": "Alerte de test lecture", "device_id": 2,
    })
    assert creation.status_code == 201
    identifiant = creation.json()["id"]

    assert any(a["id"] == identifiant for a in client.get("/alerts").json())


def test_post_alert_room_inconnue(client):
    reponse = client.post("/alerts", json={
        "level": "info", "message": "Piece fantome", "room_id": 999,
    })
    assert reponse.status_code == 400


# -------------------------------- PATCH /rooms/{id} (demande de Philippe)
def test_patch_room_temperature(client):
    """Le simulateur fait varier la temperature d'une piece."""
    corps = client.patch("/rooms/1", json={"temperature": 26.3}).json()
    assert corps["temperature"] == 26.3
    assert corps["name"] == "Salon"
    # Objet Room complet, pas un fragment.
    assert set(corps) == {"id", "name", "temperature", "humidity"}
    client.patch("/rooms/1", json={"temperature": 21.5})


def test_patch_room_humidite_seule(client):
    corps = client.patch("/rooms/2", json={"humidity": 62}).json()
    assert corps["humidity"] == 62
    assert corps["temperature"] == 19.0      # inchangee
    client.patch("/rooms/2", json={"humidity": 50})


def test_patch_room_les_deux(client):
    corps = client.patch("/rooms/1", json={
        "temperature": 24.0, "humidity": 55
    }).json()
    assert (corps["temperature"], corps["humidity"]) == (24.0, 55)
    client.patch("/rooms/1", json={"temperature": 21.5, "humidity": 45})


def test_patch_room_corps_vide(client):
    assert client.patch("/rooms/1", json={}).status_code == 400


def test_patch_room_inconnue(client):
    assert client.patch("/rooms/999", json={"temperature": 20}).status_code == 404


def test_patch_room_humidite_hors_bornes(client):
    assert client.patch("/rooms/1", json={"humidity": 150}).status_code == 422
    assert client.patch("/rooms/1", json={"humidity": -5}).status_code == 422


def test_patch_room_champ_inconnu_refuse(client):
    assert client.patch("/rooms/1", json={"name": "Cuisine"}).status_code == 422


def test_patch_room_declenche_automation_temperature(client):
    """Verifie le scenario complet : la piece chauffe au-dessus du seuil de
    l'automatisation existante (Salon > 24 C)."""
    autos = client.get("/automations").json()
    auto = next(a for a in autos if a["trigger"]["type"] == "temperature")
    seuil = auto["trigger"]["threshold"]

    corps = client.patch("/rooms/1", json={"temperature": seuil + 2}).json()
    assert corps["temperature"] > seuil      # le simulateur peut voir le depassement
    client.patch("/rooms/1", json={"temperature": 21.5})


# --------------------------------------- on_since (demande de Philippe)
def test_on_since_present_dans_device(client):
    device = client.get("/devices/1").json()
    assert "on_since" in device
    assert device["on_since"].endswith("Z")   # allume par le seed


def test_on_since_null_si_eteint(client):
    assert client.get("/devices/3").json()["on_since"] is None


def test_on_since_pose_a_l_allumage(client):
    assert client.get("/devices/3").json()["on_since"] is None
    corps = client.patch("/devices/3", json={"state": "on"}).json()
    assert corps["on_since"] is not None
    client.patch("/devices/3", json={"state": "off"})


def test_on_since_efface_a_l_extinction(client):
    client.patch("/devices/3", json={"state": "on"})
    assert client.patch("/devices/3", json={"state": "off"}).json()["on_since"] is None


def test_on_since_non_reinitialise_si_deja_allume(client):
    """Le piege : un 'on' sur un appareil deja allume ne doit pas remettre le
    compteur a zero, sinon la regle des 8 h ne se declenche jamais."""
    avant = client.get("/devices/1").json()["on_since"]
    apres = client.patch("/devices/1", json={"state": "on"}).json()["on_since"]
    assert apres == avant


def test_on_since_non_modifiable_par_le_client(client):
    """Champ en lecture seule : le backend seul le calcule."""
    reponse = client.patch("/devices/1", json={"on_since": "2026-01-01T00:00:00Z"})
    assert reponse.status_code == 422


def test_regle_8h_exploitable(client):
    """Le jeu de demo contient un appareil allume depuis plus de 8 h, pour que
    la regle d'alerte de Philippe ait un cas vivant."""
    from datetime import datetime, timezone

    device = client.get("/devices/1").json()
    allume_depuis = datetime.now(timezone.utc) - datetime.fromisoformat(
        device["on_since"].replace("Z", "+00:00")
    )
    assert allume_depuis.total_seconds() / 3600 > 8
