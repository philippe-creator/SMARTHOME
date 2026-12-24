"""Connexion SQLite + session SQLAlchemy.

La base est un simple fichier `smarthome.db` posé a cote du code.
`get_db()` est la dependance FastAPI : elle ouvre une session par requete
et la referme systematiquement, meme en cas d'erreur.
"""

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent

# Surchargeable par variable d'environnement (utilise par les tests).
DATABASE_URL = os.getenv(
    "SMARTHOME_DB_URL", f"sqlite:///{BASE_DIR / 'smarthome.db'}"
)

# check_same_thread=False : FastAPI sert les requetes depuis plusieurs threads,
# SQLite l'interdit par defaut.
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

Base = declarative_base()


def get_db():
    """Dependance FastAPI : fournit une session et la ferme apres la reponse."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Cree les tables manquantes. Ne touche pas aux tables existantes."""
    import models  # noqa: F401  (enregistre les modeles sur Base.metadata)

    Base.metadata.create_all(bind=engine)
