"""Toutes les requêtes HTTP vers l'API, au même endroit.

Le simulateur ne lit et n'écrit jamais la base directement : il passe par ici.
Formats : docs/api.md (contrat v2).
"""

from datetime import datetime, timezone

import requests

import config


class ApiError(Exception):
    """L'API est injoignable ou a répondu par une erreur."""


def iso_z(value: datetime) -> str:
    """Date -> ISO 8601 UTC avec le suffixe Z du contrat."""
    return value.astimezone(timezone.utc).replace(microsecond=0, tzinfo=None).isoformat() + "Z"


def parse_iso(value: str | None) -> datetime | None:
    """ISO 8601 du contrat ("...Z") -> datetime UTC avec fuseau."""
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class ApiClient:
    def __init__(self, base_url: str = config.API_URL, timeout: float = config.HTTP_TIMEOUT_S):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _request(self, method: str, path: str, json: dict | None = None):
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(method, url, json=json, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ApiError(f"{method} {path} : API injoignable ({exc.__class__.__name__})") from exc
        if response.status_code >= 400:
            raise ApiError(f"{method} {path} : {response.status_code} {response.text[:200]}")
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    # --- lecture -----------------------------------------------------------
    def health(self) -> dict:
        return self._request("GET", "/health")

    def get_rooms(self) -> list[dict]:
        return self._request("GET", "/rooms")

    def get_devices(self) -> list[dict]:
        return self._request("GET", "/devices")

    def get_automations(self) -> list[dict]:
        return self._request("GET", "/automations")

    # --- écriture ----------------------------------------------------------
    def patch_room(self, room_id: int, temperature: float, humidity: float) -> dict:
        return self._request(
            "PATCH", f"/rooms/{room_id}",
            json={"temperature": temperature, "humidity": humidity},
        )

    def patch_device(self, device_id: int, state: str) -> dict:
        return self._request("PATCH", f"/devices/{device_id}", json={"state": state})

    def post_energy_reading(self, device_id: int, t: datetime, kwh: float) -> dict:
        return self._request(
            "POST", "/energy/readings",
            json={"device_id": device_id, "t": iso_z(t), "kwh": round(kwh, 4)},
        )

    def post_alert(self, level: str, message: str,
                   room_id: int | None = None, device_id: int | None = None) -> dict:
        return self._request(
            "POST", "/alerts",
            json={"level": level, "message": message, "room_id": room_id, "device_id": device_id},
        )
