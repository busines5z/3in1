#!/usr/bin/env python3
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import threading
from contextlib import contextmanager
from collections import defaultdict, deque
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("K3I_DB_PATH", ROOT / "data" / "konstruksi.sqlite3"))
PORT = int(os.environ.get("PORT", "8080"))
HOST = os.environ.get("HOST", "0.0.0.0")
SETUP_TOKEN = os.environ.get("K3I_SETUP_TOKEN", "")
SESSION_DAYS = 30
ROLES = {"owner", "tukang", "supplier"}
ITEMS = [
    (1, 0, "Pembersihan lahan", "HOK", [0, 0, 0], [120000, 150000, 180000]),
    (2, 0, "Galian tanah pondasi", "m³", [0, 0, 0], [85000, 100000, 120000]),
    (3, 1, "Semen 40kg", "sak", [52000, 62000, 68000], [0, 0, 0]),
    (4, 1, "Pasir pasang", "m³", [280000, 320000, 360000], [0, 0, 0]),
    (5, 1, "Besi beton ulir 10mm", "btg", [75000, 88000, 105000], [5000, 6000, 7000]),
    (6, 1, "Bata ringan hebel", "m³", [700000, 820000, 950000], [90000, 100000, 115000]),
    (7, 2, "Baja ringan kanal C", "btg", [85000, 95000, 110000], [10000, 12000, 15000]),
    (8, 2, "Genteng metal", "m²", [65000, 80000, 110000], [15000, 18000, 22000]),
    (9, 3, "Keramik lantai 40x40", "m²", [70000, 110000, 180000], [35000, 40000, 45000]),
    (10, 3, "Plafon gypsum", "m²", [70000, 85000, 110000], [45000, 50000, 60000]),
    (11, 4, "Kusen aluminium", "unit", [450000, 750000, 1400000], [120000, 150000, 180000]),
    (12, 4, "Daun pintu triplek", "unit", [350000, 550000, 900000], [100000, 120000, 150000]),
    (13, 5, "Cat dinding interior 5kg", "kaleng", [180000, 320000, 550000], [25000, 30000, 35000]),
    (14, 5, "Plamir", "kaleng", [60000, 85000, 120000], [20000, 25000, 30000]),
    (15, 6, 'Pipa PVC AW 3/4"', "btg", [25000, 32000, 40000], [5000, 6000, 7000]),
    (16, 6, "Kloset duduk", "unit", [450000, 850000, 2500000], [150000, 200000, 300000]),
    (17, 6, "Lampu LED downlight", "titik", [35000, 55000, 95000], [25000, 30000, 35000]),
]
ADDITIONAL_ITEMS = [
    (4, "Kusen kayu kampung", "unit", [400000, 550000, 700000], [120000, 150000, 180000]),
    (4, "Kusen kayu kamper", "unit", [700000, 950000, 1300000], [150000, 180000, 220000]),
    (4, "Kusen kayu meranti", "unit", [800000, 1100000, 1500000], [150000, 180000, 220000]),
    (4, "Kusen kayu borneo", "unit", [900000, 1250000, 1700000], [150000, 180000, 220000]),
    (4, "Kusen kayu jati", "unit", [1400000, 2000000, 2800000], [160000, 200000, 250000]),
    (4, 'Kusen aluminium 3" putih', "unit", [450000, 600000, 700000], [120000, 140000, 160000]),
    (4, 'Kusen aluminium 4" putih', "unit", [600000, 750000, 900000], [130000, 150000, 170000]),
    (4, 'Kusen aluminium 3" hitam', "unit", [500000, 650000, 780000], [120000, 140000, 160000]),
    (4, 'Kusen aluminium 4" hitam', "unit", [620000, 780000, 920000], [130000, 150000, 170000]),
    (4, 'Kusen aluminium 3" coklat', "unit", [520000, 670000, 800000], [120000, 140000, 160000]),
    (4, 'Kusen aluminium 4" coklat', "unit", [640000, 800000, 950000], [130000, 150000, 170000]),
    (4, "Kusen UPVC", "unit", [550000, 800000, 1100000], [130000, 150000, 170000]),
    (4, "Daun pintu panel kayu", "unit", [900000, 1300000, 2000000], [150000, 180000, 220000]),
    (4, "Daun pintu engineering door", "unit", [1000000, 1400000, 1800000], [150000, 180000, 200000]),
    (4, "Daun pintu PVC", "unit", [350000, 450000, 600000], [100000, 120000, 140000]),
    (4, "Daun pintu baja", "unit", [600000, 800000, 1100000], [120000, 140000, 160000]),
    (4, "Daun pintu WPC", "unit", [700000, 950000, 1300000], [120000, 150000, 170000]),
    (4, "Daun jendela kaca mati", "unit", [250000, 350000, 500000], [80000, 100000, 120000]),
    (4, "Daun jendela jungkit", "unit", [300000, 420000, 600000], [90000, 110000, 130000]),
    (4, "Daun jendela sliding", "unit", [600000, 850000, 1200000], [120000, 140000, 160000]),
    (4, "Kaca polos 5mm", "m²", [95000, 110000, 130000], [25000, 30000, 35000]),
    (4, "Kaca rayben 5mm", "m²", [150000, 180000, 220000], [30000, 35000, 40000]),
    (4, "Kaca tempered 8mm", "m²", [300000, 380000, 450000], [40000, 45000, 50000]),
    (4, "Engsel pintu/jendela", "unit", [15000, 25000, 45000], [5000, 5000, 5000]),
    (4, "Kunci mortise", "unit", [150000, 250000, 450000], [20000, 25000, 30000]),
    (4, "Handle pintu", "unit", [60000, 120000, 250000], [10000, 10000, 10000]),
    (4, "Slot / hak angin", "unit", [20000, 35000, 60000], [10000, 10000, 10000]),
    (4, "Sealant silikon", "unit", [25000, 40000, 60000], [0, 0, 0]),
    (0, "Pembongkaran semak / bangunan lama", "HOK", [0, 0, 0], [150000, 180000, 220000]),
    (0, "Bobok beton (lantai kerja)", "m³", [850000, 950000, 1100000], [150000, 170000, 200000]),
    (0, "Pasang bouplank", "HOK", [80000, 100000, 130000], [250000, 300000, 350000]),
    (1, "Bekisting multiplex 9mm", "unit", [160000, 190000, 220000], [60000, 70000, 80000]),
    (1, "Bekisting multiplex 12mm", "unit", [200000, 230000, 270000], [70000, 80000, 90000]),
    (1, "Kaso bekisting 5/7", "btg", [25000, 30000, 38000], [8000, 9000, 10000]),
    (1, "Besi polos 6mm", "btg", [22000, 26000, 30000], [4000, 4500, 5000]),
    (1, "Besi ulir 8mm", "btg", [45000, 52000, 60000], [5000, 5500, 6000]),
    (1, "Besi ulir 12mm", "btg", [110000, 125000, 140000], [6000, 7000, 8000]),
    (1, "Besi ulir 16mm", "btg", [210000, 230000, 250000], [7000, 8000, 9000]),
    (1, "Kawat bendrat", "kg", [18000, 20000, 24000], [0, 0, 0]),
    (1, "Pasir cor", "m³", [300000, 340000, 380000], [0, 0, 0]),
    (1, "Pasir ayak", "m³", [320000, 360000, 400000], [0, 0, 0]),
    (1, "Split / koral", "m³", [350000, 400000, 450000], [0, 0, 0]),
    (1, "Sirtu", "m³", [200000, 230000, 260000], [0, 0, 0]),
    (1, "Batu kali", "m³", [450000, 520000, 600000], [150000, 170000, 190000]),
    (1, "Pondasi footplat beton", "m³", [1200000, 1350000, 1500000], [350000, 400000, 450000]),
    (2, "Reng baja ringan C", "btg", [30000, 38000, 45000], [5000, 6000, 7000]),
    (2, "Kaso kayu atap 5/7", "btg", [28000, 33000, 40000], [6000, 7000, 8000]),
    (2, "Reng kayu 2/3", "btg", [12000, 15000, 18000], [4000, 4500, 5000]),
    (2, "Genteng metal pasir", "m²", [70000, 85000, 110000], [15000, 18000, 22000]),
    (2, "Spandek pasir", "m²", [55000, 65000, 80000], [12000, 14000, 16000]),
    (2, "Genteng keramik", "m²", [90000, 120000, 180000], [30000, 35000, 40000]),
    (2, "Genteng beton", "m²", [60000, 75000, 95000], [25000, 28000, 32000]),
    (2, "Nok / bubungan", "btg", [70000, 85000, 110000], [15000, 18000, 22000]),
    (2, "Aluminium foil / bubble foil", "m²", [12000, 18000, 30000], [4000, 5000, 6000]),
    (2, "Listplank GRC", "btg", [90000, 120000, 160000], [20000, 25000, 30000]),
    (2, "Listplank kayu", "btg", [60000, 85000, 120000], [18000, 22000, 26000]),
    (3, "Bata ringan hebel 10cm", "m³", [820000, 950000, 1100000], [95000, 105000, 120000]),
    (3, "Bata merah", "btg", [700, 850, 1000], [250, 300, 350]),
    (3, "Batako", "btg", [3500, 4500, 6000], [800, 900, 1000]),
    (3, "Mortar perekat hebel", "sak", [70000, 80000, 95000], [0, 0, 0]),
    (3, "Plester instan", "sak", [65000, 78000, 90000], [0, 0, 0]),
    (3, "Acian", "sak", [60000, 72000, 85000], [0, 0, 0]),
    (3, "Perata lantai", "sak", [80000, 95000, 115000], [0, 0, 0]),
    (3, "Granit tile 60x60", "m²", [150000, 220000, 320000], [45000, 50000, 60000]),
    (3, "Granit tile 80x80", "m²", [220000, 320000, 450000], [55000, 60000, 70000]),
    (3, "Keramik lantai 60x60", "m²", [90000, 140000, 220000], [40000, 45000, 50000]),
    (3, "Keramik dinding KM", "m²", [75000, 110000, 170000], [40000, 45000, 50000]),
    (3, "Rangka hollow plafon", "btg", [28000, 33000, 40000], [5000, 6000, 7000]),
    (3, "Plafon PVC", "m²", [70000, 85000, 110000], [35000, 40000, 45000]),
    (3, "List profil plafon", "btg", [30000, 40000, 55000], [8000, 9000, 10000]),
    (5, "Cat dasar / alkali", "kaleng", [120000, 150000, 180000], [20000, 25000, 30000]),
    (5, "Cat interior kelas A (ekonomis)", "kaleng", [120000, 130000, 140000], [25000, 28000, 30000]),
    (5, "Cat interior kelas B (menengah)", "kaleng", [180000, 200000, 220000], [25000, 28000, 30000]),
    (5, "Cat interior kelas C (premium)", "kaleng", [280000, 320000, 360000], [25000, 28000, 30000]),
    (5, "Cat eksterior kelas A (ekonomis)", "kaleng", [160000, 180000, 200000], [25000, 28000, 30000]),
    (5, "Cat eksterior kelas B (menengah)", "kaleng", [260000, 300000, 340000], [25000, 28000, 30000]),
    (5, "Cat eksterior kelas C (premium)", "kaleng", [420000, 480000, 540000], [25000, 28000, 30000]),
    (5, "Cat duco", "kaleng", [120000, 150000, 180000], [30000, 35000, 40000]),
    (5, "Cat besi", "kaleng", [90000, 110000, 130000], [25000, 28000, 30000]),
    (5, "Cat kayu", "kaleng", [110000, 140000, 170000], [25000, 28000, 30000]),
    (5, "Kuas & roll cat", "unit", [30000, 50000, 80000], [0, 0, 0]),
    (5, "Waterproofing membran", "m²", [45000, 65000, 95000], [20000, 25000, 30000]),
    (5, "Pelapis anti bocor (nodrop)", "kaleng", [150000, 185000, 220000], [30000, 35000, 40000]),
    (6, 'Pipa PVC AW 1/2"', "btg", [12000, 15000, 18000], [3000, 3500, 4000]),
    (6, 'Pipa PVC AW 1"', "btg", [35000, 42000, 50000], [6000, 7000, 8000]),
    (6, 'Pipa PVC AW 2"', "btg", [85000, 100000, 120000], [9000, 10000, 12000]),
    (6, 'Pipa PVC D 3"', "btg", [150000, 180000, 210000], [12000, 14000, 16000]),
    (6, 'Pipa PVC D 4"', "btg", [230000, 270000, 310000], [15000, 17000, 20000]),
    (6, "Fitting & lem PVC (paket)", "unit", [25000, 35000, 50000], [0, 0, 0]),
    (6, "Kabel NYM 3x1.5 (roll 100m)", "unit", [450000, 520000, 600000], [0, 0, 0]),
    (6, "Kabel NYM 3x2.5 (roll 100m)", "unit", [850000, 950000, 1050000], [0, 0, 0]),
    (6, "Kabel NYA 1.5 (roll 100m)", "unit", [180000, 220000, 260000], [0, 0, 0]),
    (6, "Kabel NYMHY 3x4 (roll 100m)", "unit", [1400000, 1600000, 1800000], [0, 0, 0]),
    (6, "MCB / box sekring", "unit", [120000, 180000, 320000], [80000, 100000, 120000]),
    (6, "Saklar tunggal", "titik", [15000, 30000, 70000], [20000, 25000, 30000]),
    (6, "Saklar ganda", "titik", [25000, 45000, 95000], [25000, 30000, 35000]),
    (6, "Saklar seri", "titik", [30000, 50000, 100000], [25000, 30000, 35000]),
    (6, "Stop kontak", "titik", [25000, 45000, 95000], [25000, 30000, 35000]),
    (6, "Kloset jongkok", "unit", [250000, 400000, 600000], [120000, 150000, 180000]),
    (6, "Jet shower", "unit", [150000, 300000, 700000], [50000, 60000, 80000]),
    (6, "Floor drain", "unit", [20000, 35000, 70000], [15000, 20000, 25000]),
    (6, "Wastafel", "unit", [250000, 400000, 900000], [100000, 130000, 160000]),
    (6, "Kitchen sink", "unit", [300000, 500000, 1200000], [120000, 150000, 180000]),
    (6, "Kran angsa", "unit", [80000, 150000, 400000], [25000, 30000, 35000]),
    (6, "Kran tembok", "unit", [40000, 75000, 200000], [20000, 25000, 30000]),
    (6, "Toren / tandon air", "unit", [1200000, 1800000, 2800000], [150000, 200000, 250000]),
    (6, "Pelampung (float valve)", "unit", [25000, 40000, 80000], [15000, 20000, 25000]),
]
for _category, _name, _unit, _materials, _labor in ADDITIONAL_ITEMS:
    ITEMS.append((len(ITEMS) + 1, _category, _name, _unit, _materials, _labor))
