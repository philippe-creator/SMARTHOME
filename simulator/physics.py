"""Le modèle de la maison : horloge simulée, température, consommation.

Fonctions pures, sans HTTP : on peut les tester sans lancer l'API.
"""

import random
from datetime import datetime, timedelta, timezone

import config


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def floor_hour(value: datetime) -> datetime:
    return value.replace(minute=0, second=0, microsecond=0)


# ==========================================================================
# Horloge simulée
# ==========================================================================
class SimClock:
    """Le temps de la maison simulée.

    Mode normal : il suit l'heure réelle.
    Mode accéléré : il avance d'un pas fixe à chaque tour (1 h par défaut).
    """

    def __init__(self, fast: bool, loop_interval_s: float,
                 sim_seconds_per_tick: float, start: datetime | None = None):
        self.fast = fast
        self.real_start = start or utcnow()
        self.now = self.real_start
        self.step = timedelta(seconds=sim_seconds_per_tick)
        # Combien de secondes simulées pour une seconde réelle.
        self.factor = sim_seconds_per_tick / loop_interval_s if fast else 1.0

    def advance(self) -> tuple[datetime, datetime]:
        """Passe au tour suivant. Renvoie (début, fin) du tour en temps simulé."""
        previous = self.now
        self.now = previous + self.step if self.fast else utcnow()
        return previous, self.now

    def to_sim(self, real_time: datetime) -> datetime:
        """Convertit une date réelle posée par l'API (ex. on_since) en temps simulé.

        Avant le lancement du simulateur, rien ne change ; après, le temps
        écoulé est multiplié par le facteur d'accélération.
        """
        if real_time <= self.real_start:
            return real_time
        return self.real_start + (real_time - self.real_start) * self.factor


# ==========================================================================
# Température et humidité
# ==========================================================================
def next_temperature(current: float, heating_on: bool, setpoint: float | None,
                     hours: float, rng: random.Random = random) -> float:
    """Température de la pièce après `hours` heures simulées.

    Chauffage allumé : monte vers la consigne du thermostat sans la dépasser.
    Chauffage éteint : redescend vers la température extérieure.
    """
    if heating_on and setpoint is not None and current < setpoint:
        temp = min(setpoint, current + config.HEAT_GAIN_PER_HOUR * hours)
    elif heating_on and setpoint is not None:
        temp = current  # consigne atteinte : le thermostat la maintient
    else:
        temp = max(config.OUTDOOR_TEMP_C, current - config.HEAT_LOSS_PER_HOUR * hours)
    temp += rng.uniform(-config.TEMP_NOISE_C, config.TEMP_NOISE_C)
    return round(temp, 3)


def next_humidity(current: float, rng: random.Random = random) -> float:
    value = current + rng.uniform(-config.HUMIDITY_NOISE, config.HUMIDITY_NOISE)
    return round(min(config.HUMIDITY_MAX, max(config.HUMIDITY_MIN, value)), 2)


def room_heating(devices: list[dict], room_id: int) -> tuple[bool, float | None]:
    """(chauffage allumé ?, consigne) pour une pièce, d'après ses thermostats."""
    for device in devices:
        if device["room_id"] == room_id and device["type"] == "thermostat":
            if device["state"] == "on":
                return True, device.get("value")
    return False, None


# ==========================================================================
# Consommation
# ==========================================================================
def device_kwh(power_w: float, hours: float) -> float:
    return power_w / 1000.0 * hours


class EnergyAccumulator:
    """Cumule la consommation par équipement et par heure simulée.

    Le contrat prévoit un point par heure : on n'envoie un relevé que quand
    l'heure est terminée, plutôt qu'un relevé toutes les 5 secondes.
    """

    def __init__(self):
        # {heure: {device_id: kwh}}
        self.buckets: dict[datetime, dict[int, float]] = {}

    def add(self, hour: datetime, device_id: int, kwh: float) -> None:
        bucket = self.buckets.setdefault(floor_hour(hour), {})
        bucket[device_id] = bucket.get(device_id, 0.0) + kwh

    def pop_finished(self, now: datetime) -> list[tuple[datetime, dict[int, float]]]:
        """Retire et renvoie les heures terminées (antérieures à l'heure de `now`)."""
        current = floor_hour(now)
        finished = sorted(h for h in self.buckets if h < current)
        return [(h, self.buckets.pop(h)) for h in finished]

    def pop_all(self) -> list[tuple[datetime, dict[int, float]]]:
        """Tout vider, à l'arrêt du simulateur (heure en cours comprise)."""
        items = sorted(self.buckets.items())
        self.buckets.clear()
        return items
