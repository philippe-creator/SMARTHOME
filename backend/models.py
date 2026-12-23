"""Tables SQLAlchemy du backend SmartHome.

Cinq tables, conformes au contrat `docs/api.md` :
rooms, devices, alerts, automations, energy_readings.
"""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import relationship

from database import Base


def utcnow() -> datetime:
    """Horodatage UTC sans fuseau (SQLite ne stocke pas les tz)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Room(Base):
    __tablename__ = "rooms"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    temperature = Column(Float, nullable=False, default=20.0)
    humidity = Column(Float, nullable=False, default=50.0)

    devices = relationship(
        "Device", back_populates="room", cascade="all, delete-orphan"
    )
    alerts = relationship("Alert", back_populates="room")


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(
            "type IN ('light','thermostat','appliance')", name="ck_device_type"
        ),
        CheckConstraint("state IN ('on','off')", name="ck_device_state"),
    )

    id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)
    state = Column(String, nullable=False, default="off")
    value = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    power_w = Column(Float, nullable=False, default=0.0)
    # Instant du dernier allumage, NULL si l'appareil est eteint.
    # Pose et efface par le backend lors des changements d'etat, jamais par
    # le client : c'est la seule facon de garantir une duree fiable.
    on_since = Column(DateTime, nullable=True)

    room = relationship("Room", back_populates="devices")
    readings = relationship(
        "EnergyReading", back_populates="device", cascade="all, delete-orphan"
    )
    alerts = relationship("Alert", back_populates="device")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "level IN ('info','warning','critical')", name="ck_alert_level"
        ),
    )

    id = Column(Integer, primary_key=True)
    level = Column(String, nullable=False)
    message = Column(String, nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=True, index=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)
    read = Column(Boolean, nullable=False, default=False, index=True)

    room = relationship("Room", back_populates="alerts")
    device = relationship("Device", back_populates="alerts")


class Automation(Base):
    __tablename__ = "automations"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    # trigger : {"type":"time","at":"23:00"}
    #        ou {"type":"temperature","room_id":1,"operator":"above","threshold":24}
    trigger = Column(JSON, nullable=False)
    # action : {"device_id": 1, "state": "off"}
    action = Column(JSON, nullable=False)


class EnergyReading(Base):
    """Un releve de consommation par equipement et par heure."""

    __tablename__ = "energy_readings"

    id = Column(Integer, primary_key=True)
    device_id = Column(Integer, ForeignKey("devices.id"), nullable=False, index=True)
    t = Column(DateTime, nullable=False, index=True)
    kwh = Column(Float, nullable=False)

    device = relationship("Device", back_populates="readings")
