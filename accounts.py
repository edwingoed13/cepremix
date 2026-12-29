"""
Cuentas de usuario y biblioteca personal (playlists, favoritos, historial) por usuario.

- Base de datos: SQLite en `cepremix.db` (cambiar con CEPREMIX_DB). Viene con Python.
- Contraseñas: bcrypt. Sesiones: token aleatorio que viaja como `Authorization: Bearer`;
  en la base solo se guarda su SHA-256.
- Registro: abierto (pensado para la red de la oficina). Si se define REGISTRATION_CODE,
  hace falta ese código para crear cuenta.
- Correo: si hay SMTP configurado (ver mailer.py), la cuenta solo se crea tras escribir el código
  de 6 cifras enviado al correo. Con REGISTER_WITH_ACCESS=on, a quien llega por Cloudflare el
  código se lo manda Cloudflare Access (como al crear salas). Sin ninguno de los dos se crea
  directamente y el correo queda sin verificar.
- Google: el navegador entrega un ID token firmado por Google y aquí se comprueba su firma,
  destinatario y caducidad. La cuenta se reconoce por el `sub` de Google. Solo se une a una cuenta
  con contraseña si esta tiene el mismo correo ya verificado y Google es quien gestiona ese correo.
  No hace falta el secreto de cliente.
- Biblioteca: un documento JSON por usuario con versión. El cliente sube el documento
  completo con la versión en la que se basó; si otro dispositivo guardó antes, responde
  409 con lo del servidor para que el cliente lo fusione y reintente.
"""
import hashlib
import json
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, Optional

import bcrypt
import jwt
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

import mailer  # antes de leer el entorno: carga cepremix.env si existe

