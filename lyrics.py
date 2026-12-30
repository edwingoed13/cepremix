"""Letras de canciones, sincronizadas cuando existen (fuente: LRCLIB, base abierta sin API key).

GET /api/lyrics?title=&artist=&duration=&video=
    ->  {kind: synced|plain|none, lines: [{t, text, words?}], aligning?: true}

Cada canción se busca fuera una sola vez y se guarda comprimida en SQLite (tabla `lyrics`). La
clave es artista + título, no el id del video: distintos videos de la misma canción comparten
letra, y nadie puede colgarle a un video la letra de otra. Se guardan varias versiones (disco,
en vivo...) y se entrega la que dura lo mismo que lo que suena, para que no vaya descuadrada.

Si ninguna trae tiempos fiables para ese video, se sacan una vez escuchando el audio (align.py) y
se guardan con la clave "video@artista|título". Mientras tanto se responde `aligning`.
"""
import asyncio
import json
import re
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import httpx
from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

import accounts
import align
import store
from turns import Turns

router = APIRouter(prefix="/api", tags=["lyrics"])

SEARCH_URL = "https://lrclib.net/api/search"
HEADERS = {"User-Agent": "music-player/1.0"}
SYNC_TOLERANCE = 3  # segundos de diferencia en la duración para fiarse de los tiempos
NEAR_TOLERANCE = 15  # otra edición del mismo tema: suele ir a menos de 2 s; sirve mientras no haya algo mejor
MAX_VERSIONS = 6
MAX_ALIGN_SECONDS = 720
MAX_ALIGN_QUEUE = 12
RETRY_ALIGN = 90 * 86400
RETRY_NONE = 14 * 86400   # volver a mirar si ya hay letra
RETRY_PLAIN = 30 * 86400  # ...o si ya está sincronizada

_NOISE = r"official|oficial|video|audio|lyrics?|letra|visualizer|hd|hq|4k|remaster\w*|remasteri\w*|karaoke|explicit|prod\b|feat\.?|ft\.?|con letra"
_UNKNOWN = {"", "unknown", "youtube", "desconocido", "various artists"}
_running: Dict[str, "asyncio.Task[Dict[str, Any]]"] = {}
_slots = asyncio.Semaphore(4)
_turns = Turns()  # escuchar ocupa la CPU: de una en una, primero la que suena
_aligning: Dict[str, "asyncio.Task[None]"] = {}
_align_paused_until = 0.0
PAUSE = 600  # tras un fallo del servidor (sin memoria, sin modelo...)
# main.py la cambia por la búsqueda en su caché de audio
audio_file: Callable[[str], Optional[str]] = lambda video: None


# ---- Título y artista ----
def _tokens(text: str) -> List[str]:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(ch for ch in plain if not unicodedata.combining(ch)))


def clean(title: str, artist: str) -> Tuple[str, str]:
    """'Coldplay - Yellow (Official Video)', 'ColdplayVEVO' -> ('Yellow', 'Coldplay')"""
    artist = re.sub(r"\s*-\s*Topic$|VEVO$|\s+(oficial|official)$", "", artist.strip(), flags=re.I)
    title = re.sub(rf"\s*[(\[][^)\]]*\b(?:{_NOISE})[^)\]]*[)\]]", "", title, flags=re.I)
    title = re.sub(r"\s+(?:ft|feat)\.?\s.*$", "", title, flags=re.I)
    title = re.sub(r"\s*\|.*$", "", title).strip()
    left, dash, right = title.partition(" - ")
    if dash and right.strip():
        known = set(_tokens(artist))
        if known & set(_tokens(right)) and not known & set(_tokens(left)):
            title = left  # "Yellow - Coldplay"
        else:
            if not known & set(_tokens(left)):  # subido por un canal cualquiera
                artist = left
            title = right
    artist = re.split(r"\s*(?:,|&| x | y su | feat\.? | ft\.? )\s*", artist, flags=re.I)[0]
    return title.strip(), "" if artist.casefold() in _UNKNOWN else artist.strip()


