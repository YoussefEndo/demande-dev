import os
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from flask import current_app

from app.extensions import db


class SauvegardeImpossible(Exception):
    pass


def _sauvegarder_sqlite(chemin):
    database = db.engine.url.database
    if not database:
        raise SauvegardeImpossible("Le fichier de base de données est introuvable.")
    source = Path(database)
    if not source.is_file():
        raise SauvegardeImpossible("Le fichier de base de données est introuvable.")
    with sqlite3.connect(source) as connexion_source:
        with sqlite3.connect(chemin) as connexion_copie:
            connexion_source.backup(connexion_copie)


def _sauvegarder_postgresql(chemin):
    pg_dump = shutil.which("pg_dump")
    if pg_dump is None:
        raise SauvegardeImpossible(
            "pg_dump est introuvable. Installez les outils PostgreSQL pour sauvegarder cette base."
        )
    url = db.engine.url.set(drivername="postgresql")
    environnement = os.environ.copy()
    if url.password:
        environnement["PGPASSWORD"] = url.password
        url = url.set(password=None)
    resultat = subprocess.run(
        [
            pg_dump,
            "--dbname",
            url.render_as_string(hide_password=False),
            "--format=custom",
            "--no-owner",
            "--no-privileges",
            "--file",
            str(chemin),
        ],
        env=environnement,
        capture_output=True,
        text=True,
    )
    if resultat.returncode != 0:
        raise SauvegardeImpossible(
            f"pg_dump a échoué (code {resultat.returncode})."
        )


def creer_sauvegarde(destination=None, keep=None):
    dialecte = db.engine.dialect.name
    if dialecte not in ("sqlite", "postgresql"):
        raise SauvegardeImpossible(
            f"La sauvegarde automatique ne prend pas en charge le moteur {dialecte}."
        )

    dossier = Path(destination or current_app.config["BACKUP_DIR"])
    dossier.mkdir(parents=True, exist_ok=True)
    archive = dossier / f"demande-dev-{datetime.now():%Y%m%d-%H%M%S-%f}.zip"
    livrables = Path(current_app.config["LIVRABLES_DOSSIER"])

    try:
        with tempfile.TemporaryDirectory() as temporaire:
            if dialecte == "sqlite":
                nom_base = "demande_dev.db"
                copie = Path(temporaire) / nom_base
                _sauvegarder_sqlite(copie)
            else:
                nom_base = "demande_dev.dump"
                copie = Path(temporaire) / nom_base
                _sauvegarder_postgresql(copie)

            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as contenu:
                contenu.write(copie, nom_base)
                if livrables.is_dir():
                    for fichier in sorted(livrables.rglob("*")):
                        if fichier.is_file():
                            contenu.write(
                                fichier,
                                Path("livrables") / fichier.relative_to(livrables),
                            )
    except SauvegardeImpossible:
        archive.unlink(missing_ok=True)
        raise
    except Exception as erreur:
        archive.unlink(missing_ok=True)
        raise SauvegardeImpossible(f"La sauvegarde a échoué : {erreur}") from erreur

    archive.chmod(0o600)

    limite = max(1, int(keep or current_app.config["BACKUP_KEEP"]))
    archives = sorted(
        dossier.glob("demande-dev-*.zip"),
        key=lambda chemin: chemin.stat().st_mtime,
        reverse=True,
    )
    for ancienne in archives[limite:]:
        ancienne.unlink(missing_ok=True)

    return archive