DB_PATH = os.getenv("CEPREMIX_DB", "cepremix.db")
REGISTRATION_CODE = os.getenv("REGISTRATION_CODE", "").strip()
# Es público (viaja al navegador). Vacío = sin acceso con Google.
GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID", "924511687064-05ddc789440a3q7lciqepo8rm3na7qtu.apps.googleusercontent.com"
).strip()
# Opcional: limitar a ciertos dominios de correo, separados por comas (p. ej. "cepreuna.info")
GOOGLE_ALLOWED_DOMAINS = {
    d.strip().lower().lstrip("@") for d in os.getenv("GOOGLE_ALLOWED_DOMAINS", "").split(",") if d.strip()
}
GOOGLE_ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
_google_keys = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=10)
SESSION_TTL = 90 * 24 * 3600  # 90 días sin uso -> la sesión caduca
MAX_LIBRARY_BYTES = 2 * 1024 * 1024
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,24}$")
EMAIL_RE = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
    r"@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])"
)
COMMON_PASSWORDS = {
    "password1", "password12", "password123", "passw0rd", "qwerty12", "qwerty123", "abc12345", "abcd1234",
    "abc123456", "a1234567", "a12345678", "a123456789", "1234567a", "12345678a", "123456789a", "1q2w3e4r",
    "1q2w3e4r5t", "1qaz2wsx", "admin123", "admin1234", "iloveyou1", "hola1234", "hola12345", "contraseña1",
    "contraseña123", "contrasena1", "contrasena123", "clave123", "clave1234", "peru1234", "puno1234",
    "cepreuna1", "cepreuna123", "cepremix1", "cepremix123",
}
REGISTER_WITH_ACCESS = os.getenv("REGISTER_WITH_ACCESS", "").strip().lower() in ("1", "on", "true", "yes")
# La pone main.py: identidad (con `email`) que Cloudflare Access comprobó, o None
access_identity: Optional[Callable[[Request], Optional[Dict[str, Any]]]] = None
CODE_TTL = 15 * 60
CODE_ATTEMPTS = 5
RESEND_WAIT = 60
# Tope de correos: por destinatario y por IP cada hora, y en total cada día (Gmail corta en ~500)
MAX_MAILS_EMAIL_HOUR = 5
MAX_MAILS_IP_HOUR = 30
MAX_MAILS_DAY = 300
AVATAR_STYLES = {"initials", "headphones", "music", "disc", "star"}

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with _lock, _connect() as c:
        c.execute("PRAGMA journal_mode = WAL")
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            TEXT PRIMARY KEY,
                username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name  TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at    REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at REAL NOT NULL,
                last_seen  REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS libraries (
                user_id    TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                data       TEXT NOT NULL,
                version    INTEGER NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pending_registrations (
                id            TEXT PRIMARY KEY,
                username      TEXT NOT NULL,
                display_name  TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                email         TEXT NOT NULL,
                code_hash     TEXT NOT NULL,
                attempts      INTEGER NOT NULL DEFAULT 0,
                sent_at       REAL NOT NULL,
                expires_at    REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS mail_log (
                email   TEXT NOT NULL,
                ip      TEXT NOT NULL,
                sent_at REAL NOT NULL
            );
            """
        )
        columns = {row["name"] for row in c.execute("PRAGMA table_info(users)")}
        if "avatar_style" not in columns:
            c.execute("ALTER TABLE users ADD COLUMN avatar_style TEXT NOT NULL DEFAULT 'initials'")
        if "google_sub" not in columns:
            c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL")
        if "email" not in columns:
            c.execute("ALTER TABLE users ADD COLUMN email TEXT")
            c.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
        # Solo un correo verificado es de alguien: uno sin verificar no debe bloquear a su dueño
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email ON users(email) WHERE email_verified = 1")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public(row: sqlite3.Row) -> Dict[str, Any]:
    return {"id": row["id"], "username": row["username"], "display_name": row["display_name"], "avatar_style": row["avatar_style"]}


def _new_session(c: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    c.execute(
        "INSERT INTO auth_sessions (token_hash, user_id, created_at, last_seen) VALUES (?, ?, ?, ?)",
        (_hash_token(token), user_id, now, now),
    )
    return token


def user_from_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Usuario dueño de un token de sesión válido (o None). Renueva last_seen."""
    if not token:
        return None
    th = _hash_token(token)
    now = time.time()
    with _lock, _connect() as c:
        row = c.execute(
            "SELECT u.*, s.last_seen FROM auth_sessions s JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
            (th,),
        ).fetchone()
        if not row:
            return None
        if now - row["last_seen"] > SESSION_TTL:
            c.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (th,))
            return None
        if now - row["last_seen"] > 3600:  # no escribir en cada petición
            c.execute("UPDATE auth_sessions SET last_seen = ? WHERE token_hash = ?", (now, th))
        return _public(row)


def _bearer(request: Request) -> Optional[str]:
    h = request.headers.get("authorization") or ""
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def current_user(request: Request) -> Optional[Dict[str, Any]]:
    return user_from_token(_bearer(request))


def _unauthorized() -> JSONResponse:
    return JSONResponse({"error": "Inicia sesión para continuar"}, status_code=401)


router = APIRouter(prefix="/api")


def _verification(request: Request) -> Optional[str]:
    """Cómo se confirma el correo de quien se registra: 'code', 'cloudflare' o None."""
    if mailer.enabled():
        return "code"
    if REGISTER_WITH_ACCESS and access_identity and "cf-connecting-ip" in request.headers:
        return "cloudflare"
    return None


@router.get("/auth/config")
def auth_config(request: Request):
    method = _verification(request)
    return {"registration_code_required": bool(REGISTRATION_CODE), "google_client_id": GOOGLE_CLIENT_ID or None,
            "email_verification": bool(method), "verification_method": method}


def _error(message: str, status: int, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


def _password_problem(password: str, username: str, email: str) -> Optional[str]:
    low = password.lower()
    if len(password) < 8:
        return "La contraseña debe tener al menos 8 caracteres"
    if len(password.encode("utf-8")) > 72:  # límite de bcrypt
        return "La contraseña es demasiado larga (máximo 72 caracteres)"
    if not any(ch.isalpha() for ch in password) or not re.search(r"[0-9]", password):
        return "La contraseña debe combinar letras y números"
    if any(len(part) >= 4 and part in low for part in (username.lower(), email.split("@")[0])):
        return "La contraseña no puede contener tu usuario ni tu correo"
    if low in COMMON_PASSWORDS:
        return "Esa contraseña es muy común. Elige otra"
    return None


def _taken(c: sqlite3.Connection, username: str, email: str, only_verified: bool = True) -> Optional[JSONResponse]:
    if c.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        return _error("Ese usuario ya existe. Prueba con otro", 409, field="username")
    row = c.execute(
        "SELECT google_sub, password_hash FROM users WHERE email = ? AND email_verified >= ?",
        (email, int(only_verified)),
    ).fetchone()
    if row and row["google_sub"] and not row["password_hash"]:
        return _error("Ese correo ya tiene cuenta. Entra con el botón de Google", 409, field="email")
    if row:
        return _error("Ese correo ya tiene cuenta. Inicia sesión", 409, field="email")
    return None


def _create_user(
    c: sqlite3.Connection, username: str, display_name: str, pw_hash: str, email: str, verified: bool
) -> Dict[str, Any]:
    user_id = "a_" + secrets.token_hex(6)
    c.execute(
        "INSERT INTO users (id, username, display_name, password_hash, created_at, email, email_verified) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, username, display_name, pw_hash, time.time(), email, int(verified)),
    )
    row = c.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"token": _new_session(c, user_id), "user": _public(row)}


def _client_ip(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")


def _reserve_mail(c: sqlite3.Connection, email: str, ip: str) -> Optional[JSONResponse]:
    """Anota un envío, o devuelve el error si ya se han mandado demasiados."""
    now = time.time()
    c.execute("DELETE FROM mail_log WHERE sent_at < ?", (now - 86400,))
    count = lambda where, *args: c.execute(f"SELECT COUNT(*) FROM mail_log WHERE {where}", args).fetchone()[0]
    if (
        count("email = ? AND sent_at > ?", email, now - 3600) >= MAX_MAILS_EMAIL_HOUR
        or count("ip = ? AND sent_at > ?", ip, now - 3600) >= MAX_MAILS_IP_HOUR
        or count("1 = 1") >= MAX_MAILS_DAY
    ):
        return _error("Se han pedido demasiados códigos. Inténtalo más tarde", 429)
    c.execute("INSERT INTO mail_log (email, ip, sent_at) VALUES (?, ?, ?)", (email, ip, now))
    return None


def _send_code(email: str, code: str) -> Optional[JSONResponse]:
    """Envía el código (sin el candado de la base: el SMTP puede tardar segundos)."""
    try:
        mailer.send_code(email, code, CODE_TTL // 60)
        return None
    except smtplib.SMTPRecipientsRefused:
        return _error("Ese correo no existe o no acepta mensajes. Revísalo", 400, field="email")
    except (OSError, smtplib.SMTPException) as e:
        print(f"[CORREO] No se pudo enviar: {type(e).__name__}")  # sin el correo de la persona
        return _error("No pudimos enviar el correo. Inténtalo de nuevo en unos minutos", 502)


def _new_code(pending: str) -> tuple:
    code = f"{secrets.randbelow(1_000_000):06d}"
    return code, _hash_token(pending + code)


@router.post("/auth/register")
def register(
    request: Request,
    username: str = Body(...),
    password: str = Body(...),
    email: str = Body(""),
    display_name: str = Body(""),
    code: str = Body(""),
):
    """Crea la cuenta o, si hay correo configurado, manda el código y devuelve `pending`."""
    username = username.strip()
    email = email.strip().lower()
    display_name = (display_name or "").strip()[:40] or username
    if REGISTRATION_CODE and not secrets.compare_digest(code.strip().encode(), REGISTRATION_CODE.encode()):
        return _error("Código de registro incorrecto", 403, field="code")
    if not USERNAME_RE.match(username):
        return _error("Usuario: 3 a 24 caracteres (letras, números, punto, guion o guion bajo)", 400, field="username")
    if len(email) > 254 or len(email.split("@")[0]) > 64 or not EMAIL_RE.fullmatch(email):
        return _error("Escribe un correo válido, por ejemplo ana@gmail.com", 400, field="email")
    problem = _password_problem(password, username, email)
    if problem:
        return _error(problem, 400, field="password")
    pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    method = _verification(request)
    if not method:
        with _lock, _connect() as c:
            taken = _taken(c, username, email, only_verified=False)
            return taken or _create_user(c, username, display_name, pw_hash, email, False)

    now = time.time()
    pending = secrets.token_urlsafe(24)
    mail_code, code_hash = _new_code(pending)
    with _lock, _connect() as c:
        c.execute("DELETE FROM pending_registrations WHERE expires_at < ?", (now,))
        problem = _taken(c, username, email) or _reserve_mail(c, email, _client_ip(request))
        if problem:
            return problem
        c.execute(
            "INSERT INTO pending_registrations "
            "(id, username, display_name, password_hash, email, code_hash, sent_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (pending, username, display_name, pw_hash, email, code_hash, now, now + CODE_TTL),
        )
    if method == "cloudflare":  # el código lo manda y lo comprueba Access; ver confirm_with_access
        return {"pending": pending, "email": email, "method": method, "resend_in": 0, "expires_in": CODE_TTL}
    failed = _send_code(email, mail_code)
    if failed:
        with _lock, _connect() as c:
            c.execute("DELETE FROM pending_registrations WHERE id = ?", (pending,))
        return failed
    return {"pending": pending, "email": email, "resend_in": RESEND_WAIT, "expires_in": CODE_TTL}


def _pending(c: sqlite3.Connection, pending: str) -> Optional[sqlite3.Row]:
    return c.execute(
        "SELECT * FROM pending_registrations WHERE id = ? AND expires_at > ?", (pending, time.time())
    ).fetchone()


def _finish(c: sqlite3.Connection, row: sqlite3.Row) -> Any:
    """Correo confirmado: crea la cuenta, salvo que alguien se quedara antes con el usuario o el correo."""
    c.execute("DELETE FROM pending_registrations WHERE id = ?", (row["id"],))
    return _taken(c, row["username"], row["email"]) or _create_user(
        c, row["username"], row["display_name"], row["password_hash"], row["email"], True
    )


@router.post("/auth/register/verify")
def verify_registration(pending: str = Body(...), code: str = Body(...)):
    with _lock, _connect() as c:
        row = _pending(c, pending)
        if not row:
            return _error("El registro caducó. Vuelve a crear la cuenta", 410)
        if row["attempts"] >= CODE_ATTEMPTS:
            return _error("Demasiados intentos. Pide un código nuevo", 429)
        if not secrets.compare_digest(_hash_token(pending + re.sub(r"\s", "", code)), row["code_hash"]):
            c.execute("UPDATE pending_registrations SET attempts = attempts + 1 WHERE id = ?", (pending,))
            left = CODE_ATTEMPTS - row["attempts"] - 1
            if not left:
                return _error("Demasiados intentos. Pide un código nuevo", 429)
            return _error(f"Código incorrecto. Te queda{'n' if left > 1 else ''} {left} intento{'s' if left > 1 else ''}", 400)
        return _finish(c, row)


@router.post("/auth/register/access")
def confirm_with_access(request: Request, pending: str = Body(..., embed=True)):
    """Termina el registro con el correo que Cloudflare Access acaba de comprobar."""
    identity = access_identity(request) if access_identity else None
    email = str((identity or {}).get("email") or "").strip().lower()
    if not email:
        return _error("Cloudflare aún no ha confirmado tu correo", 403, reason="access_required")
    with _lock, _connect() as c:
        row = _pending(c, pending)
        if not row:
            return _error("El registro caducó. Vuelve a crear la cuenta", 410)
        if email != row["email"]:
            return _error(f"Confirmaste {email}, pero te registraste con {row['email']}", 409, reason="other_email")
        return _finish(c, row)


@router.post("/auth/register/resend")
def resend_code(request: Request, pending: str = Body(..., embed=True)):
    if not mailer.enabled():
        return _error("El código lo envía Cloudflare. Vuelve a crear la cuenta", 409)
    now = time.time()
    code, code_hash = _new_code(pending)
    with _lock, _connect() as c:
        row = _pending(c, pending)
        if not row:
            return _error("El registro caducó. Vuelve a crear la cuenta", 410)
        wait = int(row["sent_at"] + RESEND_WAIT - now + 0.999)
        if wait > 0:
            return _error(f"Espera {wait} s para pedir otro código", 429, resend_in=wait)
        problem = _reserve_mail(c, row["email"], _client_ip(request))
        if problem:
            return problem
        c.execute(
            "UPDATE pending_registrations SET code_hash = ?, attempts = 0, sent_at = ?, expires_at = ? WHERE id = ?",
            (code_hash, now, now + CODE_TTL, pending),
        )
    return _send_code(row["email"], code) or {
        "pending": pending, "email": row["email"], "resend_in": RESEND_WAIT, "expires_in": CODE_TTL,
    }


@router.post("/auth/login")
def login(username: str = Body(...), password: str = Body(...)):
    """`username` puede ser también el correo verificado (un usuario nunca lleva @)."""
    name = username.strip()
    with _lock, _connect() as c:
        row = c.execute(
            "SELECT * FROM users WHERE username = ? OR (email = ? AND email_verified = 1)", (name, name.lower())
        ).fetchone()
    # Las cuentas de Google no tienen contraseña (hash vacío). bcrypt solo mira 72 bytes.
    ok = bool(row and row["password_hash"]) and bcrypt.checkpw(
        password.encode("utf-8")[:72], row["password_hash"].encode("utf-8")
    )
    if not ok:
        time.sleep(0.6)  # frena intentos por fuerza bruta (corre en un hilo del pool)
        return _error("Usuario o contraseña incorrectos", 401)
    with _lock, _connect() as c:
        token = _new_session(c, row["id"])
    return {"token": token, "user": _public(row)}


def _google_claims(credential: str) -> Dict[str, Any]:
    """Datos del ID token tras comprobar firma, destinatario, emisor y caducidad."""
    key = _google_keys.get_signing_key_from_jwt(credential).key
    return jwt.decode(
        credential, key, algorithms=["RS256"], audience=GOOGLE_CLIENT_ID, issuer=GOOGLE_ISSUERS,
        leeway=30, options={"require": ["exp", "iat", "sub", "aud", "iss"]},
    )


def _free_username(c: sqlite3.Connection, email: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "", email.split("@")[0])[:18]
    if len(base) < 3:
        base = "usuario"
    name = base
    while c.execute("SELECT 1 FROM users WHERE username = ?", (name,)).fetchone():
        name = f"{base}-{secrets.token_hex(2)}"
    return name


@router.post("/auth/google")
def google_login(credential: str = Body(...), code: str = Body("")):
    if not GOOGLE_CLIENT_ID:
        return JSONResponse({"error": "El acceso con Google no está activado"}, status_code=404)
    try:
        claims = _google_claims(credential)
    except jwt.PyJWKClientConnectionError:
        return JSONResponse({"error": "No se pudo contactar con Google. Inténtalo de nuevo"}, status_code=503)
    except jwt.PyJWTError as e:
        print(f"[GOOGLE] Acceso rechazado: {type(e).__name__}")
        return JSONResponse({"error": "Google no pudo confirmar tu cuenta. Inténtalo de nuevo"}, status_code=401)
    email = str(claims.get("email") or "").lower()
    if not email or claims.get("email_verified") is not True:
        return JSONResponse({"error": "Tu correo de Google no está verificado"}, status_code=403)
    if GOOGLE_ALLOWED_DOMAINS and email.rsplit("@", 1)[-1] not in GOOGLE_ALLOWED_DOMAINS:
        return JSONResponse({"error": "Usa tu correo institucional para entrar"}, status_code=403)

    sub = claims["sub"]
    with _lock, _connect() as c:
        row = c.execute("SELECT * FROM users WHERE google_sub = ?", (sub,)).fetchone()
        owner = c.execute("SELECT * FROM users WHERE email = ? AND email_verified = 1", (email,)).fetchone()
        if row and not row["email"] and not owner:  # cuentas creadas antes de guardar el correo
            c.execute("UPDATE users SET email = ?, email_verified = 1 WHERE id = ?", (email, row["id"]))
        if not row and owner:
            # Google solo da fe de correos que gestiona él: Gmail o un dominio de Workspace (`hd`)
            if owner["google_sub"] or not (email.endswith("@gmail.com") or claims.get("hd")):
                return _error("Ese correo ya tiene cuenta. Entra con tu usuario y contraseña", 409)
            c.execute("UPDATE users SET google_sub = ? WHERE id = ?", (sub, owner["id"]))
            row = owner
        if not row:
            if REGISTRATION_CODE and not secrets.compare_digest(code.strip().encode(), REGISTRATION_CODE.encode()):
                return JSONResponse(
                    {"error": "Primera vez con Google: escribe el código en «Crear cuenta» y vuelve a pulsar Google"},
                    status_code=403,
                )
            username = _free_username(c, email)
            name = str(claims.get("name") or "").strip()[:40] or username
            c.execute(
                "INSERT INTO users (id, username, display_name, password_hash, created_at, google_sub, email, email_verified) "
                "VALUES (?, ?, ?, '', ?, ?, ?, 1)",
                ("a_" + secrets.token_hex(6), username, name, time.time(), sub, email),
            )
            row = c.execute("SELECT * FROM users WHERE google_sub = ?", (sub,)).fetchone()
        token = _new_session(c, row["id"])
    return {"token": token, "user": _public(row)}


@router.post("/auth/logout")
def logout(request: Request):
    token = _bearer(request)
    if token:
        with _lock, _connect() as c:
            c.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_hash_token(token),))
    return {"ok": True}


@router.get("/auth/me")
def me(request: Request):
    user = current_user(request)
    return {"user": user} if user else _unauthorized()


@router.patch("/me/profile")
def update_profile(request: Request, display_name: str = Body(...), avatar_style: str = Body("initials")):
    user = current_user(request)
    if not user:
        return _unauthorized()
    name = display_name.strip()
    if not 2 <= len(name) <= 40:
        return JSONResponse({"error": "El nombre debe tener entre 2 y 40 caracteres"}, status_code=400)
    if avatar_style not in AVATAR_STYLES:
        return JSONResponse({"error": "Avatar no válido"}, status_code=400)
    with _lock, _connect() as c:
        c.execute("UPDATE users SET display_name = ?, avatar_style = ? WHERE id = ?", (name, avatar_style, user["id"]))
        row = c.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    return {"user": _public(row)}


EMPTY_LIBRARY = {"favorites": [], "history": [], "playlists": []}


def _read_library(c: sqlite3.Connection, user_id: str) -> Dict[str, Any]:
    row = c.execute("SELECT data, version FROM libraries WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"data": EMPTY_LIBRARY, "version": 0}
    return {"data": json.loads(row["data"]), "version": row["version"]}


@router.get("/me/library")
def get_library(request: Request):
    user = current_user(request)
    if not user:
        return _unauthorized()
    with _lock, _connect() as c:
        return _read_library(c, user["id"])


@router.put("/me/library")
def put_library(request: Request, data: Dict[str, Any] = Body(...), base_version: int = Body(0)):
    user = current_user(request)
    if not user:
        return _unauthorized()
    clean = {k: data.get(k) if isinstance(data.get(k), list) else [] for k in EMPTY_LIBRARY}
    raw = json.dumps(clean, ensure_ascii=False)
    if len(raw.encode("utf-8")) > MAX_LIBRARY_BYTES:
        return JSONResponse({"error": "La biblioteca es demasiado grande"}, status_code=413)
    with _lock, _connect() as c:
        current = _read_library(c, user["id"])
        if base_version != current["version"]:
            # Otro dispositivo guardó antes: devolver lo del servidor para fusionar
            return JSONResponse({"error": "conflict", **current}, status_code=409)
        version = current["version"] + 1
        c.execute(
            "INSERT INTO libraries (user_id, data, version, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, version = excluded.version, "
            "updated_at = excluded.updated_at",
            (user["id"], raw, version, time.time()),
        )
    return {"version": version}
