"""API SmartHome — backend FastAPI.

Implemente le contrat `docs/api.md` (v1 + decisions d'equipe du 18/12/2026).
Lancement : uvicorn main:app --reload
Documentation interactive : http://127.0.0.1:8000/docs
"""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

import models
import schemas
from database import get_db, init_db
from ws import manager

# Origines autorisees : le front Vite de Yoman.
ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="SmartHome API",
    version="1.0.0",
    description="Backend de la maison connectee simulee. Contrat : docs/api.md",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ==========================================================================
# Sante
# ==========================================================================
@app.get("/health", response_model=schemas.HealthOut, tags=["systeme"])
def health(db: Session = Depends(get_db)):
    """Etat de l'API et contenu de la base."""
    return schemas.HealthOut(
        rooms=db.scalar(select(func.count()).select_from(models.Room)) or 0,
        devices=db.scalar(select(func.count()).select_from(models.Device)) or 0,
    )


# ==========================================================================
# Pieces
# ==========================================================================
@app.get("/rooms", response_model=list[schemas.RoomOut], tags=["pieces"])
def list_rooms(db: Session = Depends(get_db)):
    return db.scalars(select(models.Room).order_by(models.Room.id)).all()


@app.get("/rooms/{room_id}", response_model=schemas.RoomDetailOut, tags=["pieces"])
def get_room(room_id: int, db: Session = Depends(get_db)):
    """Une piece et la liste de ses equipements."""
    room = db.scalar(
        select(models.Room)
        .options(selectinload(models.Room.devices))
        .where(models.Room.id == room_id)
    )
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


