"""Création et chargement de l'entrepôt (SQLite, schéma SQL standard)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

SQL = Path(__file__).resolve().parents[1] / "sql"
LOAD_ORDER = ["Countries", "Cities", "Airports", "Aircraft_Models", "Companies", "Roles",
              "Flight_References", "Companies_FR_Roles", "Airport_Geo", "Flight_Metrics"]
METRIC_COLUMNS = ["CodeFR", "DistanceKm", "Eastbound", "TimeReference", "ScheduledMinutes", "ScheduleAnomaly"]


def build(tables: dict[str, pd.DataFrame], path: str | Path = ":memory:") -> sqlite3.Connection:
    """Crée le schéma, charge les tables (dont Flight_Metrics) puis crée les vues."""
    path = Path(path) if path != ":memory:" else path
    if isinstance(path, Path) and path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript((SQL / "schema.sql").read_text(encoding="utf-8"))
    with con:
        for name in LOAD_ORDER:
            data = tables[name][METRIC_COLUMNS] if name == "Flight_Metrics" else tables[name]
            data.to_sql(name, con, if_exists="append", index=False)
    con.executescript((SQL / "views.sql").read_text(encoding="utf-8"))
    problems = con.execute("PRAGMA foreign_key_check").fetchall()
    if problems:
        raise ValueError(f"{len(problems)} violations de clé étrangère")
    return con


def query(con: sqlite3.Connection, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, con)
