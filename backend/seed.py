# -*- coding: utf-8 -*-
"""Initialise la base de demonstration.

    python seed.py            # complete ce qui manque (relancable sans doublon)
    python seed.py --reset    # vide les tables puis reconstruit tout

Contenu, conforme aux decisions d'equipe du 18/12/2026 :
  - 2 pieces   : Salon (1), Chambre (2)
  - 5 appareils: lampe + thermostat + television au salon,
                 lampe + thermostat a la chambre
  - 31 jours de releves de consommation horaires (pour /energy)
  - quelques alertes et deux automatisations d'exemple
"""

import argparse
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

import models
from database import SessionLocal, engine, init_db

ROOMS = [
    {"id": 1, "name": "Salon", "temperature": 21.5, "humidity": 45},
    {"id": 2, "name": "Chambre", "temperature": 19.0, "humidity": 50},
]

DEVICES = [
    {"id": 1, "room_id": 1, "name": "Lampe plafond", "type": "light",
     "state": "on", "value": 80, "unit": "%", "power_w": 12.5},
    {"id": 2, "room_id": 1, "name": "Thermostat", "type": "thermostat",
     "state": "on", "value": 21.5, "unit": "\u00b0C", "power_w": 1500},
    {"id": 3, "room_id": 1, "name": "T\u00e9l\u00e9vision", "type": "appliance",
     "state": "off", "value": None, "unit": None, "power_w": 90},
    {"id": 4, "room_id": 2, "name": "Lampe de chevet", "type": "light",
     "state": "off", "value": 60, "unit": "%", "power_w": 8},
    {"id": 5, "room_id": 2, "name": "Thermostat", "type": "thermostat",
     "state": "on", "value": 19.0, "unit": "\u00b0C", "power_w": 1000},
]

# Rapport cyclique : part de l'heure pendant laquelle l'appareil tire vraiment
# du courant, selon l'heure du jour (index 0 = minuit).
# Les thermostats ne chauffent que par intermittence, d'ou des valeurs basses
# malgre une puissance nominale elevee. Total vise : ~8 kWh/jour pour les 2 pieces.
USAGE_PROFILE = {
    1: [0, 0, 0, 0, 0, 0, .2, .6, .3, .1, .1, .1,
        .1, .1, .1, .1, .4, .9, 1., 1., 1., .8, .3, .1],   # lampe salon
    2: [.10, .10, .10, .10, .10, .12, .18, .20, .12, .08, .06, .06,
        .06, .06, .06, .08, .12, .16, .18, .18, .16, .14, .12, .10],  # thermo salon
    3: [0, 0, 0, 0, 0, 0, 0, .2, .1, 0, 0, .1,
        .3, .2, .1, .1, .2, .5, .9, 1., 1., .9, .4, .1],   # television
    4: [0, 0, 0, 0, 0, 0, .3, .4, .1, 0, 0, 0,
        0, 0, 0, 0, 0, .2, .5, .7, .9, 1., .6, .2],        # lampe chambre
    5: [.12, .12, .12, .12, .12, .14, .14, .10, .04, .02, .02, .02,
        .02, .02, .02, .02, .04, .06, .08, .10, .14, .16, .14, .12],  # thermo chambre
}

ALERTS = [
    {"level": "warning", "message": "Temp\u00e9rature anormale au Salon (28.4 \u00b0C)",
     "room_id": 1, "device_id": None, "hours_ago": 3, "read": False},
    {"level": "info", "message": "Lampe de chevet allum\u00e9e plus de 6 h",
     "room_id": 2, "device_id": 4, "hours_ago": 12, "read": False},
    {"level": "critical", "message": "Consommation du Salon au-dessus du seuil",
     "room_id": 1, "device_id": 2, "hours_ago": 26, "read": True},
    {"level": "info", "message": "Humidit\u00e9 de la Chambre revenue \u00e0 la normale",
     "room_id": 2, "device_id": None, "hours_ago": 50, "read": True},
]

AUTOMATIONS = [
    {"name": "Extinction du salon", "enabled": True,
     "trigger": {"type": "time", "at": "23:00"},
     "action": {"device_id": 1, "state": "off"}},
    {"name": "Coupure TV si salon trop chaud", "enabled": False,
     "trigger": {"type": "temperature", "room_id": 1,
                 "operator": "above", "threshold": 24},
     "action": {"device_id": 3, "state": "off"}},
]

