# -*- coding: utf-8 -*-
"""Tests du canal temps reel /ws."""


def test_connexion_et_deconnexion(client):
    from ws import manager

    assert manager.count == 0
    with client.websocket_connect("/ws"):
        assert manager.count == 1
    assert manager.count == 0


def test_deux_clients(client):
    from ws import manager

    with client.websocket_connect("/ws"), client.websocket_connect("/ws"):
        assert manager.count == 2
    assert manager.count == 0


def test_diffusion_device_updated(client):
    """Un PATCH doit pousser l'evenement a tous les clients connectes."""
    with client.websocket_connect("/ws") as ws:
        client.patch("/devices/3", json={"state": "on"})
        message = ws.receive_json()

    assert message["event"] == "device_updated"
    assert message["data"]["id"] == 3
    assert message["data"]["state"] == "on"
    # L'objet complet est pousse (sur-ensemble de l'exemple du contrat).
    assert message["data"]["name"] == "T\u00e9l\u00e9vision"

    client.patch("/devices/3", json={"state": "off"})


def test_diffusion_a_plusieurs_clients(client):
    with client.websocket_connect("/ws") as a, client.websocket_connect("/ws") as b:
        client.patch("/devices/1", json={"value": 55})
        assert a.receive_json()["data"]["value"] == 55
        assert b.receive_json()["data"]["value"] == 55
    client.patch("/devices/1", json={"value": 80})


def test_diffusion_alert_created(client):
    """Route PROPOSEE POST /alerts : verifie que l'evenement part bien."""
    with client.websocket_connect("/ws") as ws:
        creation = client.post("/alerts", json={
            "level": "critical",
            "message": "Test de diffusion",
            "room_id": 1,
        })
        assert creation.status_code == 201
        message = ws.receive_json()

    assert message["event"] == "alert_created"
    assert message["data"]["level"] == "critical"
    assert message["data"]["message"] == "Test de diffusion"
    assert message["data"]["read"] is False


def test_aucune_diffusion_sans_client(client):
    """Un PATCH sans client WebSocket ne doit pas lever d'erreur."""
    from ws import manager

    assert manager.count == 0
    assert client.patch("/devices/5", json={"state": "off"}).status_code == 200
    client.patch("/devices/5", json={"state": "on"})


def test_diffusion_room_updated(client):
    """PATCH /rooms doit pousser `room_updated` (demande de Philippe)."""
    with client.websocket_connect("/ws") as ws:
        client.patch("/rooms/1", json={"temperature": 27.1})
        message = ws.receive_json()

    assert message["event"] == "room_updated"
    assert message["data"]["id"] == 1
    assert message["data"]["temperature"] == 27.1
    assert message["data"]["name"] == "Salon"

    client.patch("/rooms/1", json={"temperature": 21.5})


def test_diffusion_on_since_dans_device_updated(client):
    """L'evenement device_updated transporte on_since."""
    with client.websocket_connect("/ws") as ws:
        client.patch("/devices/3", json={"state": "on"})
        message = ws.receive_json()

    assert message["data"]["on_since"] is not None
    client.patch("/devices/3", json={"state": "off"})