def _alike(a: Set[str], b: Set[str]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= 0.6


def matches(row: Dict[str, Any], title: str, artist: str) -> bool:
    if not _alike(set(_tokens(title)), set(_tokens(clean(row.get("trackName") or "", row.get("artistName") or "")[0]))):
        return False
    ours, theirs = set(_tokens(artist)), set(_tokens(row.get("artistName") or ""))
    return bool(ours) and len(ours & theirs) / len(ours) >= 0.6


# ---- Formatos ----
def parse_lrc(text: str) -> List[Dict[str, Any]]:
    lines = []
    for raw in text.splitlines():
        tags = re.match(r"((?:\[\d+:\d+(?:[.:]\d+)?\]\s*)+)(.*)", raw.strip())
        if not tags:
            continue
        words = re.sub(r"<\d+:\d+(?:\.\d+)?>", "", tags[2]).strip()
        for minutes, seconds in re.findall(r"\[(\d+):(\d+(?:[.:]\d+)?)\]", tags[1]):
            lines.append({"t": round(int(minutes) * 60 + float(seconds.replace(":", ".")), 2), "text": words})
    return sorted(lines, key=lambda line: line["t"])


def _scalar(value: str) -> str:
    if value.startswith("'") and value.endswith("'") and len(value) > 1:
        return value[1:-1].replace("''", "'")
    if value.startswith('"'):
        return json.loads(value)
    if value[:1] in ("|", ">", "&", "*", "!"):
        raise ValueError("escalar YAML no previsto")
    return value


def parse_words(text: str) -> List[Dict[str, Any]]:
    """Tiempos por palabra del `lyricsfile` de LRCLIB (YAML de forma fija; ante lo raro, ValueError)."""
    lines: List[Dict[str, Any]] = []
    inside = False
    for raw in text.splitlines():
        if not inside:
            inside = raw == "lines:"
            continue
        if re.match(r"[a-z_]+:", raw):
            break
        found = re.fullmatch(r"(  )?- text: ?(.*)", raw)
        if found:
            item = {"text": _scalar(found[2]), "ms": None}
            if found[1]:
                lines[-1]["words"].append(item)
            else:
                lines.append({**item, "words": []})
            continue
        found = re.fullmatch(r"  (  )?(start_ms|end_ms|words):(?: (\d+))?", raw)
        if not found or not lines:
            raise ValueError("línea no prevista")
        if found[2] == "start_ms":
            (lines[-1]["words"][-1] if found[1] else lines[-1])["ms"] = int(found[3])
    out = []
    for line in lines:
        item = {"t": round(line["ms"] / 1000, 2), "text": line["text"].strip()}
        if line["words"]:
            item["words"] = [[round(w["ms"] / 1000, 2), w["text"]] for w in line["words"]]
        out.append(item)
    return out


def _version(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lo que se guarda de un resultado de LRCLIB."""
    version: Dict[str, Any] = {"duration": float(row.get("duration") or 0)}
    if row.get("syncedLyrics"):
        lines: List[Dict[str, Any]] = []
        if row.get("hasWordSync") and row.get("lyricsfile"):
            try:
                lines = parse_words(row["lyricsfile"])
                version["words"] = True
            except (ValueError, TypeError, KeyError, IndexError):
                lines, _ = [], version.pop("words", None)
        version["synced"] = lines or parse_lrc(row["syncedLyrics"])
    if not version.get("synced"):
        if not row.get("plainLyrics"):
            return None
        version["plain"] = row["plainLyrics"].strip()
    return version


def pick_versions(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Una por duración, prefiriendo las que traen tiempos (mejor aún, por palabra)."""
    best: Dict[int, Dict[str, Any]] = {}
    versions = [v for v in map(_version, rows) if v]
    versions.sort(key=lambda v: (not v.get("words"), "synced" not in v))  # estable: respeta la relevancia
    for version in versions:
        best.setdefault(round(version["duration"]), version)
    return list(best.values())[:MAX_VERSIONS]


def choose(versions: List[Dict[str, Any]], duration: float, tolerance: float = SYNC_TOLERANCE) -> Dict[str, Any]:
    near = [v for v in versions if "synced" in v and duration > 0 and abs(v["duration"] - duration) <= tolerance]
    if near:
        return {"kind": "synced", "lines": min(near, key=lambda v: abs(v["duration"] - duration))["synced"]}
    for version in versions:  # otra versión: la letra vale, los tiempos no
        texts = version["plain"].splitlines() if "plain" in version else [line["text"] for line in version["synced"]]
        return {"kind": "plain", "lines": [{"text": text.strip()} for text in texts]}
    return {"kind": "none", "lines": []}


# ---- Búsqueda ----
async def _search(params: Dict[str, str]) -> List[Dict[str, Any]]:
    async with _slots, httpx.AsyncClient(timeout=20, headers=HEADERS) as client:
        response = await client.get(SEARCH_URL, params=params)
        response.raise_for_status()
        rows = response.json()
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


async def _download(key: str, title: str, artist: str) -> Dict[str, Any]:
    short = re.sub(r"\s*[(\[].*$", "", title).strip()
    versions: List[Dict[str, Any]] = []
    for params in ({"track_name": title, "artist_name": artist}, {"q": f"{short or title} {artist}"}):
        rows = await _search(params)
        versions = pick_versions([r for r in rows if matches(r, title, artist) or matches(r, short, artist)])
        if versions:
            break
    store.save_lyrics(key, versions)
    return {"versions": versions, "fetched_at": time.time()}


def _fresh(saved: Dict[str, Any]) -> bool:
    versions = saved["versions"]
    if any("synced" in v for v in versions):
        return True
    return time.time() - saved["fetched_at"] < (RETRY_PLAIN if versions else RETRY_NONE)


# ---- Tiempos escuchando el audio ----
async def _align(key: str, path: str, lines: List[Dict[str, Any]], duration: float) -> None:
    global _align_paused_until
    await _turns.wait(key)
    try:
        if time.time() < _align_paused_until:
            return
        try:
            times = await asyncio.to_thread(align.run, path, [line["text"] for line in lines])
        except Exception as e:  # sin modelo, sin memoria... no es culpa de la canción: no se guarda
            _align_paused_until = time.time() + PAUSE
            print(f"[LETRAS] No se pudo escuchar el audio, se reintentará en 10 min: {e}")
            return
        synced = [{"t": t, "text": line["text"]} for t, line in zip(times, lines)] if times else []
        store.save_lyrics(key, [{"duration": duration, "synced": synced}] if synced else [])
    finally:
        _turns.done(key)


def listening() -> bool:
    return _turns.busy()


def _listen(video: str, key: str, result: Dict[str, Any], duration: float, soon: bool = False) -> Dict[str, Any]:
    """Mejora `result` con los tiempos de este video, o los pone en marcha si aún no existen."""
    if not re.fullmatch(r"[\w-]{11}", video) or not 0 < duration <= MAX_ALIGN_SECONDS:
        return result
    key = f"{video}@{key}"
    saved = store.get_lyrics(key)
    if saved and saved["versions"]:
        return {"kind": "synced", "lines": saved["versions"][0]["synced"]}
    if saved and time.time() - saved["fetched_at"] < RETRY_ALIGN:
        return result  # ya se intentó y no se entendía bastante
    if not align.available() or time.time() < _align_paused_until:
        return result
    path = audio_file(video)  # si aún se está descargando, se empezará en la siguiente consulta
    lines = [line for line in result["lines"] if line["text"]]
    if path and lines and key not in _aligning and len(_aligning) < MAX_ALIGN_QUEUE:
        task = _aligning[key] = asyncio.create_task(_align(key, path, lines, duration))
        task.add_done_callback(lambda _t: _aligning.pop(key, None))
    if key in _aligning:
        _turns.ask(key, now=not soon)
    return {**result, "aligning": True}


async def find(title: str, artist: str, duration: float, video: str = "", soon: bool = False) -> Dict[str, Any]:
    title, artist = clean(title, artist)
    if not title or not artist:
        return choose([], 0)
    key = f"{' '.join(_tokens(artist))}|{' '.join(_tokens(title))}"
    saved = store.get_lyrics(key)
    if not saved or not _fresh(saved):
        # Si toda una sala pide la misma a la vez, se busca una sola vez
        task = _running.get(key)
        if not task:
            task = _running[key] = asyncio.create_task(_download(key, title, artist))
            task.add_done_callback(lambda _t: _running.pop(key, None))
        try:
            saved = await asyncio.shield(task)
        except (httpx.HTTPError, ValueError):
            if not saved:
                raise
    result = choose(saved["versions"], duration)
    if result["kind"] != "plain":
        return result
    return _listen(video, key, choose(saved["versions"], duration, NEAR_TOLERANCE), duration, soon)


@router.get("/lyrics")
async def get_lyrics(
    request: Request,
    title: str = Query(..., min_length=1, max_length=200),
    artist: str = Query("", max_length=200),
    duration: float = Query(0, ge=0, le=86400),
    video: str = Query("", max_length=20),
    soon: bool = False,  # es para la canción siguiente: sin prisa
):
    if not accounts.current_user(request):
        return JSONResponse({"error": "Inicia sesión para continuar"}, status_code=401)
    try:
        return await find(title, artist, duration, video, soon)
    except (httpx.HTTPError, ValueError) as e:
        print(f"[LETRAS] No se pudo buscar: {type(e).__name__}")
        return JSONResponse({"error": "No se pudo buscar la letra"}, status_code=503)