DAYS_OF_HISTORY = 31


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def reset(db) -> None:
    for table in (models.EnergyReading, models.Alert,
                  models.Automation, models.Device, models.Room):
        db.execute(delete(table))
    db.commit()
    print("tables vid\u00e9es")


def seed_rooms(db) -> int:
    created = 0
    for data in ROOMS:
        if db.scalar(select(models.Room).where(models.Room.name == data["name"])):
            continue
        db.add(models.Room(**data))
        created += 1
    db.commit()
    return created


# Depuis combien d'heures les appareils allumes le sont, dans le jeu de demo.
# La lampe du salon depasse 8 h volontairement : la regle d'alerte
# "allume depuis plus de 8 h" a ainsi un cas vivant des le premier lancement.
ON_SINCE_HOURS = {1: 9, 2: 3, 5: 5}


def seed_devices(db) -> int:
    created = 0
    now = utcnow()
    for data in DEVICES:
        exists = db.scalar(
            select(models.Device).where(
                models.Device.room_id == data["room_id"],
                models.Device.name == data["name"],
            )
        )
        if exists:
            continue
        heures = ON_SINCE_HOURS.get(data["id"])
        on_since = (
            now - timedelta(hours=heures)
            if heures is not None and data["state"] == "on"
            else None
        )
        db.add(models.Device(**data, on_since=on_since))
        created += 1
    db.commit()
    return created


def seed_energy(db) -> int:
    """Genere les releves horaires manquants sur les DAYS_OF_HISTORY derniers jours."""
    rng = random.Random(42)  # graine fixe : meme jeu de donnees pour toute l'equipe
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(days=DAYS_OF_HISTORY)

    existing = {
        (device_id, t)
        for device_id, t in db.execute(
            select(models.EnergyReading.device_id, models.EnergyReading.t)
            .where(models.EnergyReading.t >= start)
        ).all()
    }

    devices = db.scalars(select(models.Device)).all()
    rows = []
    for device in devices:
        profile = USAGE_PROFILE.get(device.id)
        if profile is None:
            continue
        kwh_full_hour = device.power_w / 1000.0
        t = start
        while t < now:
            if (device.id, t) not in existing:
                share = profile[t.hour] * rng.uniform(0.85, 1.15)
                kwh = round(kwh_full_hour * min(share, 1.0), 4)
                if kwh > 0:
                    rows.append(
                        models.EnergyReading(device_id=device.id, t=t, kwh=kwh)
                    )
            t += timedelta(hours=1)

    db.add_all(rows)
    db.commit()
    return len(rows)


def seed_alerts(db) -> int:
    created = 0
    now = utcnow()
    for data in ALERTS:
        exists = db.scalar(
            select(models.Alert).where(models.Alert.message == data["message"])
        )
        if exists:
            continue
        db.add(models.Alert(
            level=data["level"],
            message=data["message"],
            room_id=data["room_id"],
            device_id=data["device_id"],
            created_at=now - timedelta(hours=data["hours_ago"]),
            read=data["read"],
        ))
        created += 1
    db.commit()
    return created


def seed_automations(db) -> int:
    created = 0
    for data in AUTOMATIONS:
        exists = db.scalar(
            select(models.Automation).where(models.Automation.name == data["name"])
        )
        if exists:
            continue
        db.add(models.Automation(**data))
        created += 1
    db.commit()
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialise la base SmartHome.")
    parser.add_argument("--reset", action="store_true",
                        help="vide les tables avant de reconstruire")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        if args.reset:
            reset(db)
        print(f"pieces ajout\u00e9es          : {seed_rooms(db)}")
        print(f"appareils ajout\u00e9s       : {seed_devices(db)}")
        print(f"relev\u00e9s d'\u00e9nergie ajout\u00e9s: {seed_energy(db)}")
        print(f"alertes ajout\u00e9es        : {seed_alerts(db)}")
        print(f"automatisations ajout\u00e9es: {seed_automations(db)}")
        print(f"\nbase pr\u00eate : {engine.url.database}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
