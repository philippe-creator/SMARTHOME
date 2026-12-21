# -*- coding: utf-8 -*-
"""Fixtures : une base SQLite jetable, remplie par seed.py, pour chaque session."""

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(scope="session")
def db_path(tmp_path_factory) -> Path:
    """Base de test isolee : on ne touche jamais a smarthome.db."""
    path = tmp_path_factory.mktemp("db") / "test.db"
    os.environ["SMARTHOME_DB_URL"] = f"sqlite:///{path}"
    return path


@pytest.fixture(scope="session")
def seeded(db_path):
    """Cree les tables et insere le jeu de demonstration."""
    from database import SessionLocal, init_db
    import seed

    init_db()
    db = SessionLocal()
    try:
        seed.seed_rooms(db)
        seed.seed_devices(db)
        seed.seed_energy(db)
        seed.seed_alerts(db)
        seed.seed_automations(db)
    finally:
        db.close()
    return db_path


@pytest.fixture(scope="session")
def client(seeded):
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as test_client:
        yield test_client
