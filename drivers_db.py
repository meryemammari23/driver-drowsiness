"""
drivers_db.py - Base de donnees des conducteurs et de leurs trajets (SQLite).

Fichier : data/conducteurs.db  (cree automatiquement, aucune installation).
  drivers : un conducteur = un nom
  trips   : un trajet = une session de detection, avec ses statistiques
"""
import os
import re
import sqlite3
from datetime import datetime

import config as cfg

DB_PATH = os.path.join(getattr(cfg, "DATA_DIR", "data"), "conducteurs.db")
NAME_MAX = 40

SCHEMA = """
CREATE TABLE IF NOT EXISTS drivers (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    driver_id   INTEGER NOT NULL REFERENCES drivers(id) ON DELETE CASCADE,
    started     TEXT NOT NULL,
    duration_s  REAL NOT NULL,
    score_max   REAL, score_mean REAL,
    pct_normal  REAL, pct_attention REAL, pct_fatigue REAL, pct_somnolence REAL,
    blinks INTEGER, slow_blinks INTEGER, yawns INTEGER, microsleeps INTEGER,
    closed_max_s REAL, face_pct REAL,
    report_path TEXT, csv_path TEXT
);
CREATE INDEX IF NOT EXISTS idx_trips_driver ON trips(driver_id, started);
"""


def clean_name(name):
    """Nom propre : espaces normalises, longueur limitee, sans caracteres de controle."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", name or "")
    name = re.sub(r"\s+", " ", name).strip()
    return name[:NAME_MAX]


def verdict(score_max, score_mean, pct_somnolence, microsleeps):
    """Resume lisible d'un trajet (aide a la vigilance, pas un avis medical)."""
    if pct_somnolence >= 5 or microsleeps >= 3 or score_max >= 85:
        return "Somnolence détectée"
    if score_max >= cfg.SCORE_HIGH or score_mean >= cfg.SCORE_MEDIUM:
        return "Fatigue détectée"
    if score_max >= cfg.SCORE_MEDIUM:
        return "Vigilance moyenne"
    return "Vigilance bonne"


class DriversDB:
    def __init__(self, path=DB_PATH):
        self.path = path
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript(SCHEMA)
        self.con.commit()

    def close(self):
        self.con.close()

    # ------------------------------------------------------------ conducteurs
    def get_or_create_driver(self, name):
        name = clean_name(name)
        if not name:
            raise ValueError("Le nom du conducteur est vide.")
        row = self.con.execute("SELECT id FROM drivers WHERE name = ?", (name,)).fetchone()
        if row:
            return row["id"]
        cur = self.con.execute("INSERT INTO drivers(name, created) VALUES (?, ?)",
                               (name, datetime.now().isoformat(timespec="seconds")))
        self.con.commit()
        return cur.lastrowid

    def driver_name(self, driver_id):
        row = self.con.execute("SELECT name FROM drivers WHERE id = ?", (driver_id,)).fetchone()
        return row["name"] if row else None

    def list_drivers(self):
        """Liste des conducteurs avec nombre de trajets, dernier trajet et score moyen."""
        return self.con.execute("""
            SELECT d.id, d.name, COUNT(t.id) AS n_trips, MAX(t.started) AS last_trip,
                   AVG(t.score_mean) AS score_mean, MAX(t.score_max) AS score_max
            FROM drivers d LEFT JOIN trips t ON t.driver_id = d.id
            GROUP BY d.id ORDER BY d.name COLLATE NOCASE""").fetchall()

    def delete_driver(self, driver_id):
        self.con.execute("DELETE FROM drivers WHERE id = ?", (driver_id,))
        self.con.commit()

    # --------------------------------------------------------------- trajets
    def add_trip(self, driver_id, stats, report_path=None, csv_path=None, started=None):
        started = started or datetime.now().isoformat(timespec="seconds")
        cur = self.con.execute("""
            INSERT INTO trips(driver_id, started, duration_s, score_max, score_mean,
                pct_normal, pct_attention, pct_fatigue, pct_somnolence,
                blinks, slow_blinks, yawns, microsleeps, closed_max_s, face_pct,
                report_path, csv_path)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (driver_id, started, float(stats["duree"]), float(stats["score_max"]),
             float(stats["score_moy"]), float(stats["pct_0"]), float(stats["pct_1"]),
             float(stats["pct_2"]), float(stats["pct_3"]), int(stats["blinks"]),
             int(stats["slow"]), int(stats["yawns"]), int(stats["micro"]),
             float(stats["closed_max"]), float(stats["visage"]), report_path, csv_path))
        self.con.commit()
        return cur.lastrowid

    def trips_of(self, driver_id):
        """Trajets d'un conducteur, du plus ancien au plus recent."""
        return self.con.execute(
            "SELECT * FROM trips WHERE driver_id = ? ORDER BY started, id", (driver_id,)).fetchall()

    def get_trip(self, trip_id):
        return self.con.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()

    def last_trip_id(self, driver_id):
        row = self.con.execute("SELECT MAX(id) AS m FROM trips WHERE driver_id = ?", (driver_id,)).fetchone()
        return row["m"] or 0

    def delete_trip(self, trip_id):
        self.con.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        self.con.commit()

    def summary(self, driver_id):
        """Statistiques globales d'un conducteur (tous trajets confondus)."""
        row = self.con.execute("""
            SELECT COUNT(*) AS n, COALESCE(SUM(duration_s),0) AS total_s,
                   AVG(score_mean) AS score_mean, MAX(score_max) AS score_max,
                   COALESCE(SUM(microsleeps),0) AS microsleeps, COALESCE(SUM(yawns),0) AS yawns,
                   AVG(pct_normal) AS pct_normal
            FROM trips WHERE driver_id = ?""", (driver_id,)).fetchone()
        return dict(row)
