"""Copie une base SQLite vers la base PostgreSQL configurée par l'application."""

import argparse
import sys
from pathlib import Path

from sqlalchemy import MetaData, create_engine, func, select, text
from sqlalchemy.engine import URL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.extensions import db


def compter(connexion, table):
    return connexion.execute(select(func.count()).select_from(table)).scalar_one()


def migrer(source):
    if not source.is_file():
        raise SystemExit(f"Base SQLite introuvable : {source}")

    app = create_app({"INITIALISER_DONNEES": False})
    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            raise SystemExit("La base cible doit être PostgreSQL.")

        source_engine = create_engine(URL.create("sqlite", database=str(source)))
        source_meta = MetaData()
        source_meta.reflect(bind=source_engine)

        with source_engine.connect() as source_connexion, db.engine.begin() as cible:
            for table in db.metadata.sorted_tables:
                if table.name not in source_meta.tables:
                    raise SystemExit(f"Table absente de la source : {table.name}")
                if compter(cible, table) != 0:
                    raise SystemExit(
                        f"La table cible {table.name} n'est pas vide. Migration annulée."
                    )

            for table in db.metadata.sorted_tables:
                source_table = source_meta.tables[table.name]
                colonnes = [
                    colonne.name
                    for colonne in table.columns
                    if colonne.name in source_table.c
                ]
                lignes = source_connexion.execute(
                    select(*(source_table.c[nom] for nom in colonnes))
                ).mappings()
                donnees = [dict(ligne) for ligne in lignes]
                if donnees:
                    cible.execute(table.insert(), donnees)

            for table in db.metadata.sorted_tables:
                if "id" not in table.c:
                    continue
                sequence = cible.execute(
                    text("SELECT pg_get_serial_sequence(:table, 'id')"),
                    {"table": table.name},
                ).scalar()
                if not sequence:
                    continue
                maximum = cible.execute(
                    text(f'SELECT MAX(id) FROM "{table.name}"')
                ).scalar()
                if maximum is None:
                    cible.execute(text("SELECT setval(:sequence, 1, false)"), {"sequence": sequence})
                else:
                    cible.execute(
                        text("SELECT setval(:sequence, :maximum, true)"),
                        {"sequence": sequence, "maximum": maximum},
                    )

            for table in db.metadata.sorted_tables:
                attendu = compter(source_connexion, source_meta.tables[table.name])
                obtenu = compter(cible, table)
                if attendu != obtenu:
                    raise SystemExit(
                        f"Nombre de lignes incorrect pour {table.name} : "
                        f"{attendu} attendu(s), {obtenu} obtenu(s)."
                    )
                print(f"{table.name}: {obtenu}")

        source_engine.dispose()


def main():
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument(
        "--source",
        type=Path,
        default=Path("instance/demande_dev.db"),
        help="Chemin de la base SQLite source.",
    )
    arguments = parseur.parse_args()
    migrer(arguments.source.resolve())


if __name__ == "__main__":
    main()