CATEGORIES = [
    "Persiapan & Tanah", "Struktur & Pondasi", "Rangka Atap",
    "Dinding, Lantai & Plafon", "Pintu, Jendela & Kusen",
    "Finishing & Cat", "MEP",
]
os.umask(0o077)
AUTH_FAILURES = defaultdict(deque)
AUTH_LOCK = threading.Lock()


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS teams (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    team_id INTEGER NOT NULL REFERENCES teams(id),
                    email TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('owner','tukang','supplier')),
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS invites (
                    token_hash TEXT PRIMARY KEY,
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('owner','tukang','supplier')),
                    expires_at INTEGER NOT NULL,
                    used_at INTEGER
                );
                CREATE TABLE IF NOT EXISTS items (
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    id INTEGER NOT NULL,
                    category INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    unit TEXT NOT NULL,
                    materials TEXT NOT NULL,
                    labor TEXT NOT NULL,
                    PRIMARY KEY(team_id, id)
                );
                CREATE TABLE IF NOT EXISTS rab_lines (
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    item_id INTEGER NOT NULL,
                    quantity REAL NOT NULL CHECK(quantity >= 0),
                    updated_by INTEGER REFERENCES users(id),
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY(team_id, item_id),
                    FOREIGN KEY(team_id, item_id) REFERENCES items(team_id, id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY,
                    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    kind TEXT NOT NULL CHECK(kind IN ('foto','reels','video')),
                    project TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    media BLOB NOT NULL,
                    media_type TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS post_likes (
                    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY(post_id,user_id)
                );
                CREATE TABLE IF NOT EXISTS post_comments (
                    id INTEGER PRIMARY KEY,
                    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    text TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS posts_team_created ON posts(team_id,created_at DESC);
                CREATE INDEX IF NOT EXISTS comments_post_created ON post_comments(post_id,created_at);
            """)
            for team in db.execute("SELECT id FROM teams").fetchall():
                self.seed_items(db, team["id"])

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def password_hash(password, salt=None):
        salt = salt or secrets.token_bytes(16)
        hashed = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=64)
        return salt.hex(), hashed.hex()

    @staticmethod
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def user_count(self):
        with self.connect() as db:
            return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def user_from_session(self, token):
        if not token:
            return None
        now = int(time.time())
        with self.connect() as db:
            row = db.execute("""
                SELECT u.id, u.team_id, u.email, u.name, u.role, t.name AS team_name
                FROM sessions s JOIN users u ON u.id=s.user_id
                JOIN teams t ON t.id=u.team_id
                WHERE s.token_hash=? AND s.expires_at>?
            """, (self.digest(token), now)).fetchone()
            return dict(row) if row else None

    def create_team(self, name, email, user_name, password):
        salt, password_digest = self.password_hash(password)
        now = int(time.time())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                raise APIError(409, "Pengaturan awal sudah selesai.")
            cursor = db.execute("INSERT INTO teams(name,created_at) VALUES(?,?)", (name, now))
            team_id = cursor.lastrowid
            db.execute("""
                INSERT INTO users(team_id,email,name,role,password_salt,password_hash,created_at)
                VALUES(?,?,?,'owner',?,?,?)
            """, (team_id, email, user_name, salt, password_digest, now))
            self.seed_items(db, team_id)
            for item_id, quantity in ((3, 40), (4, 3), (5, 60)):
                db.execute("""
                    INSERT INTO rab_lines(team_id,item_id,quantity,updated_at)
                    VALUES(?,?,?,?)
                """, (team_id, item_id, quantity, now))
            return team_id

    @staticmethod
    def seed_items(db, team_id):
        db.executemany("""
            INSERT OR IGNORE INTO items(team_id,id,category,name,unit,materials,labor)
            VALUES(?,?,?,?,?,?,?)
        """, [
            (team_id, item_id, category, item_name, unit,
             json.dumps(materials), json.dumps(labor))
            for item_id, category, item_name, unit, materials, labor in ITEMS
        ])

    def authenticate(self, email, password):
        with self.connect() as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not row:
            self.password_hash(password, b"\0" * 16)
            return None
        _, candidate = self.password_hash(password, bytes.fromhex(row["password_salt"]))
        return dict(row) if hmac.compare_digest(candidate, row["password_hash"]) else None

    def create_session(self, user_id):
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(?,?,?)",
                       (self.digest(token), user_id, int(time.time()) + SESSION_DAYS * 86400))
        return token

    def items_for(self, team_id):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM items WHERE team_id=? ORDER BY category,id", (team_id,)).fetchall()
            return [{
                "id": r["id"], "c": r["category"], "n": r["name"], "u": r["unit"],
                "b": json.loads(r["materials"]), "p": json.loads(r["labor"]),
            } for r in rows]

    def rab_for(self, team_id):
        with self.connect() as db:
            rows = db.execute("""
                SELECT item_id AS id, quantity AS q FROM rab_lines
                WHERE team_id=? ORDER BY item_id
            """, (team_id,)).fetchall()
            return [dict(row) for row in rows]

    def posts_for(self, team_id, user_id):
        with self.connect() as db:
            rows = db.execute("""
                SELECT p.id,p.user_id,p.kind,p.project,p.caption,p.media_type,p.created_at,
                       u.name AS author,u.role AS author_role,
                       COUNT(DISTINCT l.user_id) AS likes,
                       EXISTS(SELECT 1 FROM post_likes mine
                              WHERE mine.post_id=p.id AND mine.user_id=?) AS liked
                FROM posts p JOIN users u ON u.id=p.user_id
                LEFT JOIN post_likes l ON l.post_id=p.id
                WHERE p.team_id=?
                GROUP BY p.id
                ORDER BY p.created_at DESC,p.id DESC
                LIMIT 100
            """, (user_id, team_id)).fetchall()
            posts = [dict(row) for row in rows]
            for post in posts:
                comments = db.execute("""
                    SELECT c.id,c.text,c.created_at,u.name AS author
                    FROM post_comments c JOIN users u ON u.id=c.user_id
                    WHERE c.post_id=?
                    ORDER BY c.created_at DESC,c.id DESC LIMIT 50
                """, (post["id"],)).fetchall()
                post["comments"] = [dict(comment) for comment in reversed(comments)]
                post["media_url"] = f"/api/media/{post['id']}"
                post["liked"] = bool(post["liked"])
            return posts

    def media_for(self, team_id, post_id):
        with self.connect() as db:
            return db.execute("""
                SELECT media,media_type FROM posts WHERE team_id=? AND id=?
            """, (team_id, post_id)).fetchone()


STORE = Store(DB_PATH)


class Handler(SimpleHTTPRequestHandler):
    server_version = "Konstruksi3in1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def translate_path(self, path):
        if urlparse(path).path in {"/", "/index.html"}:
            return str(ROOT / "index.html")
        return str(ROOT / "__not_found__")

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def end_headers(self):
        harden_headers(self)
        super().end_headers()

    def send_json(self, status, body, extra_headers=()):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        for key, value in extra_headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def body_json(self, max_bytes=16_384):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= max_bytes:
                raise APIError(413, "Request terlalu besar.")
            value = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            raise APIError(400, "JSON tidak valid.")
        if not isinstance(value, dict):
            raise APIError(400, "Body harus berupa objek JSON.")
        return value

    def cookie_token(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
            return cookies["k3i_session"].value if "k3i_session" in cookies else ""
        except Exception:
            return ""

    def set_session_cookie(self, token):
        secure = self.headers.get("X-Forwarded-Proto", "").lower() == "https"
        value = f"k3i_session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_DAYS * 86400}"
        if secure:
            value += "; Secure"
        return ("Set-Cookie", value)

    def clear_session_cookie(self):
        return ("Set-Cookie", "k3i_session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")

    def current_user(self):
        return STORE.user_from_session(self.cookie_token())

    def require_user(self):
        user = self.current_user()
        if not user:
            raise APIError(401, "Silakan masuk kembali.")
        return user

    def require_role(self, user, *roles):
        if user["role"] not in roles:
            raise APIError(403, "Peran Anda tidak diizinkan untuk tindakan ini.")

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            raise APIError(403, "Origin tidak diizinkan.")

    def do_GET(self):
        if not self.path.startswith("/api/"):
            if self.path == "/":
                self.path = "/index.html"
            return super().do_GET()
        try:
            path = urlparse(self.path).path
            if path == "/api/status":
                user = self.current_user()
                return self.send_json(200, {
                    "setupRequired": STORE.user_count() == 0,
                    "user": user,
                    "categories": CATEGORIES,
                })
            user = self.require_user()
            media_match = re.fullmatch(r"/api/media/(\d+)", path)
            if media_match:
                row = STORE.media_for(user["team_id"], int(media_match.group(1)))
                if not row:
                    raise APIError(404, "Media tidak ditemukan.")
                raw = row["media"]
                self.send_response(200)
                self.send_header("Content-Type", row["media_type"])
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "private, max-age=300")
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/me":
                return self.send_json(200, {"user": user})
            if path == "/api/items":
                return self.send_json(200, {"items": STORE.items_for(user["team_id"])})
            if path == "/api/rab":
                return self.send_json(200, {"items": STORE.rab_for(user["team_id"])})
            if path == "/api/posts":
                return self.send_json(200, {"posts": STORE.posts_for(user["team_id"], user["id"])})
            if path == "/api/invites":
                self.require_role(user, "owner")
                with STORE.connect() as db:
                    rows = db.execute("""
                        SELECT role, expires_at FROM invites
                        WHERE team_id=? AND used_at IS NULL AND expires_at>?
                        ORDER BY expires_at
                    """, (user["team_id"], int(time.time()))).fetchall()
                return self.send_json(200, {"invites": [dict(row) for row in rows]})
            raise APIError(404, "Endpoint tidak ditemukan.")
        except APIError as error:
            self.send_json(error.status, {"error": str(error)})

    def do_POST(self):
        try:
            self.check_origin()
            path = urlparse(self.path).path
            user = self.require_user() if path == "/api/posts" or re.fullmatch(
                r"/api/posts/\d+/(?:likes|comments)", path
            ) else None
            body = self.body_json(max_bytes=30_000_000 if path == "/api/posts" else 16_384)
            if path == "/api/bootstrap":
                if STORE.user_count():
                    raise APIError(409, "Pengaturan awal sudah selesai.")
                if not SETUP_TOKEN or not hmac.compare_digest(str(body.get("setupToken", "")), SETUP_TOKEN):
                    raise APIError(403, "Kode setup tidak valid.")
                team_name = clean_text(body.get("teamName"), 100, "Nama tim")
                name = clean_text(body.get("name"), 100, "Nama")
                email = clean_email(body.get("email"))
                password = clean_password(body.get("password"))
                team_id = STORE.create_team(team_name, email, name, password)
                token = STORE.create_session(get_user_id(email))
                user = STORE.user_from_session(token)
                invite = self.create_invite(team_id, "tukang", 7)
                return self.send_json(201, {"user": user, "starterInvite": invite},
                                      [self.set_session_cookie(token)])
            if path == "/api/register":
                invite_code = str(body.get("invite", ""))
                if not re.fullmatch(r"[A-Za-z0-9_-]{30,80}", invite_code):
                    raise APIError(400, "Kode undangan tidak valid.")
                email = clean_email(body.get("email"))
                name = clean_text(body.get("name"), 100, "Nama")
                password = clean_password(body.get("password"))
                now = int(time.time())
                salt, password_digest = STORE.password_hash(password)
                with STORE.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    invite = db.execute("""
                        SELECT * FROM invites WHERE token_hash=? AND used_at IS NULL AND expires_at>?
                    """, (STORE.digest(invite_code), now)).fetchone()
                    if not invite:
                        raise APIError(400, "Undangan tidak valid atau sudah kedaluwarsa.")
                    try:
                        cursor = db.execute("""
                            INSERT INTO users(team_id,email,name,role,password_salt,password_hash,created_at)
                            VALUES(?,?,?,?,?,?,?)
                        """, (invite["team_id"], email, name, invite["role"], salt, password_digest, now))
                    except sqlite3.IntegrityError:
                        raise APIError(409, "Email tersebut sudah terdaftar.")
                    db.execute("UPDATE invites SET used_at=? WHERE token_hash=?", (now, invite["token_hash"]))
                    user_id = cursor.lastrowid
                token = STORE.create_session(user_id)
                user = STORE.user_from_session(token)
                return self.send_json(201, {"user": user}, [self.set_session_cookie(token)])
            if path == "/api/login":
                email = clean_email(body.get("email"))
                password = str(body.get("password", ""))
                if len(password) > 1024:
                    raise APIError(400, "Kredensial tidak valid.")
                throttle_key = STORE.digest(email)
                now = time.time()
                with AUTH_LOCK:
                    if len(AUTH_FAILURES) > 4096:
                        for key in list(AUTH_FAILURES):
                            attempts = AUTH_FAILURES[key]
                            while attempts and attempts[0] < now - 600:
                                attempts.popleft()
                            if not attempts:
                                AUTH_FAILURES.pop(key, None)
                    attempts = AUTH_FAILURES[throttle_key]
                    while attempts and attempts[0] < now - 600:
                        attempts.popleft()
                    if len(attempts) >= 10:
                        raise APIError(429, "Terlalu banyak percobaan masuk. Coba lagi dalam 10 menit.")
                account = STORE.authenticate(email, password)
                if not account:
                    with AUTH_LOCK:
                        AUTH_FAILURES[throttle_key].append(time.time())
                    raise APIError(401, "Email atau kata sandi salah.")
                with AUTH_LOCK:
                    AUTH_FAILURES.pop(throttle_key, None)
                token = STORE.create_session(account["id"])
                return self.send_json(200, {"user": STORE.user_from_session(token)},
                                      [self.set_session_cookie(token)])
            user = user or self.require_user()
            if path == "/api/profile":
                name = clean_text(body.get("name"), 100, "Nama")
                with STORE.connect() as db:
                    db.execute("UPDATE users SET name=? WHERE id=?", (name, user["id"]))
                return self.send_json(200, {"user": STORE.user_from_session(self.cookie_token())})
            if path == "/api/logout":
                token = self.cookie_token()
                with STORE.connect() as db:
                    db.execute("DELETE FROM sessions WHERE token_hash=?", (STORE.digest(token),))
                return self.send_json(200, {"ok": True}, [self.clear_session_cookie()])
            if path == "/api/invites":
                self.require_role(user, "owner")
                role = body.get("role")
                if role not in ROLES - {"owner"}:
                    raise APIError(400, "Peran undangan tidak valid.")
                days = body.get("days", 7)
                if not isinstance(days, int) or not 1 <= days <= 30:
                    raise APIError(400, "Masa berlaku undangan harus 1–30 hari.")
                invite = self.create_invite(user["team_id"], role, days)
                return self.send_json(201, {"invite": invite, "role": role, "days": days})
            if path == "/api/posts":
                project = clean_text(body.get("project"), 100, "Nama proyek")
                caption = clean_text(body.get("caption", ""), 1000, "Keterangan") if body.get("caption") else ""
                media_type = body.get("media_type")
                allowed_media = {"image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm"}
                if media_type not in allowed_media:
                    raise APIError(400, "Format media tidak didukung.")
                encoded = body.get("media")
                if not isinstance(encoded, str) or len(encoded) > 28_000_000:
                    raise APIError(400, "File media tidak valid.")
                try:
                    media = base64.b64decode(encoded, validate=True)
                except (ValueError, base64.binascii.Error):
                    raise APIError(400, "Data media tidak valid.")
                if not 1 <= len(media) <= 20 * 1024 * 1024:
                    raise APIError(413, "Ukuran media maksimal 20 MB.")
                kind = body.get("kind")
                is_video = media_type.startswith("video/")
                if kind not in ({"reels", "video"} if is_video else {"foto"}):
                    raise APIError(400, "Jenis posting tidak cocok dengan file.")
                with STORE.connect() as db:
                    db.execute("""
                        INSERT INTO posts(team_id,user_id,kind,project,caption,media,media_type,created_at)
                        VALUES(?,?,?,?,?,?,?,?)
                    """, (user["team_id"], user["id"], kind, project, caption, media,
                          media_type, int(time.time())))
                return self.send_json(201, {
                    "posts": STORE.posts_for(user["team_id"], user["id"]),
                })
            match = re.fullmatch(r"/api/posts/(\d+)/likes", path)
            if match:
                post_id = int(match.group(1))
                now = int(time.time())
                with STORE.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    exists = db.execute(
                        "SELECT 1 FROM posts WHERE id=? AND team_id=?",
                        (post_id, user["team_id"]),
                    ).fetchone()
                    if not exists:
                        raise APIError(404, "Postingan tidak ditemukan.")
                    liked = db.execute(
                        "SELECT 1 FROM post_likes WHERE post_id=? AND user_id=?",
                        (post_id, user["id"]),
                    ).fetchone()
                    if liked:
                        db.execute("DELETE FROM post_likes WHERE post_id=? AND user_id=?",
                                   (post_id, user["id"]))
                    else:
                        db.execute("INSERT INTO post_likes(post_id,user_id,created_at) VALUES(?,?,?)",
                                   (post_id, user["id"], now))
                return self.send_json(200, {
                    "posts": STORE.posts_for(user["team_id"], user["id"]),
                })
            match = re.fullmatch(r"/api/posts/(\d+)/comments", path)
            if match:
                post_id = int(match.group(1))
                text = clean_text(body.get("text"), 500, "Komentar")
                with STORE.connect() as db:
                    exists = db.execute(
                        "SELECT 1 FROM posts WHERE id=? AND team_id=?",
                        (post_id, user["team_id"]),
                    ).fetchone()
                    if not exists:
                        raise APIError(404, "Postingan tidak ditemukan.")
                    db.execute("""
                        INSERT INTO post_comments(post_id,user_id,text,created_at)
                        VALUES(?,?,?,?)
                    """, (post_id, user["id"], text, int(time.time())))
                return self.send_json(201, {
                    "posts": STORE.posts_for(user["team_id"], user["id"]),
                })
            match = re.fullmatch(r"/api/rab/(\d+)", path)
            if match:
                item_id = int(match.group(1))
                quantity = body.get("quantity")
                if not isinstance(quantity, (int, float)) or isinstance(quantity, bool) or not 0 <= quantity <= 1_000_000:
                    raise APIError(400, "Jumlah harus antara 0 dan 1.000.000.")
                if not any(item["id"] == item_id for item in STORE.items_for(user["team_id"])):
                    raise APIError(404, "Item material tidak ditemukan.")
                with STORE.connect() as db:
                    if quantity == 0:
                        db.execute("DELETE FROM rab_lines WHERE team_id=? AND item_id=?",
                                   (user["team_id"], item_id))
                    else:
                        db.execute("""
                            INSERT INTO rab_lines(team_id,item_id,quantity,updated_by,updated_at)
                            VALUES(?,?,?,?,?)
                            ON CONFLICT(team_id,item_id) DO UPDATE SET
                                quantity=excluded.quantity,updated_by=excluded.updated_by,updated_at=excluded.updated_at
                        """, (user["team_id"], item_id, quantity, user["id"], int(time.time())))
                return self.send_json(200, {"items": STORE.rab_for(user["team_id"])})
            match = re.fullmatch(r"/api/items/(\d+)/price", path)
            if match:
                self.require_role(user, "owner", "supplier")
                item_id = int(match.group(1))
                tier = body.get("tier")
                materials = body.get("materials")
                labor = body.get("labor")
                if not isinstance(tier, int) or not 0 <= tier <= 2:
                    raise APIError(400, "Tier harga tidak valid.")
                if any(not isinstance(n, int) or isinstance(n, bool) or not 0 <= n <= 10_000_000_000
                       for n in (materials, labor)):
                    raise APIError(400, "Harga harus bilangan bulat nonnegatif.")
                with STORE.connect() as db:
                    row = db.execute("SELECT materials,labor FROM items WHERE team_id=? AND id=?",
                                     (user["team_id"], item_id)).fetchone()
                    if not row:
                        raise APIError(404, "Item material tidak ditemukan.")
                    material_prices, labor_prices = json.loads(row["materials"]), json.loads(row["labor"])
                    material_prices[tier], labor_prices[tier] = materials, labor
                    db.execute("UPDATE items SET materials=?,labor=? WHERE team_id=? AND id=?",
                               (json.dumps(material_prices), json.dumps(labor_prices), user["team_id"], item_id))
                return self.send_json(200, {"items": STORE.items_for(user["team_id"])})
            raise APIError(404, "Endpoint tidak ditemukan.")
        except APIError as error:
            self.send_json(error.status, {"error": str(error)})
        except sqlite3.IntegrityError:
            self.send_json(409, {"error": "Data bertabrakan. Muat ulang lalu coba lagi."})
        except (TypeError, ValueError):
            self.send_json(400, {"error": "Data permintaan tidak valid."})

    def create_invite(self, team_id, role, days):
        invite = secrets.token_urlsafe(32)
        with STORE.connect() as db:
            db.execute("INSERT INTO invites(token_hash,team_id,role,expires_at) VALUES(?,?,?,?)",
                       (STORE.digest(invite), team_id, role, int(time.time()) + days * 86400))
        return invite

    def do_DELETE(self):
        try:
            self.check_origin()
            user = self.require_user()
            match = re.fullmatch(r"/api/rab/(\d+)", urlparse(self.path).path)
            if not match:
                raise APIError(404, "Endpoint tidak ditemukan.")
            with STORE.connect() as db:
                db.execute("DELETE FROM rab_lines WHERE team_id=? AND item_id=?",
                           (user["team_id"], int(match.group(1))))
            self.send_json(200, {"items": STORE.rab_for(user["team_id"])})
        except APIError as error:
            self.send_json(error.status, {"error": str(error)})

    def do_PATCH(self):
        try:
            self.check_origin()
            user = self.require_user()
            body = self.body_json()
            match = re.fullmatch(r"/api/rab/(\d+)", urlparse(self.path).path)
            if not match:
                raise APIError(404, "Endpoint tidak ditemukan.")
            item_id = int(match.group(1))
            quantity = body.get("add")
            if not isinstance(quantity, (int, float)) or isinstance(quantity, bool) or not 0 < quantity <= 1_000_000:
                raise APIError(400, "Jumlah tambahan harus lebih dari 0 dan maksimal 1.000.000.")
            with STORE.connect() as db:
                db.execute("""
                    INSERT INTO rab_lines(team_id,item_id,quantity,updated_by,updated_at)
                    VALUES(?,?,?,?,?)
                    ON CONFLICT(team_id,item_id) DO UPDATE SET
                        quantity=rab_lines.quantity+excluded.quantity,
                        updated_by=excluded.updated_by,updated_at=excluded.updated_at
                """, (user["team_id"], item_id, quantity, user["id"], int(time.time())))
            self.send_json(200, {"items": STORE.rab_for(user["team_id"])})
        except APIError as error:
            self.send_json(error.status, {"error": str(error)})
        except sqlite3.IntegrityError:
            self.send_json(404, {"error": "Item material tidak ditemukan."})


def harden_headers(handler):
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "same-origin")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Content-Security-Policy",
                        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                        "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                        "img-src 'self' data: blob:; media-src 'self' blob:; "
                        "base-uri 'none'; frame-ancestors 'none'")


def clean_text(value, limit, label):
    if not isinstance(value, str):
        raise APIError(400, f"{label} wajib diisi.")
    value = value.strip()
    if not value or len(value) > limit:
        raise APIError(400, f"{label} tidak valid.")
    return value


def clean_email(value):
    if not isinstance(value, str):
        raise APIError(400, "Email tidak valid.")
    email = value.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise APIError(400, "Email tidak valid.")
    return email


def clean_password(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 1024:
        raise APIError(400, "Kata sandi harus minimal 12 karakter.")
    return value


def get_user_id(email):
    with STORE.connect() as db:
        row = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not row:
            raise APIError(500, "Akun awal gagal dibuat.")
        return row["id"]


if __name__ == "__main__":
    if not SETUP_TOKEN:
        SETUP_TOKEN = secrets.token_urlsafe(32)
        print(f"Kode setup awal (simpan aman): {SETUP_TOKEN}", flush=True)
    print(f"Konstruksi 3in1 berjalan di port {PORT}; SQLite: {DB_PATH}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
