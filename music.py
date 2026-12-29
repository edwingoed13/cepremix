"""Búsqueda estilo Spotify con datos de YouTube Music (ytmusicapi, sin API key).

GET /api/music/search?q=...   -> {source, top, songs, albums, artists, videos, mixes}
GET /api/music/album/{id}     -> {id, title, artist, year, type, cover, tracks, related}

Las canciones devuelven la misma forma que `Track` del front
({id, title, artist, album, durationSec, thumbnail}), así que se reproducen igual
que cualquier resultado de /api/search. Los videos largos (mixes, discos
completos) van aparte en `mixes`: no se mezclan con las canciones y el front los
puede tratar distinto (por ejemplo, no guardarlos en la caché de audio).
"""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

import accounts
import store

router = APIRouter(prefix="/api/music", tags=["music"])

# A partir de esta duración un "video" se considera mix/compilado.
MIX_MIN_SEC = 15 * 60
_CACHE_TTL = 15 * 60
_CACHE_MAX = 200
_ALBUM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")

_yt = None
_yt_lock = threading.Lock()
_cache: Dict[str, tuple] = {}
_logger = logging.getLogger(__name__)


def _client():
    """YTMusic se crea una sola vez (la primera petición tarda un poco más)."""
    global _yt
    with _yt_lock:
        if _yt is None:
            from ytmusicapi import YTMusic

            # language="es" rompe el filtro de canciones de ytmusicapi (devuelve 0):
            # se pide en inglés y el front traduce los tipos (Album -> Álbum, Single -> Sencillo).
            _yt = YTMusic(language="en", location="PE")
        return _yt


def _cache_get(key: str) -> Optional[Any]:
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < _CACHE_TTL:
        return hit[1]
    return None


