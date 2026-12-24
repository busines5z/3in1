#!/usr/bin/env python3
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
SETUP_TOKEN = os.environ.get("K3I_SETUP_TOKEN", "")
SESSION_DAYS = 30
ROLES = {"owner", "tukang", "supplier"}
ITEMS = [
    (3, 1, "Semen 40kg", "sak", [52000, 62000, 68000], [0, 0, 0]),
    (4, 1, "Pasir pasang", "m³", [280000, 320000, 360000], [0, 0, 0]),
    (5, 1, "Besi beton ulir 10mm", "btg", [75000, 88000, 105000], [5000, 6000, 7000]),
    (6, 1, "Bata ringan hebel", "m³", [700000, 820000, 950000], [90000, 100000, 115000]),
    (7, 2, "Baja ringan kanal C", "btg", [85000, 95000, 110000], [10000, 12000, 15000]),
    (9, 3, "Keramik lantai 40x40", "m²", [70000, 110000, 180000], [35000, 40000, 45000]),
    (10, 3, "Plafon gypsum", "m²", [70000, 85000, 110000], [45000, 50000, 60000]),
    (13, 5, "Cat dinding interior 5kg", "kaleng", [180000, 320000, 550000], [25000, 30000, 35000]),
    (16, 6, "Kloset duduk", "unit", [450000, 850000, 2500000], [150000, 200000, 300000]),
]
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
            """)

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
            for item_id, category, item_name, unit, materials, labor in ITEMS:
                db.execute("""
                    INSERT INTO items(team_id,id,category,name,unit,materials,labor)
                    VALUES(?,?,?,?,?,?,?)
                """, (team_id, item_id, category, item_name, unit,
                      json.dumps(materials), json.dumps(labor)))
            for item_id, quantity in ((3, 40), (4, 3), (5, 60)):
                db.execute("""
                    INSERT INTO rab_lines(team_id,item_id,quantity,updated_at)
                    VALUES(?,?,?,?)
                """, (team_id, item_id, quantity, now))
            return team_id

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

    def body_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 16_384:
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
            if path == "/api/me":
                return self.send_json(200, {"user": user})
            if path == "/api/items":
                return self.send_json(200, {"items": STORE.items_for(user["team_id"])})
            if path == "/api/rab":
                return self.send_json(200, {"items": STORE.rab_for(user["team_id"])})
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
            body = self.body_json()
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
            user = self.require_user()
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
                        "img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'")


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
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
