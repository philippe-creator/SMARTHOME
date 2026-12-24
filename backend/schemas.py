"""Schemas Pydantic : validation des entrees et forme exacte des reponses.

Les noms de champs et les valeurs autorisees viennent de `docs/api.md`.
"""

from datetime import datetime
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_serializer


# --------------------------------------------------------------------------
# Enumerations du contrat
# --------------------------------------------------------------------------
class DeviceType(str, Enum):
    light = "light"
    thermostat = "thermostat"
    appliance = "appliance"


class DeviceState(str, Enum):
    on = "on"
    off = "off"


class AlertLevel(str, Enum):
    info = "info"
    warning = "warning"
    critical = "critical"


class Period(str, Enum):
    day = "day"
    week = "week"
    month = "month"


def iso_z(value: datetime) -> str:
    """Serialise une date en ISO 8601 UTC avec le suffixe Z du contrat."""
    return value.replace(microsecond=0).isoformat() + "Z"


# --------------------------------------------------------------------------
# Room
# --------------------------------------------------------------------------
class RoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    temperature: float
    humidity: float


# --------------------------------------------------------------------------
# Device
# --------------------------------------------------------------------------
class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    name: str
    type: DeviceType
    state: DeviceState
    value: float | None = None
    unit: str | None = None
    power_w: float
    # Lecture seule : calcule par le backend, absent de DevicePatch.
    on_since: datetime | None = None

    @field_serializer("on_since")
    def _ser_on_since(self, value: datetime | None) -> str | None:
        return iso_z(value) if value is not None else None


class RoomPatch(BaseModel):
    """Corps du PATCH /rooms/{id} : au moins un champ parmi
    temperature / humidity. Utilise par le simulateur."""

    model_config = ConfigDict(extra="forbid")

    temperature: float | None = Field(default=None, ge=-50, le=100)
    humidity: float | None = Field(default=None, ge=0, le=100)


class RoomDetailOut(RoomOut):
    """GET /rooms/{id} renvoie la piece et ses equipements."""

    devices: list[DeviceOut] = []


class DevicePatch(BaseModel):
    """Corps du PATCH /devices/{id} : au moins un champ parmi state / value."""

    model_config = ConfigDict(extra="forbid")

    state: DeviceState | None = None
    value: float | None = Field(default=None, ge=0)


# --------------------------------------------------------------------------
# Alert
# --------------------------------------------------------------------------
class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    level: AlertLevel
    message: str
    room_id: int | None = None
    device_id: int | None = None
    created_at: datetime
    read: bool

    @field_serializer("created_at")
    def _ser_created_at(self, value: datetime) -> str:
        return iso_z(value)


class AlertPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    read: bool


class AlertCreate(BaseModel):
    """PROPOSITION (POST /alerts) : pas encore dans docs/api.md.
    Format soumis a validation de l'equipe."""

    model_config = ConfigDict(extra="forbid")

    level: AlertLevel
    message: str = Field(min_length=1, max_length=300)
    room_id: int | None = None
    device_id: int | None = None


# --------------------------------------------------------------------------
# Automation
# --------------------------------------------------------------------------
class TimeTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["time"]
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$", examples=["23:00"])


class TemperatureTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["temperature"]
    room_id: int
    operator: Literal["above", "below"]
    threshold: float


Trigger = Annotated[
    Union[TimeTrigger, TemperatureTrigger], Field(discriminator="type")
]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: int
    state: DeviceState


class AutomationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    enabled: bool
    trigger: Trigger
    action: Action


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    enabled: bool = True
    trigger: Trigger
    action: Action


class AutomationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    enabled: bool | None = None
    trigger: Trigger | None = None
    action: Action | None = None


# --------------------------------------------------------------------------
# Energie
# --------------------------------------------------------------------------
class EnergyPoint(BaseModel):
    t: datetime
    value: float

    @field_serializer("t")
    def _ser_t(self, value: datetime) -> str:
        return iso_z(value)


class EnergyOut(BaseModel):
    period: Period
    unit: Literal["kWh"] = "kWh"
    total: float
    points: list[EnergyPoint]


class EnergyReadingCreate(BaseModel):
    """PROPOSITION (POST /energy/readings) : pas encore dans docs/api.md.
    Format soumis a validation de l'equipe."""

    model_config = ConfigDict(extra="forbid")

    device_id: int
    t: datetime
    kwh: float = Field(ge=0)


# --------------------------------------------------------------------------
# Divers
# --------------------------------------------------------------------------
class HealthOut(BaseModel):
    status: Literal["ok"] = "ok"
    rooms: int
    devices: int