@app.patch("/rooms/{room_id}", response_model=schemas.RoomOut, tags=["pieces"])
async def patch_room(
    room_id: int,
    payload: schemas.RoomPatch,
    db: Session = Depends(get_db),
):
    """Met a jour la temperature et/ou l'humidite d'une piece.

    Utilise par le simulateur pour faire varier l'ambiance. Renvoie la piece
    complete et diffuse `room_updated` aux clients WebSocket.
    """
    room = db.get(models.Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No field to update")

    for champ, valeur in changes.items():
        if valeur is not None:
            setattr(room, champ, valeur)

    db.commit()
    db.refresh(room)

    await manager.broadcast(
        "room_updated", schemas.RoomOut.model_validate(room).model_dump()
    )
    return room


# ==========================================================================
# Equipements
# ==========================================================================
@app.get("/devices", response_model=list[schemas.DeviceOut], tags=["equipements"])
def list_devices(
    room_id: int | None = Query(default=None, description="Filtre par piece"),
    db: Session = Depends(get_db),
):
    stmt = select(models.Device).order_by(models.Device.id)
    if room_id is not None:
        stmt = stmt.where(models.Device.room_id == room_id)
    return db.scalars(stmt).all()


@app.get("/devices/{device_id}", response_model=schemas.DeviceOut, tags=["equipements"])
def get_device(device_id: int, db: Session = Depends(get_db)):
    device = db.get(models.Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    return device


@app.patch(
    "/devices/{device_id}", response_model=schemas.DeviceOut, tags=["equipements"]
)
async def patch_device(
    device_id: int,
    payload: schemas.DevicePatch,
    db: Session = Depends(get_db),
):
    """Allume, eteint ou regle un equipement. Renvoie l'objet complet mis a jour
    et diffuse `device_updated` aux clients WebSocket."""
    device = db.get(models.Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No field to update")

    if "value" in changes and changes["value"] is not None:
        # Un equipement exprime en pourcentage reste borne a 0-100.
        if device.unit == "%" and not 0 <= changes["value"] <= 100:
            raise HTTPException(
                status_code=400, detail="Value must be between 0 and 100 for a % device"
            )

    if "state" in changes and changes["state"] is not None:
        nouvel_etat = changes["state"].value
        if nouvel_etat == "on" and device.state != "on":
            # Premier allumage : on demarre le compteur.
            device.on_since = utcnow()
        elif nouvel_etat == "off":
            device.on_since = None
        # Un "on" sur un appareil deja allume ne remet pas le compteur a zero,
        # sinon la regle "allume depuis plus de 8 h" ne se declencherait jamais.
        device.state = nouvel_etat
    if "value" in changes:
        device.value = changes["value"]

    db.commit()
    db.refresh(device)

    await manager.broadcast(
        "device_updated", schemas.DeviceOut.model_validate(device).model_dump()
    )
    return device


# ==========================================================================
# Energie
# ==========================================================================
# Granularite par periode : horaire sur la journee, journaliere au-dela
# (sinon un mois represente 720 points, inexploitable dans un graphique).
_PERIOD_CONFIG = {
    schemas.Period.day: (timedelta(days=1), "%Y-%m-%dT%H:00:00"),
    schemas.Period.week: (timedelta(days=7), "%Y-%m-%dT00:00:00"),
    schemas.Period.month: (timedelta(days=30), "%Y-%m-%dT00:00:00"),
}


@app.get("/energy", response_model=schemas.EnergyOut, tags=["energie"])
def get_energy(
    period: schemas.Period = Query(default=schemas.Period.day),
    db: Session = Depends(get_db),
):
    """Consommation agregee en kWh sur la periode demandee."""
    window, fmt = _PERIOD_CONFIG[period]
    since = utcnow() - window

    bucket = func.strftime(fmt, models.EnergyReading.t)
    rows = db.execute(
        select(bucket.label("bucket"), func.sum(models.EnergyReading.kwh).label("kwh"))
        .where(models.EnergyReading.t >= since)
        .group_by("bucket")
        .order_by("bucket")
    ).all()

    points = [
        schemas.EnergyPoint(t=datetime.fromisoformat(row.bucket), value=round(row.kwh, 3))
        for row in rows
    ]
    total = round(sum(point.value for point in points), 2)
    return schemas.EnergyOut(period=period, total=total, points=points)


@app.post(
    "/energy/readings",
    response_model=schemas.EnergyOut,
    status_code=201,
    tags=["energie"],
    summary="[A VALIDER] Enregistrer un releve de consommation",
    description=(
        "Route PROPOSEE, absente de docs/api.md. Necessaire au simulateur de "
        "Philippe pour alimenter /energy. Format a valider par l'equipe."
    ),
)
def create_energy_reading(
    payload: schemas.EnergyReadingCreate, db: Session = Depends(get_db)
):
    if db.get(models.Device, payload.device_id) is None:
        raise HTTPException(status_code=400, detail="Unknown device_id")

    t = payload.t
    if t.tzinfo is not None:
        t = t.astimezone(timezone.utc).replace(tzinfo=None)

    db.add(models.EnergyReading(device_id=payload.device_id, t=t, kwh=payload.kwh))
    db.commit()
    return get_energy(period=schemas.Period.day, db=db)


# ==========================================================================
# Alertes
# ==========================================================================
@app.get("/alerts", response_model=list[schemas.AlertOut], tags=["alertes"])
def list_alerts(
    read: bool | None = Query(default=None, description="Filtre lues / non lues"),
    db: Session = Depends(get_db),
):
    stmt = select(models.Alert).order_by(models.Alert.created_at.desc())
    if read is not None:
        stmt = stmt.where(models.Alert.read == read)
    return db.scalars(stmt).all()


@app.patch("/alerts/{alert_id}", response_model=schemas.AlertOut, tags=["alertes"])
def patch_alert(
    alert_id: int, payload: schemas.AlertPatch, db: Session = Depends(get_db)
):
    """Marque une alerte comme lue ou non lue."""
    alert = db.get(models.Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.read = payload.read
    db.commit()
    db.refresh(alert)
    return alert


@app.post(
    "/alerts",
    response_model=schemas.AlertOut,
    status_code=201,
    tags=["alertes"],
    summary="[A VALIDER] Creer une alerte",
    description=(
        "Route PROPOSEE, absente de docs/api.md. Necessaire au simulateur de "
        "Philippe pour remonter ses alertes. Format a valider par l'equipe."
    ),
)
async def create_alert(payload: schemas.AlertCreate, db: Session = Depends(get_db)):
    if payload.room_id is not None and db.get(models.Room, payload.room_id) is None:
        raise HTTPException(status_code=400, detail="Unknown room_id")
    if payload.device_id is not None and db.get(models.Device, payload.device_id) is None:
        raise HTTPException(status_code=400, detail="Unknown device_id")

    alert = models.Alert(**payload.model_dump(), created_at=utcnow(), read=False)
    db.add(alert)
    db.commit()
    db.refresh(alert)

    await manager.broadcast(
        "alert_created", schemas.AlertOut.model_validate(alert).model_dump()
    )
    return alert


# ==========================================================================
# Automatisations
# ==========================================================================
def _check_automation_targets(data, db: Session) -> None:
    """Verifie que l'equipement vise et la piece surveillee existent."""
    if db.get(models.Device, data.action.device_id) is None:
        raise HTTPException(status_code=400, detail="Unknown device_id in action")
    if data.trigger.type == "temperature":
        if db.get(models.Room, data.trigger.room_id) is None:
            raise HTTPException(status_code=400, detail="Unknown room_id in trigger")


@app.get(
    "/automations", response_model=list[schemas.AutomationOut], tags=["automatisations"]
)
def list_automations(db: Session = Depends(get_db)):
    return db.scalars(
        select(models.Automation).order_by(models.Automation.id)
    ).all()


@app.post(
    "/automations",
    response_model=schemas.AutomationOut,
    status_code=201,
    tags=["automatisations"],
)
def create_automation(
    payload: schemas.AutomationCreate, db: Session = Depends(get_db)
):
    _check_automation_targets(payload, db)
    automation = models.Automation(
        name=payload.name,
        enabled=payload.enabled,
        trigger=payload.trigger.model_dump(),
        action=payload.action.model_dump(),
    )
    db.add(automation)
    db.commit()
    db.refresh(automation)
    return automation


@app.patch(
    "/automations/{automation_id}",
    response_model=schemas.AutomationOut,
    tags=["automatisations"],
)
def patch_automation(
    automation_id: int,
    payload: schemas.AutomationPatch,
    db: Session = Depends(get_db),
):
    """Active, desactive ou modifie une automatisation."""
    automation = db.get(models.Automation, automation_id)
    if automation is None:
        raise HTTPException(status_code=404, detail="Automation not found")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="No field to update")

    if "name" in changes:
        automation.name = payload.name
    if "enabled" in changes:
        automation.enabled = payload.enabled
    if "trigger" in changes:
        automation.trigger = payload.trigger.model_dump()
    if "action" in changes:
        automation.action = payload.action.model_dump()

    db.commit()
    db.refresh(automation)
    return automation


@app.delete(
    "/automations/{automation_id}", status_code=204, tags=["automatisations"]
)
def delete_automation(automation_id: int, db: Session = Depends(get_db)):
    automation = db.get(models.Automation, automation_id)
    if automation is None:
        raise HTTPException(status_code=404, detail="Automation not found")
    db.delete(automation)
    db.commit()
    return None


# ==========================================================================
# WebSocket
# ==========================================================================
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Canal temps reel. Le serveur pousse `device_updated` et `alert_created`."""
    await manager.connect(websocket)
    try:
        while True:
            # On ne traite aucun message entrant : le canal est descendant.
            # receive_text() sert uniquement a detecter la deconnexion.
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)
