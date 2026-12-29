"""Détection d'anomalies -> création d'alertes via POST /alerts.

Trois règles (seuils dans config.py) :
- pièce au-dessus de ALERT_TEMP_MAX_C            -> critical
- équipement allumé depuis plus de ALERT_DEVICE_ON_MAX_H -> warning
- consommation sur une heure au-dessus de ALERT_ENERGY_PEAK_KWH -> warning

Une anomalie ne crée qu'une alerte tant qu'elle dure : elle peut se
redéclencher seulement après être revenue à la normale.
"""

from datetime import datetime

import config
from api_client import parse_iso


class AnomalyDetector:
    def __init__(self):
        self._active: set[tuple] = set()

    def _edge(self, key: tuple, condition: bool) -> bool:
        """Vrai uniquement quand l'anomalie `key` commence."""
        if condition and key not in self._active:
            self._active.add(key)
            return True
        if not condition:
            self._active.discard(key)
        return False

    def check_rooms(self, rooms: list[dict]) -> list[dict]:
        alerts = []
        for room in rooms:
            hot = room["temperature"] > config.ALERT_TEMP_MAX_C
            if self._edge(("temp", room["id"]), hot):
                alerts.append({
                    "level": "critical",
                    "message": f"Température anormale : {room['name']} à "
                               f"{room['temperature']:.1f} °C (seuil {config.ALERT_TEMP_MAX_C:.0f} °C)",
                    "room_id": room["id"],
                    "device_id": None,
                })
        return alerts

    def check_devices(self, devices: list[dict], sim_now: datetime, to_sim,
                      room_names: dict[int, str] | None = None) -> list[dict]:
        """`to_sim` convertit on_since (heure réelle) en temps simulé.
        `room_names` sert à distinguer deux équipements de même nom."""
        room_names = room_names or {}
        alerts = []
        for device in devices:
            on_since = parse_iso(device.get("on_since"))
            hours_on = 0.0
            if device["state"] == "on" and on_since is not None:
                hours_on = (sim_now - to_sim(on_since)).total_seconds() / 3600
            too_long = hours_on > config.ALERT_DEVICE_ON_MAX_H
            if self._edge(("on_too_long", device["id"]), too_long):
                room = room_names.get(device["room_id"])
                label = f"{device['name']} ({room})" if room else device["name"]
                alerts.append({
                    "level": "warning",
                    "message": f"{label} allumé(e) depuis plus de "
                               f"{config.ALERT_DEVICE_ON_MAX_H} h ({hours_on:.0f} h)",
                    "room_id": device["room_id"],
                    "device_id": device["id"],
                })
        return alerts

    def check_energy_hour(self, hour: datetime, total_kwh: float) -> list[dict]:
        peak = total_kwh > config.ALERT_ENERGY_PEAK_KWH
        if self._edge(("peak",), peak):
            local = hour.astimezone().strftime("%Hh")
            return [{
                "level": "warning",
                "message": f"Pic de consommation : {total_kwh:.2f} kWh sur l'heure de {local} "
                           f"(seuil {config.ALERT_ENERGY_PEAK_KWH} kWh)",
                "room_id": None,
                "device_id": None,
            }]
        return []