def _cache_put(key: str, value: Any) -> None:
    if len(_cache) >= _CACHE_MAX:
        for k, _ in sorted(_cache.items(), key=lambda kv: kv[1][0])[: _CACHE_MAX // 4]:
            _cache.pop(k, None)
    _cache[key] = (time.time(), value)


# ---------------------------------------------------------------- normalización
def _thumb(thumbs: Any, size: int = 544) -> Optional[str]:
    """Mejor miniatura; las de googleusercontent se piden al tamaño que haga falta."""
    if not thumbs:
        return None
    url = max(thumbs, key=lambda t: t.get("width") or 0).get("url")
    if url and "googleusercontent.com" in url:
        url = re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", url)
    return url


def _artists(item: Dict[str, Any]) -> str:
    names = [a.get("name") for a in (item.get("artists") or []) if a.get("name")]
    # En videos, el último "artista" suele ser el conteo de vistas: fuera.
    names = [n for n in names if not re.search(r"\d\s*(?:k|m|mil|mill)?\s*(?:vistas|views|reproducciones)", n, re.I)]
    return ", ".join(names) or item.get("artist") or "Desconocido"


def _track(item: Dict[str, Any], album: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    vid = item.get("videoId")
    if not vid or item.get("isAvailable") is False:
        return None
    alb = item.get("album")
    return {
        "id": vid,
        "title": item.get("title") or "Sin título",
        "artist": _artists(item) if item.get("artists") else (album or {}).get("artist", "Desconocido"),
        "album": (alb.get("name") if isinstance(alb, dict) else alb) or (album or {}).get("title"),
        "durationSec": int(item.get("duration_seconds") or 0),
        "thumbnail": _thumb(item.get("thumbnails"), 226)
        or (album or {}).get("cover")
        or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    }


def _album(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    bid = item.get("browseId")
    if not bid:
        return None
    return {
        "id": bid,
        "title": item.get("title") or "Sin título",
        "artist": _artists(item),
        "year": item.get("year"),
        "type": item.get("type") or "Album",
        "cover": _thumb(item.get("thumbnails"), 544),
    }


def _artist(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    aid = item.get("browseId") or next((a.get("id") for a in item.get("artists") or [] if a.get("id")), None)
    name = item.get("artist") or item.get("title") or next(
        (a.get("name") for a in item.get("artists") or [] if a.get("name")), None
    )
    if not aid or not name:
        return None
    return {"id": aid, "name": name, "thumbnail": _thumb(item.get("thumbnails"), 226)}


def _dedupe(items: List[Optional[Dict[str, Any]]], key: str = "id") -> List[Dict[str, Any]]:
    seen, out = set(), []
    for it in items:
        if it and it[key] not in seen:
            seen.add(it[key])
            out.append(it)
    return out


# ---------------------------------------------------------------------- lógica
def _search_sync(q: str, tracks_only: bool = False) -> Dict[str, Any]:
    yt = _client()
    # La sala solo necesita canciones y videos: evitar tres consultas que no muestra.
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(yt.search, q, filter="songs", limit=20),
                pool.submit(yt.search, q, filter="videos", limit=20)] if tracks_only else [
                    pool.submit(yt.search, q, limit=10),
                    pool.submit(yt.search, q, filter="songs", limit=20),
                    pool.submit(yt.search, q, filter="videos", limit=20),
                    pool.submit(yt.search, q, filter="albums", limit=10),
                    pool.submit(yt.search, q, filter="artists", limit=6),
                ]
        results = []
        failures = []
        for job in jobs:
            try:
                results.append(job.result())
            except Exception as exc:
                failures.append(exc)
                results.append([])
        if len(failures) == len(jobs):
            raise failures[0]
        if failures:
            _logger.warning("YouTube Music: %d de %d consultas fallaron", len(failures), len(jobs))
        if tracks_only:
            general, albums_raw, artists_raw = [], [], []
            songs_raw, videos_raw = results
        else:
            general, songs_raw, videos_raw, albums_raw, artists_raw = results

    songs = _dedupe([_track(s) for s in songs_raw])[:20]
    all_videos = _dedupe([_track(v) for v in videos_raw])
    videos = [v for v in all_videos if v["durationSec"] < MIX_MIN_SEC][:12]
    mixes = [v for v in all_videos if v["durationSec"] >= MIX_MIN_SEC][:6]
    albums = _dedupe([_album(a) for a in albums_raw])[:10]
    artists = _dedupe([_artist(a) for a in artists_raw])[:6]

    top: Optional[Dict[str, Any]] = None
    first = next((g for g in general if g.get("category") in ("Top result", "Mejor resultado")), None)
    if first:
        kind = first.get("resultType")
        if kind == "artist" and (a := _artist(first)):
            top = {"type": "artist", "artist": a}
        elif kind == "album" and (al := _album(first)):
            top = {"type": "album", "album": al}
        elif kind in ("song", "video") and (t := _track(first)) and t["durationSec"] < MIX_MIN_SEC:
            top = {"type": "song", "track": t}
    if top is None and artists:
        top = {"type": "artist", "artist": artists[0]}
    elif top is None and songs:
        top = {"type": "song", "track": songs[0]}

    return {
        "source": "ytmusic",
        "top": top,
        "songs": songs,
        "albums": albums,
        "artists": artists,
        "videos": videos,
        "mixes": mixes,
    }


def _album_sync(album_id: str) -> Dict[str, Any]:
    raw = _client().get_album(album_id)
    head = {
        "id": album_id,
        "title": raw.get("title") or "Album",
        "artist": _artists(raw),
        "year": raw.get("year"),
        "type": raw.get("type") or "Album",
        "cover": _thumb(raw.get("thumbnails"), 544),
    }
    tracks = _dedupe([_track(t, head) for t in raw.get("tracks") or []])
    related = _dedupe(
        [_album(a) for a in (raw.get("related_recommendations") or []) + (raw.get("other_versions") or [])]
    )
    return {**head, "tracks": tracks, "related": [r for r in related if r["id"] != album_id][:10]}


# ---------------------------------------------------------------------- rutas
@router.get("/search")
async def music_search(request: Request, q: str = "", scope: str = "all"):
    term = q.strip()[:120]
    store.log_search(term, accounts.current_user(request))
    if not term:
        return {"source": "ytmusic", "top": None, "songs": [], "albums": [], "artists": [], "videos": [], "mixes": []}
    tracks_only = scope == "tracks"
    key = ("t:" if tracks_only else "s:") + term.lower()
    if (hit := _cache_get(key)) is not None:
        return hit
    try:
        data = await asyncio.to_thread(_search_sync, term, tracks_only)
    except Exception as e:  # YouTube Music cambió o no responde: el front usa /api/search
        raise HTTPException(status_code=502, detail=f"YouTube Music no respondió: {type(e).__name__}")
    _cache_put(key, data)
    return data


@router.get("/album/{album_id}")
async def music_album(album_id: str):
    if not _ALBUM_ID_RE.match(album_id):
        raise HTTPException(status_code=400, detail="id de álbum inválido")
    key = "a:" + album_id
    if (hit := _cache_get(key)) is not None:
        return hit
    try:
        data = await asyncio.to_thread(_album_sync, album_id)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"No se pudo cargar el álbum: {type(e).__name__}")
    _cache_put(key, data)
    return data
