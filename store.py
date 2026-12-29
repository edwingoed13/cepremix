"""
Canciones, letras, salas y sesiones de sala en SQLite (la misma base que las cuentas, `cepremix.db`).

Sustituye a db.json, rooms.json y sessions.json: cada cambio escribe solo su fila, dentro de una
transacción, y un corte de luz no deja datos a medias. La primera vez importa los JSON que
encuentre y los deja intactos como respaldo.
"""
import json
import os
import sqlite3
import threading
import time
import zlib
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional

_conn: Optional[sqlite3.Connection] = None
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id         TEXT PRIMARY KEY,
    title      TEXT,
    uploader   TEXT,
    seconds    REAL,
    thumbnail  TEXT,
    mode       TEXT,
    timestamp  REAL,
    extra      TEXT NOT NULL DEFAULT '{}',  -- resto de campos (stream_url, url, error...)
    requested_by TEXT,                      -- último usuario que la pidió en una sala
    requested_at REAL
);
CREATE INDEX IF NOT EXISTS tracks_mode ON tracks(mode);
CREATE TABLE IF NOT EXISTS rooms (
    id               TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    created_by       TEXT,
    is_public        INTEGER NOT NULL DEFAULT 1,
    password_hash    TEXT,
    owner_token_hash TEXT
);
CREATE TABLE IF NOT EXISTS room_queue (
    room_id  TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    track_id TEXT NOT NULL,
    PRIMARY KEY (room_id, position)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS room_sessions (
    token      TEXT PRIMARY KEY,
    room_id    TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS track_requests (  -- historial: quién pidió o buscó qué
    id       INTEGER PRIMARY KEY,
    action   TEXT NOT NULL,                  -- 'pidio' (en una sala) o 'busco'
    user_id  TEXT,                           -- NULL = sin cuenta
    username TEXT NOT NULL,
    track_id TEXT,                           -- solo en 'pidio'
    query    TEXT,                           -- solo en 'busco'
    room_id  TEXT,
    at       REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS track_requests_user ON track_requests(user_id, at);
CREATE INDEX IF NOT EXISTS track_requests_track ON track_requests(track_id);
CREATE TABLE IF NOT EXISTS lyrics (
    song_key   TEXT PRIMARY KEY,            -- "artista|título" normalizados
    data       BLOB NOT NULL,               -- JSON comprimido; lista vacía = no tiene letra
    fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS json_imports (
    file        TEXT PRIMARY KEY,
    imported_at REAL NOT NULL
);
-- Lo mismo que track_requests, para leerlo directamente al abrir la base
CREATE VIEW IF NOT EXISTS pedidos AS
    SELECT datetime(r.at, 'unixepoch', 'localtime') AS fecha, r.username AS usuario, r.action AS accion,
           COALESCE(t.title, r.query, r.track_id) AS musica, t.uploader AS artista, rooms.name AS sala
    FROM track_requests r LEFT JOIN tracks t ON t.id = r.track_id LEFT JOIN rooms ON rooms.id = r.room_id
    ORDER BY r.at DESC;
"""
GUEST = "invitado"
TYPING_SECONDS = 30  # lo que se sigue escribiendo en este tiempo cuenta como la misma búsqueda
TRACK_COLUMNS = {
    "title": str, "uploader": str, "seconds": (int, float), "thumbnail": str, "mode": str, "timestamp": (int, float),
}


def init(path: str, json_dir: str = ".") -> None:
    """Abre la base, crea las tablas que falten e importa los JSON antiguos una sola vez."""
    global _conn
    with _lock:
        if _conn:
            _conn.close()
        _conn = sqlite3.connect(path, timeout=10, check_same_thread=False, isolation_level=None)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode = WAL")
        _conn.execute("PRAGMA synchronous = NORMAL")  # con WAL no se corrompe ante un corte de luz
        _conn.execute("PRAGMA foreign_keys = ON")
        _conn.executescript(SCHEMA)
        have = {row["name"] for row in _conn.execute("PRAGMA table_info(tracks)")}
        for column, kind in (("requested_by", "TEXT"), ("requested_at", "REAL")):  # bases anteriores
            if column not in have:
                _conn.execute(f"ALTER TABLE tracks ADD COLUMN {column} {kind}")
        for name, load in (("db.json", _import_tracks), ("rooms.json", _import_rooms), ("sessions.json", _import_sessions)):
            _import_json(os.path.join(json_dir, name), name, load)


@contextmanager
def _transaction() -> Iterator[sqlite3.Connection]:
    """Todo o nada: si algo falla a mitad, no queda nada escrito."""
    with _lock:
        if _conn is None:
            raise RuntimeError("store.init() no se ha llamado")
        if _conn.in_transaction:  # dentro de otra: se confirma con ella
            yield _conn
            return
        _conn.execute("BEGIN IMMEDIATE")
        try:
            yield _conn
        except BaseException:
            _conn.execute("ROLLBACK")
            raise
        _conn.execute("COMMIT")


def _rows(sql: str, args: Iterable[Any] = ()) -> List[sqlite3.Row]:
    with _lock:
        if _conn is None:
            raise RuntimeError("store.init() no se ha llamado")
        return _conn.execute(sql, tuple(args)).fetchall()


# ---- Importación de los JSON ----
def _import_json(path: str, name: str, load: Any) -> None:
    if _rows("SELECT 1 FROM json_imports WHERE file = ?", (name,)) or not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("no es un objeto")
    except ValueError as e:
        # Sin marcarlo como importado: si se repara el archivo, se importa al reiniciar
        print(f"[STORE] {name} está dañado y no se importó ({e}). El archivo no se ha tocado")
        return
    with _transaction() as c:
        count = load(data)
        c.execute("INSERT INTO json_imports (file, imported_at) VALUES (?, ?)", (name, time.time()))
    print(f"[STORE] {name}: {count} de {len(data)} registros importados a SQLite")


def _import_tracks(data: Dict[str, Any]) -> int:
    valid = {key: rec for key, rec in data.items() if isinstance(rec, dict)}
    for key, rec in valid.items():
        if not get_track(key):  # no pisar algo más reciente
            _write_track(key, rec)
    return len(valid)


def _import_rooms(data: Dict[str, Any]) -> int:
    valid = {key: room for key, room in data.items() if isinstance(room, dict)}
    for key, room in valid.items():
        if not get_room(key):
            save_room({**room, "id": key})
    return len(valid)


def _import_sessions(data: Dict[str, Any]) -> int:
    count = 0
    for token, session in data.items():
        if isinstance(session, dict) and get_room(str(session.get("room_id"))):
            add_room_session(token, session["room_id"], float(session.get("created_at") or 0))
            count += 1
    return count


# ---- Canciones ----
def _track(row: sqlite3.Row) -> Dict[str, Any]:
    rec = {"id": row["id"], **{k: row[k] for k in TRACK_COLUMNS if row[k] is not None}}
    if isinstance(rec.get("seconds"), float) and rec["seconds"].is_integer():
        rec["seconds"] = int(rec["seconds"])
    if "seconds" in rec:
        rec["duration"] = rec["seconds"]
    rec.update(json.loads(row["extra"]))
    return rec


def _write_track(track_id: str, rec: Dict[str, Any]) -> None:
    columns = {k: rec[k] for k, kind in TRACK_COLUMNS.items() if isinstance(rec.get(k), kind) and not isinstance(rec[k], bool)}
    extra = {k: v for k, v in rec.items() if k not in columns}
    if extra.get("id") == track_id:
        del extra["id"]
    if "seconds" in columns and extra.get("duration") == columns["seconds"]:
        del extra["duration"]  # siempre van a la par
    with _transaction() as c:
        c.execute(
            "INSERT INTO tracks (id, title, uploader, seconds, thumbnail, mode, timestamp, extra) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
            "uploader = excluded.uploader, seconds = excluded.seconds, thumbnail = excluded.thumbnail, "
            "mode = excluded.mode, timestamp = excluded.timestamp, extra = excluded.extra",
            (track_id, *(columns.get(k) for k in TRACK_COLUMNS), json.dumps(extra, ensure_ascii=False)),
        )


def get_track(track_id: Optional[str]) -> Optional[Dict[str, Any]]:
    rows = _rows("SELECT * FROM tracks WHERE id = ?", (track_id,)) if track_id else []
    return _track(rows[0]) if rows else None


def get_tracks(ids: List[str]) -> List[Dict[str, Any]]:
    """Las que existan, en el mismo orden que `ids`."""
    found: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(ids), 500):  # SQLite limita los parámetros por consulta
        part = ids[i:i + 500]
        for row in _rows(f"SELECT * FROM tracks WHERE id IN ({','.join('?' * len(part))})", part):
            found[row["id"]] = _track(row)
    return [found[i] for i in ids if i in found]


def all_tracks() -> List[Dict[str, Any]]:
    return [_track(row) for row in _rows("SELECT * FROM tracks ORDER BY rowid")]


def track_counts() -> Dict[str, int]:
    row = _rows("SELECT COUNT(*) AS total, COALESCE(SUM(mode = 'unavailable'), 0) AS unavailable FROM tracks")[0]
    return {"total": row["total"], "unavailable": row["unavailable"]}


def save_track(rec: Dict[str, Any]) -> None:
    _write_track(rec["id"], rec)


def update_track(track_id: str, **changes: Any) -> Optional[Dict[str, Any]]:
    """Cambia solo esos campos; None si la canción no existe."""
    with _transaction():
        rec = get_track(track_id)
        if rec is None:
            return None
        rec.update(changes)
        _write_track(track_id, rec)
        return rec


def delete_tracks(ids: Iterable[str]) -> int:
    with _transaction() as c:
        return sum(c.execute("DELETE FROM tracks WHERE id = ?", (i,)).rowcount for i in ids)


def delete_unavailable_tracks() -> int:
    with _transaction() as c:
        return c.execute("DELETE FROM tracks WHERE mode = 'unavailable'").rowcount


# ---- Quién pidió o buscó qué ----
# No sale en get_track/all_tracks a propósito: esos datos llegan a cualquiera por la API.
def log_request(track_id: str, user: Optional[Dict[str, Any]], room_id: str) -> None:
    now, name = time.time(), user["username"] if user else GUEST
    with _transaction() as c:
        c.execute("UPDATE tracks SET requested_by = ?, requested_at = ? WHERE id = ?", (name, now, track_id))
        c.execute(
            "INSERT INTO track_requests (action, user_id, username, track_id, room_id, at) VALUES ('pidio', ?, ?, ?, ?, ?)",
            (user["id"] if user else None, name, track_id, room_id, now),
        )


def log_search(query: str, user: Optional[Dict[str, Any]]) -> None:
    """Se busca mientras se escribe: 'rox', 'roxet', 'roxette' queda como una sola búsqueda."""
    query, now = " ".join(query.split())[:120], time.time()
    if not user or len(query) < 2:
        return
    with _transaction() as c:
        last = c.execute(
            "SELECT id, query FROM track_requests WHERE user_id = ? AND action = 'busco' AND at > ? ORDER BY at DESC, id DESC LIMIT 1",
            (user["id"], now - TYPING_SECONDS),
        ).fetchone()
        if last and last["query"].casefold().startswith(query.casefold()):
            return  # repetida, o la está borrando
        if last and query.casefold().startswith(last["query"].casefold()):
            c.execute("UPDATE track_requests SET query = ?, at = ? WHERE id = ?", (query, now, last["id"]))
        else:
            c.execute(
                "INSERT INTO track_requests (action, user_id, username, query, at) VALUES ('busco', ?, ?, ?, ?)",
                (user["id"], user["username"], query, now),
            )


# ---- Letras ----
def get_lyrics(song_key: str) -> Optional[Dict[str, Any]]:
    rows = _rows("SELECT data, fetched_at FROM lyrics WHERE song_key = ?", (song_key,))
    if not rows:
        return None
    return {"versions": json.loads(zlib.decompress(rows[0]["data"])), "fetched_at": rows[0]["fetched_at"]}


def save_lyrics(song_key: str, versions: List[Dict[str, Any]]) -> None:
    data = zlib.compress(json.dumps(versions, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    with _transaction() as c:
        c.execute("INSERT OR REPLACE INTO lyrics (song_key, data, fetched_at) VALUES (?, ?, ?)", (song_key, data, time.time()))


# ---- Salas ----
def _room(row: sqlite3.Row, queue: List[str]) -> Dict[str, Any]:
    return {**dict(row), "is_public": bool(row["is_public"]), "queue": queue}


def get_room(room_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        rows = _rows("SELECT * FROM rooms WHERE id = ?", (room_id,))
        if not rows:
            return None
        queue = _rows("SELECT track_id FROM room_queue WHERE room_id = ? ORDER BY position", (room_id,))
    return _room(rows[0], [q["track_id"] for q in queue])


def list_rooms() -> List[Dict[str, Any]]:
    with _lock:
        rooms = _rows("SELECT * FROM rooms ORDER BY rowid")
        queues: Dict[str, List[str]] = {}
        for q in _rows("SELECT room_id, track_id FROM room_queue ORDER BY room_id, position"):
            queues.setdefault(q["room_id"], []).append(q["track_id"])
    return [_room(row, queues.get(row["id"], [])) for row in rooms]


def save_room(room: Dict[str, Any]) -> None:
    """Crea o actualiza la sala y su cola en una sola transacción."""
    with _transaction() as c:
        c.execute(
            "INSERT INTO rooms (id, name, created_by, is_public, password_hash, owner_token_hash) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET name = excluded.name, "
            "created_by = excluded.created_by, is_public = excluded.is_public, "
            "password_hash = excluded.password_hash, owner_token_hash = excluded.owner_token_hash",
            (room["id"], room.get("name") or "", room.get("created_by"), int(room.get("is_public", True)),
             room.get("password_hash"), room.get("owner_token_hash")),
        )
        c.execute("DELETE FROM room_queue WHERE room_id = ?", (room["id"],))
        c.executemany(
            "INSERT INTO room_queue (room_id, position, track_id) VALUES (?, ?, ?)",
            [(room["id"], i, track_id) for i, track_id in enumerate(room.get("queue") or [])],
        )


def delete_room(room_id: str) -> bool:
    with _transaction() as c:  # la cola y las sesiones se van con ella (ON DELETE CASCADE)
        return c.execute("DELETE FROM rooms WHERE id = ?", (room_id,)).rowcount > 0


# ---- Sesiones de sala ----
def add_room_session(token: str, room_id: str, created_at: Optional[float] = None) -> None:
    with _transaction() as c:
        c.execute(
            "INSERT OR REPLACE INTO room_sessions (token, room_id, created_at) VALUES (?, ?, ?)",
            (token, room_id, time.time() if created_at is None else created_at),
        )


def get_room_session(token: str) -> Optional[Dict[str, Any]]:
    rows = _rows("SELECT * FROM room_sessions WHERE token = ?", (token,))
    return dict(rows[0]) if rows else None


def purge_room_sessions(max_age: float) -> int:
    with _transaction() as c:
        return c.execute("DELETE FROM room_sessions WHERE created_at < ?", (time.time() - max_age,)).rowcount
