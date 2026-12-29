"""Moteur d'automatisations.

Les automatisations sont lues à chaque tour via GET /automations (jamais de
copie locale) : une automatisation créée ou désactivée depuis le front est
prise en compte au tour suivant.

Deux déclencheurs (docs/api.md) :
- {"type": "time", "at": "23:00"}  -> heure locale de la maison simulée
- {"type": "temperature", "room_id": 1, "operator": "above", "threshold": 24}
"""

from datetime import datetime, time, timedelta


def time_trigger_crossed(at: str, start: datetime, end: datetime) -> bool:
    """Vrai si l'heure `at` (HH:MM, heure locale) tombe dans ]start, end]."""
    hours, minutes = (int(part) for part in at.split(":"))
    local_start = start.astimezone()
    local_end = end.astimezone()
    day = local_start.date()
    while day <= local_end.date():
        moment = datetime.combine(day, time(hours, minutes)).astimezone()
        if local_start < moment <= local_end:
            return True
        day += timedelta(days=1)
    return False


def temperature_condition(trigger: dict, rooms_by_id: dict[int, dict]) -> bool | None:
    """État de la condition de température, ou None si la pièce est inconnue."""
    room = rooms_by_id.get(trigger["room_id"])
    if room is None:
        return None
    if trigger["operator"] == "above":
        return room["temperature"] > trigger["threshold"]
    return room["temperature"] < trigger["threshold"]


class AutomationEngine:
    def __init__(self):
        # Dernier état connu de chaque condition de température, pour ne
        # déclencher qu'au franchissement du seuil et pas à chaque tour.
        self._last_condition: dict[int, bool] = {}

    def due(self, automations: list[dict], rooms_by_id: dict[int, dict],
            start: datetime, end: datetime) -> list[dict]:
        """Automatisations à déclencher sur le tour ]start, end]."""
        to_run = []
        seen = set()
        for automation in automations:
            auto_id = automation["id"]
            seen.add(auto_id)
            trigger = automation["trigger"]

            if trigger["type"] == "time":
                if automation["enabled"] and time_trigger_crossed(trigger["at"], start, end):
                    to_run.append(automation)

            elif trigger["type"] == "temperature":
                condition = temperature_condition(trigger, rooms_by_id)
                if condition is None:
                    continue
                was_true = self._last_condition.get(auto_id, False)
                self._last_condition[auto_id] = condition
                if automation["enabled"] and condition and not was_true:
                    to_run.append(automation)

        # Oublier les automatisations supprimées.
        for auto_id in list(self._last_condition):
            if auto_id not in seen:
                del self._last_condition[auto_id]
        return to_run
