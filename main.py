import os, re, json, asyncio, time, math, random, tempfile, hashlib, hmac, secrets
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Body
from fastapi.responses import StreamingResponse, HTMLResponse, JSONResponse, FileResponse, RedirectResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from collections import defaultdict
from contextlib import asynccontextmanager
# Implementación liviana sin descargas - solo gestión de colas
from youtube_search import YoutubeSearch
import bcrypt
import accounts  # cuentas de usuario + biblioteca por usuario (SQLite)
import store  # canciones, salas y sesiones de sala (misma base SQLite)

# Importaciones de pytubefix (comentadas temporalmente hasta instalar)
try:
    from pytubefix import YouTube, Search
    from pytubefix.exceptions import VideoUnavailable, PytubeFixError
    PYTUBEFIX_AVAILABLE = True
except ImportError:
    PYTUBEFIX_AVAILABLE = False
    print("[WARNING] pytubefix no está instalado. Funciones de pytubefix deshabilitadas.")

# Modo de streaming: "direct" (desde YouTube) o "download" (descargar MP3)
STREAMING_MODE = os.getenv("STREAMING_MODE", "direct")
# Clave de YouTube Data API v3 — OBLIGATORIO configurarla como variable de entorno.
# Nunca debe estar hardcodeada (la clave anterior quedó expuesta en git y debe rotarse).
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")
# Orígenes permitidos para CORS: "*" (cualquiera) o lista separada por comas.
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*")

def _media_dir() -> str:
    """En Docker la base está en una carpeta que sobrevive a las actualizaciones: ahí van también la
    música, los videos y el modelo de voz, para no volver a bajarlos con cada versión nueva."""
    data = os.path.dirname(os.getenv("CEPREMIX_DB", ""))
    kept = any(os.path.ismount(p) for p in ("media", os.path.join("media", "audio")))  # ya tiene su volumen
    return os.getenv("MEDIA_DIR") or (os.path.join(data, "media") if data and not kept else "media")

MEDIA_DIR = _media_dir()
os.environ.setdefault("LYRICS_MODEL_DIR", os.path.abspath(os.path.join(MEDIA_DIR, "models")))  # la lee align.py
DIST_DIR = "frontend/dist"  # build del front nuevo (Vue); si no existe, se sirve el monolito index.html
ROOM_SESSION_TTL = 24 * 3600
ROOM_WS_SEND_TIMEOUT = 3

os.makedirs(MEDIA_DIR, exist_ok=True)

def mmss(sec: float) -> str:
    s = max(0, int(sec))
    return f"{s//60}:{s%60:02d}"

# ---- Rate Limiting para yt-dlp ----
# Según docs: ~300 videos/hora para guest sessions (~1000 requests/hora)
_ytdlp_request_times = []  # Lista de timestamps de requests
_ytdlp_lock = asyncio.Lock()
YTDLP_MAX_REQUESTS_PER_HOUR = 250  # Margen de seguridad: 250 en lugar de 300
YTDLP_MIN_INTERVAL = 5  # Mínimo 5 segundos entre requests

# ---- Anti-bot helpers ----
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0",
]

last_request_time = 0
bot_detection_count = 0
last_bot_detection = 0

def get_random_user_agent():
    return random.choice(USER_AGENTS)

def is_bot_detection_active():
    """Verifica si estamos en un período de enfriamiento por detección de bot"""
    global bot_detection_count, last_bot_detection
    current_time = time.time()

    # Si hemos tenido muchas detecciones recientes, pausar
    if bot_detection_count >= 3 and current_time - last_bot_detection < 3600:  # 1 hora
        return True

    # Reset counter después de 2 horas sin detecciones
    if current_time - last_bot_detection > 7200:  # 2 horas
        bot_detection_count = 0

    return False

def report_bot_detection():
    """Reporta una detección de bot y actualiza contadores"""
    global bot_detection_count, last_bot_detection
    bot_detection_count += 1
    last_bot_detection = time.time()
    print(f"[BOT-DETECTION] Conteo: {bot_detection_count}, pausando solicitudes...")

async def adaptive_delay():
    """Implementa un delay adaptativo entre solicitudes"""
    global last_request_time

    # Verificar si estamos en período de enfriamiento
    if is_bot_detection_active():
        print("[BOT-DETECTION] En período de enfriamiento, rechazando solicitud")
        raise Exception("Servicio temporalmente no disponible debido a limitaciones de YouTube")

    current_time = time.time()
    time_since_last = current_time - last_request_time

    # Delay más largo si hemos tenido detecciones recientes
    base_delay = 5 if bot_detection_count > 0 else 2
    min_delay = random.uniform(base_delay, base_delay + 3)

    if time_since_last < min_delay:
        delay = min_delay - time_since_last
        print(f"[DELAY] Esperando {delay:.2f}s antes de la siguiente solicitud")
        await asyncio.sleep(delay)

    last_request_time = time.time()

# ---- Búsqueda en YouTube ----
def _search_youtube_with_library(query: str, max_results: int = 20) -> List[Dict[str, Any]]:
    """Buscar videos en YouTube usando youtube-search-python"""
    try:
        print(f"[YOUTUBE-SEARCH] Buscando: {query} (max: {max_results})")

        # Usar youtube-search
        search = YoutubeSearch(query, max_results=max_results)
        results = search.to_dict()

        formatted_results = []
        for video in results:
            video_id = video.get('id', '')
            title = video.get('title', f"YouTube Video {video_id}")
            channel = video.get('channel', 'Unknown')
            duration = video.get('duration', '0:00')
            thumbnail_url = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

            # Use thumbnail from API if available
            thumbnails = video.get('thumbnails', [])
            if thumbnails and len(thumbnails) > 0:
                thumbnail_url = thumbnails[0]

            formatted_results.append({
                'id': {
                    'kind': 'youtube#video',
                    'videoId': video_id
                },
                'snippet': {
                    'title': title,
                    'description': video.get('long_desc', ''),
                    'thumbnails': {
                        'default': {
                            'url': thumbnail_url
                        },
                        'medium': {
                            'url': thumbnail_url
                        }
                    },
                    'channelTitle': channel,
                },
                'duration': duration,
                'url': f"https://www.youtube.com/watch?v={video_id}"
            })

        print(f"[YOUTUBE-SEARCH] Encontrados {len(formatted_results)} resultados para '{query}'")
        return formatted_results

    except Exception as e:
        print(f"[YOUTUBE-SEARCH] Error buscando en YouTube: {e}")
        return []

async def search_youtube_async(query: str, max_results: int = 20) -> List[Dict[str, Any]]:
    """Ejecuta búsqueda en hilo para no bloquear el loop"""
    return await asyncio.to_thread(_search_youtube_with_library, query, max_results)

def _search_youtube_pytubefix(query: str, max_results: int = 20) -> List[Dict[str, Any]]:
    """Buscar videos en YouTube usando pytubefix con PO Tokens (reemplazo de yt-dlp)"""
    if not PYTUBEFIX_AVAILABLE:
        print("[PYTUBEFIX] No disponible, usando fallback")
        return []

    try:
        print(f"[PYTUBEFIX] Buscando con cliente WEB: {query} (max: {max_results})")
        # Usar cliente WEB para evitar bot detection (requiere nodejs en producción)
        s = Search(query, client='WEB')
        print("[PYTUBEFIX] Usando cliente WEB con PO Token automático")

        formatted_results = []
        count = 0

        for video in s.videos:
            if count >= max_results:
                break

            try:
                # Obtener duración (puede requerir acceso adicional al video)
                duration = 0
                try:
                    duration = video.length or 0
                except:
                    duration = 0

                formatted_results.append({
                    'id': {
                        'kind': 'youtube#video',
                        'videoId': video.video_id
                    },
                    'snippet': {
                        'title': video.title,
                        'description': '',  # pytubefix no proporciona descripción en búsqueda
                        'thumbnails': {
                            'default': {
                                'url': f"https://i.ytimg.com/vi/{video.video_id}/hqdefault.jpg"
                            }
                        },
                        'channelTitle': video.author or 'Unknown',
                    },
                    'duration': duration,
                    'url': video.watch_url
                })
                count += 1
            except Exception as e:
                print(f"[PYTUBEFIX] Error procesando video {video.video_id}: {e}")
                continue

        print(f"[PYTUBEFIX] Encontrados {len(formatted_results)} resultados para '{query}'")
        return formatted_results

    except Exception as e:
        print(f"[PYTUBEFIX] Error buscando en YouTube: {e}")
        return []

async def search_youtube_pytubefix_async(query: str, max_results: int = 20) -> List[Dict[str, Any]]:
    """Ejecuta búsqueda pytubefix en hilo para no bloquear el loop"""
    return await asyncio.to_thread(_search_youtube_pytubefix, query, max_results)

# ---- Streaming Directo / Descarga con yt-dlp ----
def _get_yt_stream_info_pytubefix(url_or_id: str) -> Dict[str, Any]:
    """Extrae metadata + URL de streaming usando pytubefix (reemplazo de yt-dlp)"""
    if not PYTUBEFIX_AVAILABLE:
        raise Exception("pytubefix no está disponible")

    # Si ya existe, verificar si podemos usarlo
    cached = store.get_track(url_or_id)
    if cached:
        timestamp = cached.get("timestamp", 0)
        mode = cached.get("mode", "pytubefix")

        # Para tracks no disponibles, mantener el cache por 2 horas antes de reintentar
        if mode == "unavailable":
            if time.time() - timestamp < 7200:  # 2 horas
                return cached
            else:
                print(f"[CACHE] Reintentando track previamente no disponible: {url_or_id}")

        # Para tracks exitosos, URLs expiran en ~6 horas, refrescamos a las 5h
        elif time.time() - timestamp < 18000:  # 5 horas = 18000 seg
            return cached

    # Construir URL completa si solo tenemos ID
    video_url = url_or_id
    if not url_or_id.startswith("http"):
        video_url = f"https://www.youtube.com/watch?v={url_or_id}"

    try:
        print(f"[PYTUBEFIX] Extrayendo información con cliente WEB para {url_or_id}")
        # Usar cliente WEB para evitar bot detection (requiere nodejs en producción)
        yt = YouTube(video_url, client='WEB')
        print("[PYTUBEFIX] Usando cliente WEB con PO Token automático")

        # Obtener metadata básica
        vid = yt.video_id
        title = yt.title
        duration = yt.length or 0

        # Obtener stream de audio de mejor calidad
        audio_stream = yt.streams.get_audio_only()
        if not audio_stream:
            # Fallback: intentar con cualquier stream de audio
            audio_stream = yt.streams.filter(only_audio=True).first()

        if not audio_stream:
            raise Exception("No se encontró stream de audio disponible")

        # Obtener URL del stream
        stream_url = audio_stream.url

        rec = {
            "id": vid,
            "title": title,
            "seconds": duration,
            "duration": duration,  # Sincronizar ambos campos
            "stream_url": stream_url,
            "timestamp": time.time(),
            "thumbnail": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "mode": "pytubefix"
        }

        # Guardar en DB
        store.save_track(rec)
        print(f"[PYTUBEFIX] Éxito extrayendo {title} ({duration}s)")
        return rec

    except VideoUnavailable as e:
        error_msg = f"Video no disponible: {e}"
        print(f"[PYTUBEFIX] {error_msg}")
    except PytubeFixError as e:
        error_msg = f"Error de PyTubeFix: {e}"
        print(f"[PYTUBEFIX] {error_msg}")
    except Exception as e:
        error_msg = f"Error inesperado: {e}"
        print(f"[PYTUBEFIX] {error_msg}")

    # Marcar como no disponible en la DB
    rec = {
        "id": url_or_id,
        "title": f"Video {url_or_id} (No disponible)",
        "seconds": 0,
        "duration": 0,  # Sincronizar ambos campos
        "timestamp": time.time(),
        "error": error_msg,
        "mode": "unavailable"
    }
    store.save_track(rec)
    raise Exception(error_msg)

async def ensure_track(url_or_id: str) -> Dict[str, Any]:
    """Crea track con metadata simplificado usando solo búsqueda de YouTube"""
    # Extraer video ID de URL si es necesario
    video_id = url_or_id
    if "youtube.com" in url_or_id or "youtu.be" in url_or_id:
        # Extraer ID de la URL
        if "v=" in url_or_id:
            video_id = url_or_id.split("v=")[1].split("&")[0]
        elif "youtu.be/" in url_or_id:
            video_id = url_or_id.split("youtu.be/")[1].split("?")[0]

    # Si ya existe en DB, retornar inmediatamente
    existing = store.get_track(video_id)
    if existing:
        return existing

    print(f"[HYBRID-TRACK] Creando track híbrido para {video_id}")

    # **NUEVA ESTRATEGIA**: Buscar metadata usando YouTube Search directamente
    try:
        # Buscar el video por ID
        search_results = await search_youtube_async(video_id, max_results=5)

        title = f"YouTube Video {video_id}"
        duration = 180  # Default fallback
        uploader = "Unknown"
        thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

        # Buscar el video específico en los resultados
        for result in search_results:
            if result.get('id', {}).get('videoId') == video_id:
                title = result.get('snippet', {}).get('title', title)
                uploader = result.get('snippet', {}).get('channelTitle', uploader)
                thumb_data = result.get('snippet', {}).get('thumbnails', {})
                if 'medium' in thumb_data:
                    thumbnail = thumb_data['medium'].get('url', thumbnail)
                break

        # Intentar obtener duración real usando YouTube Data API
        try:
            duration_data = await get_video_duration_api(video_id)
            if duration_data:
                duration = duration_data
                print(f"[HYBRID-TRACK] Found real duration: {duration}s")
        except Exception as e:
            print(f"[HYBRID-TRACK] Could not get duration, using fallback: {e}")

        # Crear registro híbrido
        record = {
            "id": video_id,
            "title": title,
            "seconds": duration,
            "duration": duration,
            "thumbnail": thumbnail,
            "uploader": uploader,
            "mode": "hybrid",  # Siempre usar modo híbrido
            "timestamp": time.time(),
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "source": "hybrid_search"
        }

        print(f"[HYBRID-TRACK] Track creado: {record['title']} ({record['seconds']}s)")

    except Exception as e:
        print(f"[HYBRID-TRACK] Error obteniendo metadata, usando placeholder: {e}")

        # Fallback básico si todo falla
        record = {
            "id": video_id,
            "title": f"YouTube Video {video_id}",
            "seconds": 180,
            "duration": 180,
            "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "mode": "hybrid",
            "timestamp": time.time(),
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "source": "hybrid_fallback"
        }

    # Guardar en DB
    store.save_track(record)

    return record

# ---- Streaming con Range ----
CHUNK = 1024 * 1024
def ranged_stream(file_path: str, start: int, end: int):
    with open(file_path, "rb") as f:
        f.seek(start)
        bytes_left = end - start + 1
        while bytes_left > 0:
            chunk = f.read(min(CHUNK, bytes_left))
            if not chunk: break
            bytes_left -= len(chunk)
            yield chunk

# ---- Estado del Player (servidor autoritativo) ----
class PlayerState:
    def __init__(self):
        self.current_id: Optional[str] = None
        self.duration: float = 0.0
        self.started_at: Optional[float] = None  # epoch seconds cuando comenzó
        self.paused: bool = False
        self.paused_at: float = 0.0

    def playing(self) -> bool:
        return self.current_id is not None and not self.paused

    def pos(self) -> float:
        if not self.current_id: return 0.0
        if self.paused: return self.paused_at
        if self.started_at is None: return 0.0
        return max(0.0, time.time() - self.started_at)

# ---- Room System ----
class Room:
    def __init__(self, room_id: str, name: str = "", created_by: Optional[str] = None,
                 is_public: bool = True, password_hash: Optional[str] = None,
                 owner_token_hash: Optional[str] = None):
        self.id = room_id
        self.name = name or f"Room {room_id}"
        self.created_by = created_by  # user_id del creador (público: solo sirve para mostrar el host)
        self.is_public = is_public  # True = pública, False = privada
        self.password_hash = password_hash  # Hash bcrypt de la contraseña (solo para privadas)
        # SHA-256 del token secreto que recibe solo el creador; es lo que autoriza a borrar la sala.
        self.owner_token_hash = owner_token_hash
        self.queue: List[str] = []
        self.player = PlayerState()
        self.connections: set[WebSocket] = set()
        self.send_locks: Dict[WebSocket, asyncio.Lock] = {}
        self.members: Dict[WebSocket, str] = {}  # ws -> user_id (presencia en la sala)
        self.names: Dict[str, str] = {}  # user_id -> nombre visible (solo usuarios con cuenta)
        self.state_lock = asyncio.Lock()
        self.queue_lock = asyncio.Lock()

    async def get_queue_detailed(self) -> List[Dict[str, Any]]:
        async with self.queue_lock:
            return store.get_tracks(self.queue)

    def public_state(self) -> Dict[str, Any]:
        cur = store.get_track(self.player.current_id)
        pos = self.player.pos()
        duration = self.player.duration if cur else 0
        return {
            "playing": self.player.playing(),
            "position": pos,
            "positionLabel": mmss(pos),
            "duration": duration,
            "durationLabel": mmss(duration),
            # artist/thumbnail: el que suena ya no está en la cola, así el cliente puede pintarlo bien
            "current": {
                "id": cur["id"],
                "title": cur["title"],
                "artist": cur.get("uploader"),
                "thumbnail": cur.get("thumbnail"),
                "seconds": duration,
            } if cur else None,
        }

    async def send_to(self, ws: WebSocket, payload: Dict[str, Any]):
        # Evitar escrituras simultáneas sobre el mismo socket y cortar clientes lentos.
        lock = self.send_locks.setdefault(ws, asyncio.Lock())
        async with lock:
            await asyncio.wait_for(ws.send_json(payload), timeout=ROOM_WS_SEND_TIMEOUT)

    async def broadcast(self, payload: Dict[str, Any]):
        listeners = list(self.connections)
        results = await asyncio.gather(
            *(self.send_to(ws, payload) for ws in listeners),
            return_exceptions=True,
        )
        async def drop(ws: WebSocket):
            self.remove_connection(ws)
            try:
                await asyncio.wait_for(ws.close(code=1011), timeout=1)
            except Exception:
                pass
        dead = [ws for ws, result in zip(listeners, results) if isinstance(result, BaseException)]
        if dead:
            await asyncio.gather(*(drop(ws) for ws in dead))

    def remove_connection(self, ws: WebSocket):
        self.connections.discard(ws)
        self.send_locks.pop(ws, None)
        member_id = self.members.pop(ws, None)
        if member_id and member_id not in self.members.values():
            self.names.pop(member_id, None)

# Rooms activas en memoria
rooms: Dict[str, Room] = {}
rooms_lock = asyncio.Lock()

async def get_or_create_room(room_id: str, user_id: Optional[str] = None,
                             is_public: bool = True, password_hash: Optional[str] = None,
                             must_exist: bool = False) -> Room:
    """Obtiene o crea una room"""
    # BLOQUEAR room problemática que causa conflictos con la cola
    if room_id == "Default Room":
        print(f"[BLOCKED] Redirecting blocked room '{room_id}' to 'default'")
        room_id = "default"

    async with rooms_lock:
        if room_id not in rooms:
            # Intentar cargar de disco
            room_data = store.get_room(room_id)
            if room_data:
                room = Room(
                    room_id,
                    room_data.get("name", ""),
                    room_data.get("created_by"),
                    room_data.get("is_public", True),
                    room_data.get("password_hash"),
                    room_data.get("owner_token_hash"),
                )
                room.queue = room_data.get("queue", [])
            else:
                if must_exist:
                    raise KeyError(room_id)
                # Crear nueva room
                room = Room(room_id, created_by=user_id, is_public=is_public, password_hash=password_hash)
                # Guardar en disco
                store.save_room({
                    "id": room_id,
                    "name": room.name,
                    "created_by": user_id,
                    "is_public": is_public,
                    "password_hash": password_hash,
                    "queue": []
                })
            rooms[room_id] = room
        return rooms[room_id]

async def save_room_state(room: Room):
    """Guarda el estado de una room a disco"""
    # Compartir el lock con create/delete evita recrear una sala cuando un
    # comando WebSocket termina de guardarse después de su eliminación.
    async with rooms_lock:
        if rooms.get(room.id) is not room:
            return
        if not store.get_room(room.id):
            return
        store.save_room({
            "id": room.id,
            "name": room.name,
            "created_by": room.created_by,
            "is_public": room.is_public,
            "password_hash": room.password_hash,
            "owner_token_hash": room.owner_token_hash,
            "queue": room.queue
        })

def _hash_owner_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def _room_live_info(room_id: str, is_public: bool) -> Dict[str, Any]:
    """Datos 'en vivo' para las tarjetas de sala: oyentes conectados y qué suena.
    En salas privadas no se expone qué suena."""
    live = rooms.get(room_id)
    if not live:
        return {"listeners": 0, "now_playing": None}
    now_playing = None
    if is_public and live.player.current_id:
        cur = store.get_track(live.player.current_id)
        if cur:
            now_playing = {
                "id": cur["id"],
                "title": cur.get("title"),
                "artist": cur.get("uploader"),
                "thumbnail": cur.get("thumbnail") or f"https://i.ytimg.com/vi/{cur['id']}/hqdefault.jpg",
            }
    return {"listeners": len(live.connections), "now_playing": now_playing}

# ---- Helpers de cola / reproducción por Room ----
async def room_enqueue_track(room: Room, track_id: str):
    async with room.queue_lock:
        # Evitar duplicados en la cola
        if track_id not in room.queue:
            room.queue.append(track_id)
    await save_room_state(room)
    await room_broadcast_queue(room)
    await room_maybe_autostart(room)

async def room_shift_queue(room: Room) -> Optional[str]:
    async with room.queue_lock:
        if not room.queue: return None
        id_ = room.queue.pop(0)
    await save_room_state(room)
    await room_broadcast_queue(room)
    return id_

async def room_broadcast_state(room: Room):
    await room.broadcast({"type": "state", "data": {
        **room.public_state(),
        "queue": await room.get_queue_detailed()
    }})

async def room_broadcast_queue(room: Room):
    await room.broadcast({"type": "queue:update", "data": await room.get_queue_detailed()})

async def room_broadcast_presence(room: Room):
    """Difunde quién está en la sala: conteo, lista de user_ids y host."""
    members = [room.members[w] for w in list(room.connections) if w in room.members]
    await room.broadcast({"type": "presence", "data": {
        "count": len(members),
        "listeners": members,
        "host": room.created_by,
        "names": {m: room.names[m] for m in members if m in room.names},
    }})

async def room_maybe_autostart_internal(room: Room):
    # Función interna que asume que room.state_lock ya está adquirido
    print(f"[DEBUG] room_maybe_autostart_internal for room {room.id}: current_id={room.player.current_id}, queue_len={len(room.queue)}")
    if room.player.current_id:
        print(f"[DEBUG] Already playing {room.player.current_id}, skipping autostart")
        return

    # Buscar el siguiente track válido sin recursión para evitar consumir toda la cola
    max_attempts = min(10, len(room.queue))  # Máximo 10 intentos para evitar bucles infinitos
    attempts = 0
    next_id = None
    meta = None

    while attempts < max_attempts:
        next_id = await room_shift_queue(room)
        print(f"[DEBUG] Attempt {attempts + 1}: Shifted next_id: {next_id}")

        if not next_id:
            print(f"[DEBUG] No more tracks in queue, broadcasting empty state")
            await room_broadcast_state(room)
            return

        meta = store.get_track(next_id)

        if meta:
            print(f"[DEBUG] Found valid track {next_id}: {meta.get('title')}")
            break
        else:
            print(f"[DEBUG] Track {next_id} not found in DB, skipping track")
            # TODO: Implementar extracción de metadata si es necesario
            # # Intentar extraer metadata para este track
            # try:
            #     print(f"[DEBUG] Attempting to extract metadata for {next_id}")
            #     extracted_meta = await extract_track_metadata(next_id)
            #     if extracted_meta:
            #         meta = extracted_meta
            #         print(f"[DEBUG] Successfully extracted metadata for {next_id}: {meta.get('title')}")
            #         break
            #     else:
            #         print(f"[DEBUG] Failed to extract metadata for {next_id}")
            # except Exception as e:
            #     print(f"[DEBUG] Error extracting metadata for {next_id}: {e}")

        attempts += 1

    if not meta:
        print(f"[DEBUG] No valid tracks found after {attempts} attempts, broadcasting empty state")
        await room_broadcast_state(room)
        return

    print(f"[DEBUG] Starting track {next_id}: {meta.get('title')}")
    room.player.current_id = next_id

    # Verificar si es modo híbrido
    if meta.get("mode") == "hybrid":
        print(f"[HYBRID] Track {next_id} is in hybrid mode, using client-side player")
        # Para modo híbrido, usar duración de metadatos si está disponible, sino placeholder
        existing_duration = float(meta.get("seconds") or meta.get("duration") or 0)
        room.player.duration = existing_duration if existing_duration > 0 else 240.0  # 4 minutos placeholder
        print(f"[HYBRID] Using duration: {room.player.duration}s ({'from metadata' if existing_duration > 0 else 'placeholder'})")
    else:
        # Modo tradicional con yt-dlp
        room.player.duration = float(meta.get("seconds") or 0)

    room.player.paused = False
    room.player.paused_at = 0.0
    room.player.started_at = time.time()
    print(f"[DEBUG] Player state: current_id={room.player.current_id}, paused={room.player.paused}, playing={room.player.playing()}, mode={meta.get('mode', 'traditional')}")
    await room.broadcast({"type":"player:next","data":{"current":{"id":meta["id"],"title":meta["title"]}}})
    await room_broadcast_state(room)

async def room_maybe_autostart(room: Room):
    # Función wrapper que adquiere el lock
    async with room.state_lock:
        await room_maybe_autostart_internal(room)

async def room_cmd_play(room: Room, at: Optional[float] = None):
    # print(f"[DEBUG] room_cmd_play: Entering function for room {room.id}")  # Comentado
    async with room.state_lock:
        # print(f"[DEBUG] room_cmd_play: Acquired state_lock")  # Comentado
        if not room.player.current_id:
            print(f"[PLAY] No current track, starting autoplay from queue")
            await room_maybe_autostart_internal(room)
            return
        if not room.player.paused:
            # print(f"[DEBUG] room_cmd_play: Already playing, returning")  # Comentado
            return
        seek = room.player.paused_at if at is None else max(0.0, float(at))
        room.player.started_at = time.time() - seek
        room.player.paused = False
        print(f"[PLAY] Resumed playback at {seek}s")
    await room_broadcast_state(room)

async def room_cmd_pause(room: Room):
    async with room.state_lock:
        if not room.player.current_id or room.player.paused: return
        room.player.paused_at = room.player.pos()
        room.player.paused = True
    await room_broadcast_state(room)

async def room_cmd_seek(room: Room, at: float):
    async with room.state_lock:
        if not room.player.current_id: return
        at = max(0.0, min(float(at), room.player.duration or 0.0))
        if room.player.paused: room.player.paused_at = at
        else: room.player.started_at = time.time() - at
    await room_broadcast_state(room)

async def room_cmd_next(room: Room):
    async with room.state_lock:
        room.player.current_id = None
        room.player.duration = 0.0
        room.player.started_at = None
        room.player.paused = False
        room.player.paused_at = 0.0
    await room_maybe_autostart(room)

# ---- Ticker: emite tiempo y avanza al terminar (para todas las rooms) ----
async def ticker():
    while True:
        await asyncio.sleep(1)
        for room_id, room in list(rooms.items()):
            if not room.player.current_id or room.player.paused:
                continue
            pos = room.player.pos()
            await room.broadcast({"type":"player:tick","data":{"position":pos,"positionLabel":mmss(pos)}})
            # No hacer auto-advance si la duración es un placeholder conocido (180s, 240s)
            # para dar tiempo a que el cliente detecte la duración real
            if room.player.duration and pos >= room.player.duration - 0.3:
                if room.player.duration in [180, 240]:
                    if int(pos) % 5 == 0:  # Log every 5 seconds near the end
                        print(f"[TICKER] SKIPPING auto-advance at {pos:.1f}s - duration is placeholder ({room.player.duration}s)")
                else:
                    print(f"[TICKER] Auto-advancing track at {pos:.1f}s/{room.player.duration}s")
                    await room_cmd_next(room)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Servidor de oficina en Windows: impedir que la PC se suspenda MIENTRAS el servidor
    # corre (la pantalla sí puede apagarse). Lo activa scripts/servidor-oficina.ps1.
    if os.name == "nt" and os.getenv("KEEP_AWAKE") == "1":
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        print("[STARTUP] KEEP_AWAKE: la PC no se suspenderá mientras el servidor esté encendido")
    # Arranque: lanzar tareas de fondo (reemplaza el deprecado @app.on_event("startup"))
    ticker_task = asyncio.create_task(ticker())
    cleanup_task = asyncio.create_task(cleanup_old_sessions())
    try:
        yield
    finally:
        # Apagado: cancelar tareas de fondo limpiamente
        ticker_task.cancel()
        cleanup_task.cancel()

app = FastAPI(title="Music Realtime FastAPI", lifespan=lifespan)
accounts.init_db()
store.init(accounts.DB_PATH)
app.include_router(accounts.router)  # /api/auth/*, /api/me/library (antes del catch-all del SPA)
import music  # búsqueda estilo Spotify con YouTube Music: /api/music/search, /api/music/album/{id}
app.include_router(music.router)
import lyrics  # /api/lyrics (letras guardadas en SQLite)
app.include_router(lyrics.router)
import canvas  # /canvas/{id}: trozo corto del videoclip para el fondo del reproductor
app.include_router(canvas.router)

def _is_proxied(request: Request) -> bool:
    """True si la petición llegó por un proxy (Cloudflare Tunnel = desde internet).
    Ojo: con el túnel TODO llega desde 127.0.0.1 (cloudflared corre en esta PC), así que
    hay que mirar las cabeceras de proxy, no la IP."""
    return any(h in request.headers for h in ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "forwarded"))

def _is_local_request(request: Request) -> bool:
    """True solo si la petición sale de la propia PC del servidor (no de la red ni de internet)."""
    return not _is_proxied(request) and (request.client.host if request.client else "") in ("127.0.0.1", "::1", "localhost")

# ---- Cloudflare Access: solo para CREAR salas desde internet ----
# La app es pública; crear una sala exige haber pasado por Cloudflare Access (código por
# correo). Access protege la ruta /acceso/* y añade un JWT firmado (cabecera
# Cf-Access-Jwt-Assertion / cookie CF_Authorization) que aquí VERIFICAMOS con las claves
# públicas del equipo: no basta con que la cabecera exista (podría falsificarse).
CF_ACCESS_TEAM = os.getenv("CF_ACCESS_TEAM", "").strip()  # p. ej. "bold-dawn-12c7"
CF_ACCESS_AUD = os.getenv("CF_ACCESS_AUD", "").strip()    # opcional: "Application Audience (AUD) Tag"
_cf_jwks = None

def _cf_access_identity(request: Request, check_aud: bool = True) -> Optional[Dict[str, Any]]:
    """Claims del JWT de Access si es válido (firma, emisor, caducidad y, si se configuró, AUD)."""
    token = request.headers.get("cf-access-jwt-assertion") or request.cookies.get("CF_Authorization")
    if not token or not CF_ACCESS_TEAM:
        return None
    import jwt  # PyJWT[crypto]
    global _cf_jwks
    issuer = f"https://{CF_ACCESS_TEAM}.cloudflareaccess.com"
    try:
        if _cf_jwks is None:
            _cf_jwks = jwt.PyJWKClient(f"{issuer}/cdn-cgi/access/certs", cache_keys=True)
        key = _cf_jwks.get_signing_key_from_jwt(token).key
        return jwt.decode(
            token, key, algorithms=["RS256"], issuer=issuer,
            audience=CF_ACCESS_AUD or None, options={"verify_aud": check_aud and bool(CF_ACCESS_AUD)},
        )
    except Exception as e:
        print(f"[ACCESS] JWT rechazado: {e}")
        return None

# Registro: basta con que Access haya comprobado el correo, sea cual sea la aplicación del equipo
accounts.access_identity = lambda request: _cf_access_identity(request, check_aud=False)
app.post("/acceso/api/register")(accounts.confirm_with_access)  # misma acción bajo la ruta protegida

async def _may_create_room(request: Request) -> bool:
    """Red de la oficina / esta PC: siempre. Desde internet: solo con Access válido."""
    if not _is_proxied(request):
        return True
    return await asyncio.to_thread(_cf_access_identity, request) is not None

# Configurar CORS. Nota: allow_credentials NO puede ser True junto con allow_origins="*"
# (los navegadores lo rechazan). La app no usa cookies, así que va en False.
_cors_origins = ["*"] if ALLOWED_ORIGINS.strip() == "*" else [o.strip() for o in ALLOWED_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

async def cleanup_old_sessions():
    """Limpia sesiones antiguas cada hora"""
    while True:
        await asyncio.sleep(3600)  # 1 hora
        try:
            removed = store.purge_room_sessions(ROOM_SESSION_TTL)
            if removed:
                print(f"[CLEANUP] Eliminadas {removed} sesiones antiguas")
        except Exception as e:
            print(f"[CLEANUP] Error: {e}")

# -------- REST ----------
@app.get("/health")
def health_check():
    """Health check endpoint para UptimeRobot y Render con estadísticas"""
    from datetime import datetime

    # Estadísticas básicas
    counts = store.track_counts()
    total_tracks = counts["total"]
    unavailable_tracks = counts["unavailable"]
    success_rate = ((total_tracks - unavailable_tracks) / total_tracks * 100) if total_tracks > 0 else 100

    # Estado del sistema de detección de bot
    cooldown_active = is_bot_detection_active()

    status = "healthy"
    if success_rate < 50:
        status = "degraded"
    if cooldown_active:
        status = "limited"

    return {
        "status": status,
        "timestamp": datetime.utcnow().isoformat(),
        "stats": {
            "total_tracks": total_tracks,
            "unavailable_tracks": unavailable_tracks,
            "success_rate": round(success_rate, 1),
            "bot_detection_count": bot_detection_count,
            "cooldown_active": cooldown_active
        }
    }

class TrackIn(BaseModel):
    urlOrId: str
    enqueue: Optional[bool] = False

class TrackMetadata(BaseModel):
    id: str
    title: Optional[str] = None
    seconds: Optional[int] = None

@app.get("/api/tracks")
def api_tracks():
    return store.all_tracks()

@app.post("/api/admin/clear-cache")
def api_clear_cache(request: Request, track_ids: List[str] = Body(default=[])):
    """Limpia el cache de tracks específicos o todos si no se especifican"""
    if not _is_local_request(request):  # administración solo desde la PC del servidor
        return JSONResponse({"error": "Solo disponible desde el servidor"}, status_code=403)
    if not track_ids:
        cleared = store.delete_unavailable_tracks()
        return {"message": f"Cache limpiado: {cleared} tracks no disponibles eliminados"}
    cleared = store.delete_tracks(track_ids)
    return {"message": f"Cache limpiado: {cleared} tracks eliminados"}

@app.post("/api/admin/reset-bot-detection")
def api_reset_bot_detection(request: Request):
    if not _is_local_request(request):
        return JSONResponse({"error": "Solo disponible desde el servidor"}, status_code=403)
    """Resetea el contador de detección de bot manualmente"""
    global bot_detection_count, last_bot_detection
    old_count = bot_detection_count
    bot_detection_count = 0
    last_bot_detection = 0
    return {"message": f"Contador de detección de bot reseteado (era: {old_count})"}

@app.post("/api/tracks")
async def api_add_track(payload: TrackIn, request: Request):
    rec = await ensure_track(payload.urlOrId)
    if payload.enqueue:
        # Legacy: usar room "default"
        room = await get_or_create_room("default")
        await room_enqueue_track(room, rec["id"])
        store.log_request(rec["id"], accounts.current_user(request), "default")
    return rec

@app.patch("/api/tracks/metadata")
async def api_update_track_metadata(payload: TrackMetadata):
    """Actualiza metadata de un track (título y duración) para sincronización"""
    # Actualizar solo los campos proporcionados
    changes: Dict[str, Any] = {}
    if payload.title and not payload.title.startswith('YouTube Video'):
        changes["title"] = payload.title
    if payload.seconds and payload.seconds > 0:
        changes["seconds"] = changes["duration"] = payload.seconds  # Sincronizar ambos campos

    if not store.update_track(payload.id, **changes):
        return {"error": "Track not found", "id": payload.id}

    if changes:
        print(f"[METADATA] Updated {payload.id}: title={payload.title}, seconds={payload.seconds}")
        try:
            # Avisar a todas las salas de que cambió la metadata
            for room in list(rooms.values()):
                await room_broadcast_state(room)
        except Exception as e:
            print(f"[METADATA] Broadcasting error (non-critical): {e}")

    return {"success": bool(changes), "id": payload.id}

async def get_video_duration_api(video_id: str) -> int:
    """Obtiene la duración real de un video usando YouTube Data API v3"""
    try:
        import httpx
        import re

        # API key desde variable de entorno (ver YOUTUBE_API_KEY arriba)
        api_key = YOUTUBE_API_KEY
        if not api_key:
            print("[YT-API] YOUTUBE_API_KEY no configurada; se omite la consulta de duración por API")
            return None

        # URL de la YouTube Data API para obtener detalles del video
        url = f"https://www.googleapis.com/youtube/v3/videos"
        params = {
            "part": "contentDetails",
            "id": video_id,
            "key": api_key,
            "fields": "items(contentDetails/duration)"
        }

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url, params=params)

            if response.status_code == 200:
                data = response.json()
                items = data.get("items", [])

                if items:
                    duration_iso = items[0].get("contentDetails", {}).get("duration", "")

                    if duration_iso:
                        # Convertir ISO 8601 duration (PT4M13S) a segundos
                        duration_seconds = parse_iso8601_duration(duration_iso)
                        print(f"[YT-API] Duration for {video_id}: {duration_seconds}s ({duration_iso})")
                        return duration_seconds

        print(f"[YT-API] No duration found for {video_id}")
        return None

    except Exception as e:
        print(f"[YT-API] Error getting duration for {video_id}: {e}")
        return None

def parse_iso8601_duration(duration_str: str) -> int:
    """Convierte duración ISO 8601 (PT4M13S) a segundos"""
    try:
        import re
        # Patrón para PT4M13S o PT1H2M3S
        pattern = r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?'
        match = re.match(pattern, duration_str)

        if match:
            hours = int(match.group(1) or 0)
            minutes = int(match.group(2) or 0)
            seconds = int(match.group(3) or 0)

            total_seconds = hours * 3600 + minutes * 60 + seconds
            return total_seconds

        return 180  # fallback
    except:
        return 180  # fallback

async def check_ytdlp_rate_limit():
    """Verifica y aplica rate limiting para yt-dlp según documentación oficial"""
    async with _ytdlp_lock:
        now = time.time()

        # Limpiar requests antiguos (más de 1 hora)
        global _ytdlp_request_times
        _ytdlp_request_times = [t for t in _ytdlp_request_times if now - t < 3600]

        # Verificar límite por hora
        if len(_ytdlp_request_times) >= YTDLP_MAX_REQUESTS_PER_HOUR:
            oldest_request = min(_ytdlp_request_times)
            wait_time = 3600 - (now - oldest_request)
            print(f"[YT-DLP] Rate limit reached, need to wait {wait_time:.1f} seconds")
            raise Exception(f"Rate limit exceeded. Try again in {wait_time:.1f} seconds")

        # Verificar intervalo mínimo
        if _ytdlp_request_times:
            last_request = max(_ytdlp_request_times)
            time_since_last = now - last_request
            if time_since_last < YTDLP_MIN_INTERVAL:
                wait_time = YTDLP_MIN_INTERVAL - time_since_last
                print(f"[YT-DLP] Waiting {wait_time:.1f}s to respect minimum interval")
                await asyncio.sleep(wait_time)

        # Registrar este request
        _ytdlp_request_times.append(time.time())
        print(f"[YT-DLP] Rate limit OK. Requests in last hour: {len(_ytdlp_request_times)}/{YTDLP_MAX_REQUESTS_PER_HOUR}")

@app.get("/api/metadata/{video_id}")
async def api_get_metadata(video_id: str):
    """Obtiene metadata de YouTube usando búsqueda híbrida (sin yt-dlp)"""
    try:
        print(f"[HYBRID-API] Extracting metadata for {video_id}")

        # **NUEVA ESTRATEGIA**: Desactivar yt-dlp completamente y usar híbrido

        # Intentar obtener metadata de la base de datos primero
        existing_track = store.get_track(video_id)
        if existing_track and not existing_track.get('title', '').startswith('YouTube Video'):
            print(f"[HYBRID-API] Using existing metadata from database for {video_id}")
            return {
                "id": video_id,
                "title": existing_track.get('title', f'YouTube Video {video_id}'),
                "duration": existing_track.get('seconds', 180),
                "seconds": existing_track.get('seconds', 180),
                "uploader": existing_track.get('uploader', 'Unknown'),
                "thumbnail": existing_track.get('thumbnail', f'https://i.ytimg.com/vi/{video_id}/hqdefault.jpg'),
                "source": "database_cached"
            }

        # Buscar metadata usando YouTube Search
        print(f"[HYBRID-API] Searching for {video_id} using YouTube Search")
        search_results = await search_youtube_async(video_id, max_results=5)

        title = f"YouTube Video {video_id}"
        duration = 180  # Default fallback
        uploader = "Unknown"
        thumbnail = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        description = ""

        # Buscar el video específico en los resultados
        for result in search_results:
            if result.get('id', {}).get('videoId') == video_id:
                title = result.get('snippet', {}).get('title', title)
                uploader = result.get('snippet', {}).get('channelTitle', uploader)
                description = result.get('snippet', {}).get('description', '')[:200] + '...' if result.get('snippet', {}).get('description') else ''
                thumb_data = result.get('snippet', {}).get('thumbnails', {})
                if 'medium' in thumb_data:
                    thumbnail = thumb_data['medium'].get('url', thumbnail)
                break

        # Intentar obtener duración real usando YouTube Data API
        try:
            duration_data = await get_video_duration_api(video_id)
            if duration_data:
                duration = duration_data
                print(f"[HYBRID-API] Found real duration: {duration}s")
        except Exception as e:
            print(f"[HYBRID-API] Could not get duration, using fallback: {e}")

        metadata = {
            "id": video_id,
            "title": title,
            "duration": duration,
            "seconds": duration,
            "uploader": uploader,
            "description": description,
            "thumbnail": thumbnail,
            "source": "hybrid_api"
        }

        print(f"[HYBRID-API] Successfully extracted: {metadata['title']} ({metadata['duration']}s)")
        return metadata

    except Exception as e:
        error_str = str(e)
        print(f"[HYBRID-API] Error extracting metadata for {video_id}: {error_str}")

        # Fallback básico
        return {
            "id": video_id,
            "title": f"YouTube Video {video_id}",
            "duration": 180,
            "seconds": 180,
            "uploader": "Unknown",
            "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            "error": error_str,
            "source": "hybrid_fallback"
        }

@app.get("/api/queue")
async def api_queue():
    # Legacy endpoint: retorna cola de room "default"
    room = await get_or_create_room("default")
    return await room.get_queue_detailed()

@app.post("/api/queue/next")
async def api_queue_next():
    # Legacy endpoint: avanza en room "default"
    room = await get_or_create_room("default")
    await room_cmd_next(room)
    return {"ok": True}

@app.post("/api/download")
async def api_download_track(payload: TrackIn):
    """Descarga una canción sin agregarla a la cola principal (para playlists)"""
    rec = await ensure_track(payload.urlOrId)
    return rec

@app.get("/api/search")
async def api_search(q: str, maxResults: int = 30):
    """Buscar música en YouTube"""
    if not q:
        return JSONResponse({"error": "Query parameter 'q' is required"}, status_code=400)

    results = await search_youtube_async(q, maxResults)
    return {
        "items": results,
        "pageInfo": {
            "totalResults": len(results),
            "resultsPerPage": maxResults
        }
    }

# ---- Audio real vía yt-dlp (cliente android) para reproducción con <audio> ----
# Habilita background fiable (HTMLAudioElement) y espectro real (Web Audio), a cambio
# de extraer el stream en el servidor (sujeto a límites de YouTube).
_audio_cache: Dict[str, Dict[str, Any]] = {}
_audio_cache_lock = asyncio.Lock()
# AUDIO_PROXY=off desactiva /audio (responde 503 al instante). Útil en hostings con IP de
# datacenter (Render), donde YouTube bloquea SIEMPRE la extracción: así el cliente cae al
# iframe de inmediato en vez de esperar ~20 s a que falle cada intento.
AUDIO_PROXY_ENABLED = os.getenv("AUDIO_PROXY", "on").strip().lower() not in ("off", "0", "false", "no")

def _ytdlp_cookies() -> Optional[str]:
    """Ruta a un cookies.txt (formato Netscape) si está configurado, para saltar el
    bloqueo anti-bot de YouTube en IPs de servidor. Soporta:
      - YTDLP_COOKIES_FILE: ruta a un archivo (p. ej. un Secret File de Render: /etc/secrets/cookies.txt)
      - YTDLP_COOKIES: el contenido del cookies.txt (se vuelca a /tmp)
    """
    explicit = os.getenv("YTDLP_COOKIES_FILE")
    candidates = [explicit] if explicit else []
    # Rutas típicas donde Render coloca un Secret File llamado "cookies.txt"
    candidates += ["/etc/secrets/cookies.txt", "cookies.txt", "/opt/render/project/src/cookies.txt"]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    content = os.getenv("YTDLP_COOKIES")
    if content and content.strip():
        tmp = os.path.join(tempfile.gettempdir(), "yt_cookies.txt")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(content)
            return tmp
        except Exception:
            return None
    return None

def _extract_audio_ytdlp(video_id: str) -> Dict[str, Any]:
    """Extrae URL de audio + headers con yt-dlp (>= 2026.10, ver requirements.txt).

    Notas (probado 2026-11-05 desde IP residencial):
    - Clientes por defecto de yt-dlp (hoy 'tv'): dan m4a reproducible, pero YouTube exige
      resolver un reto JavaScript -> necesita un runtime JS (Deno o Node) + yt-dlp-ejs.
    - 'android_vr'/'android' ya exigen PO token: googlevideo corta con 403 tras ~1 MB.
    - La URL no es válida hasta `available_at` (~5 s): antes responde 403. Esperamos aquí.
    """
    import yt_dlp
    opts = {
        # m4a (AAC) primero: lo reproduce cualquier navegador, incluido Safari/iOS
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "skip_download": True,
        "js_runtimes": {"deno": {}, "node": {}},
    }
    cookies = _ytdlp_cookies()
    if cookies:
        print(f"[AUDIO] {video_id} | cookies: SÍ ({cookies})")
        opts["cookiefile"] = cookies
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    fmt = info if info.get("url") else (info.get("requested_formats") or [{}])[0]
    url = fmt.get("url")
    if not url:
        raise Exception("yt-dlp no devolvió URL de audio")
    available_at = fmt.get("available_at") or info.get("available_at")
    if available_at:
        wait = float(available_at) - time.time()
        if 0 < wait < 30:
            time.sleep(wait + 0.3)  # corre en un hilo (asyncio.to_thread): no bloquea el loop
    return {
        "stream_url": url,
        "headers": fmt.get("http_headers") or {},
        "content_type": f"audio/{fmt.get('ext', 'mp4')}",
        "ext": fmt.get("ext") or "m4a",
        "timestamp": time.time(),
    }

def _extract_audio_pytubefix(video_id: str) -> Dict[str, Any]:
    """Extrae con pytubefix usando el cliente WEB. Genera un PO token automáticamente
    (requiere Node.js en el servidor) que a veces evita el anti-bot que tumba a yt-dlp
    desde IPs de datacenter."""
    if not PYTUBEFIX_AVAILABLE:
        raise Exception("pytubefix no disponible")
    yt = YouTube(f"https://www.youtube.com/watch?v={video_id}", client="WEB")
    stream = yt.streams.get_audio_only() or yt.streams.filter(only_audio=True).first()
    if not stream or not stream.url:
        raise Exception("pytubefix no devolvió stream de audio")
    return {
        "stream_url": stream.url,
        "headers": {"User-Agent": get_random_user_agent()},
        "content_type": stream.mime_type or "audio/mp4",
        "timestamp": time.time(),
    }

def _extract_audio(video_id: str) -> Dict[str, Any]:
    """Intenta varios métodos de extracción y devuelve el primero que funcione.
    yt-dlp va primero: pytubefix (cliente WEB) ahora devuelve URLs SABR que un <audio>
    no puede reproducir (googlevideo responde 'sabr.malformed_config' en formato UMP)."""
    errors = []
    try:
        src = _extract_audio_ytdlp(video_id)
        print(f"[AUDIO] {video_id} | método: yt-dlp OK")
        return src
    except Exception as e:
        print(f"[AUDIO] {video_id} | yt-dlp falló: {e}")
        errors.append(f"yt-dlp: {e}")
    if PYTUBEFIX_AVAILABLE:
        try:
            src = _extract_audio_pytubefix(video_id)
            print(f"[AUDIO] {video_id} | método: pytubefix WEB OK")
            return src
        except Exception as e:
            print(f"[AUDIO] {video_id} | pytubefix falló: {e}")
            errors.append(f"pytubefix: {e}")
    raise Exception(" | ".join(errors) or "sin método de extracción")

_audio_inflight: Dict[str, "asyncio.Future[Dict[str, Any]]"] = {}

async def _get_audio_source(video_id: str) -> Dict[str, Any]:
    async with _audio_cache_lock:
        cached = _audio_cache.get(video_id)
        if cached and time.time() - cached["timestamp"] < 18000:  # ~5h (las URLs expiran)
            return cached
        # Una sola extracción por id a la vez (p. ej. precarga + reproducción simultáneas)
        fut = _audio_inflight.get(video_id)
        if fut is None:
            fut = asyncio.ensure_future(asyncio.to_thread(_extract_audio, video_id))
            _audio_inflight[video_id] = fut
    try:
        src = await fut
    finally:
        async with _audio_cache_lock:
            _audio_inflight.pop(video_id, None)
    async with _audio_cache_lock:
        _audio_cache[video_id] = src
        # Cache acotada: descartar las entradas más viejas
        if len(_audio_cache) > 300:
            for k, _ in sorted(_audio_cache.items(), key=lambda kv: kv[1]["timestamp"])[:50]:
                _audio_cache.pop(k, None)
    return src

# ---- Cache de audio EN DISCO ----
# YouTube obliga a esperar ~5 s (+ ~3 s de extracción) antes de servir CADA canción nueva,
# y eso no se puede saltar. Así que la primera vez que suena una canción la guardamos en
# disco (~3 MB): desde entonces carga al instante para cualquier persona de la oficina.
# LRU por tamaño: AUDIO_CACHE_MAX_MB (0 = desactivada). Carpeta: media/audio (ignorada en git).
AUDIO_CACHE_DIR = os.path.join(MEDIA_DIR, "audio")
AUDIO_CACHE_MAX_BYTES = int(os.getenv("AUDIO_CACHE_MAX_MB", "10000")) * 1024 * 1024
# Tope por canción: ~20 MB son ~20 min de audio. Lo más largo (mixes de horas) no se guarda.
AUDIO_CACHE_MAX_FILE_BYTES = int(os.getenv("AUDIO_CACHE_MAX_FILE_MB", "20")) * 1024 * 1024
os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)
_VIDEO_ID_RE = re.compile(r"^[\w-]{11}$")
_AUDIO_MIME = {"m4a": "audio/mp4", "mp4": "audio/mp4", "webm": "audio/webm"}
_downloads: Dict[str, "asyncio.Task[None]"] = {}
_download_sem = asyncio.Semaphore(2)  # suave con YouTube: máx. 2 descargas a la vez

def _cached_audio_file(video_id: str) -> Optional[str]:
    if not _VIDEO_ID_RE.match(video_id):
        return None
    for ext in _AUDIO_MIME:
        p = os.path.join(AUDIO_CACHE_DIR, f"{video_id}.{ext}")
        if os.path.isfile(p):
            return p
    return None

canvas.cookies_file = _ytdlp_cookies
canvas.DIR = os.path.join(MEDIA_DIR, "canvas")
canvas.hold = lyrics.listening  # la letra va antes que el video de fondo
canvas.ENABLED = canvas.ENABLED and AUDIO_PROXY_ENABLED  # donde YouTube bloquea el audio, también el video
lyrics.audio_file = _cached_audio_file  # para poner tiempos a las letras escuchando la canción

def _evict_audio_cache() -> None:
    """Borra lo menos escuchado recientemente (mtime) hasta quedar bajo el 90% del límite."""
    try:
        files = []
        for name in os.listdir(AUDIO_CACHE_DIR):
            if name.endswith(".part"):
                continue
            p = os.path.join(AUDIO_CACHE_DIR, name)
            st = os.stat(p)
            files.append((st.st_mtime, st.st_size, p))
        total = sum(f[1] for f in files)
        if total <= AUDIO_CACHE_MAX_BYTES:
            return
        for _, size, p in sorted(files):
            if total <= AUDIO_CACHE_MAX_BYTES * 0.9:
                break
            os.remove(p)
            total -= size
    except Exception as e:
        print(f"[AUDIO-CACHE] error al limpiar: {e}")

def _plain_m4a(path: str) -> None:
    """YouTube da el m4a en fragmentos y Safari/iPhone suma la duración dos veces: una canción de 3:30
    sale de 7:00, con la segunda mitad muda. Se reescribe como archivo normal, sin recodificar."""
    try:
        import av
    except ImportError:  # sin PyAV: la app también corrige la duración
        return
    plain = path + ".plain.part"
    try:
        with av.open(path) as source, av.open(plain, "w", format="mp4", options={"movflags": "+faststart"}) as target:
            audio = source.streams.audio[0]
            copy = target.add_stream_from_template(audio)
            for packet in source.demux(audio):
                if packet.dts is not None:
                    packet.stream = copy
                    target.mux(packet)
        os.replace(plain, path)
    except Exception as e:
        print(f"[AUDIO-CACHE] sin convertir {os.path.basename(path)}: {e}")
    finally:
        if os.path.exists(plain):
            os.remove(plain)

async def _download_audio_to_cache(video_id: str) -> None:
    import httpx
    async with _download_sem:
        if _cached_audio_file(video_id):
            return
        src = await _get_audio_source(video_id)
        ext = src.get("ext") if src.get("ext") in _AUDIO_MIME else "m4a"
        final = os.path.join(AUDIO_CACHE_DIR, f"{video_id}.{ext}")
        tmp = final + ".part"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True) as client:
                start, total = 0, None
                with open(tmp, "wb") as f:
                    while total is None or start < total:
                        end = start + AUDIO_CHUNK - 1
                        r = await client.get(src["stream_url"], headers={**src["headers"], "Range": f"bytes={start}-{end}"})
                        r.raise_for_status()
                        if "vnd.yt-ump" in r.headers.get("content-type", ""):
                            raise Exception("stream SABR/UMP no reproducible")
                        if not r.content:  # nunca guardar una canción a medias
                            raise Exception(f"YouTube cortó la descarga en {start} de {total}")
                        cr = r.headers.get("content-range", "")  # "bytes 0-1048575/2804967"
                        total = int(cr.rsplit("/", 1)[1]) if "/" in cr and not cr.endswith("*") else start + len(r.content)
                        if total > AUDIO_CACHE_MAX_FILE_BYTES:
                            # Mixes / discos completos (cientos de MB): se escuchan por streaming, no se guardan
                            print(f"[AUDIO-CACHE] {video_id} no se guarda: {total // 1048576} MB > límite por archivo")
                            return
                        f.write(r.content)
                        start += len(r.content)
            if ext == "m4a":
                await asyncio.to_thread(_plain_m4a, tmp)
            os.replace(tmp, final)
            print(f"[AUDIO-CACHE] {video_id} guardado ({start // 1024} KB)")
            _evict_audio_cache()
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

def _ensure_audio_download(video_id: str) -> None:
    """Lanza (una sola vez por id) la descarga a disco en segundo plano."""
    if AUDIO_CACHE_MAX_BYTES <= 0 or not _VIDEO_ID_RE.match(video_id):
        return
    if video_id in _downloads or _cached_audio_file(video_id):
        return
    async def run():
        try:
            await _download_audio_to_cache(video_id)
        except Exception as e:
            print(f"[AUDIO-CACHE] {video_id} no se pudo guardar: {e}")
        finally:
            _downloads.pop(video_id, None)
    _downloads[video_id] = asyncio.create_task(run())

async def _wait_audio_download(video_id: str) -> bool:
    """Unos 2 s más, pero siempre se sirve el mismo archivo: el de YouTube y el guardado no son iguales."""
    _ensure_audio_download(video_id)
    task = _downloads.get(video_id)
    if task:
        await asyncio.wait({task}, timeout=30)
    return _cached_audio_file(video_id) is not None

def _serve_cached_audio(request: Request, path: str):
    """Sirve un archivo de la cache con soporte de Range (Starlette 0.35 no lo trae)."""
    size = os.path.getsize(path)
    ctype = _AUDIO_MIME.get(path.rsplit(".", 1)[-1], "audio/mp4")
    try:
        os.utime(path, None)  # LRU: marcar como usado recientemente
    except OSError:
        pass
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=86400"}
    m = re.match(r"bytes=(\d*)-(\d*)$", (request.headers.get("range") or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        headers["Content-Length"] = str(size)
        return FileResponse(path, media_type=ctype, headers=headers)
    if m.group(1):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else size - 1
    else:  # sufijo: "bytes=-500" = los últimos 500 bytes
        start, end = max(0, size - int(m.group(2))), size - 1
    end = min(end, size - 1)
    if start >= size or start > end:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(ranged_stream(path, start, end), status_code=206, media_type=ctype, headers=headers)

@app.get("/audio/{video_id}/prefetch")
async def audio_prefetch(video_id: str):
    """Deja lista la canción (extracción + descarga a disco en segundo plano). La usa el
    frontend para las PRÓXIMAS canciones y, con un tiempo límite corto, para saber si una
    canción ya está en disco (respuesta inmediata -> se reproduce directo, sin esperas)."""
    if _cached_audio_file(video_id):
        return {"ok": True, "cached": True}
    if not AUDIO_PROXY_ENABLED:
        return JSONResponse({"ok": False, "reason": "disabled"}, status_code=503)
    try:
        await _get_audio_source(video_id)
    except Exception as e:
        return JSONResponse({"ok": False, "reason": str(e)[:200]}, status_code=502)
    return {"ok": True, "cached": await _wait_audio_download(video_id)}

# Pedimos a googlevideo trozos acotados (como hace yt-dlp, http_chunk_size=10 MB) en vez
# del rango abierto "bytes=0-" que manda <audio>: la respuesta 206 trae Content-Range con
# el total y el navegador pide el siguiente trozo por su cuenta. Evita descargas enormes
# de una sola vez (mixes de horas) y los cortes de googlevideo con peticiones muy largas.
AUDIO_CHUNK = 10 * 1024 * 1024
_RANGE_RE = re.compile(r"bytes=(\d+)-(\d*)$")

def _bounded_range(range_header: Optional[str]) -> str:
    m = _RANGE_RE.match((range_header or "bytes=0-").strip())
    if not m:
        return range_header or f"bytes=0-{AUDIO_CHUNK - 1}"  # p. ej. sufijo "bytes=-500": tal cual
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else start + AUDIO_CHUNK - 1
    end = min(end, start + AUDIO_CHUNK - 1)
    return f"bytes={start}-{end}"

@app.api_route("/audio/{video_id}", methods=["GET", "HEAD"])
async def audio_proxy(request: Request, video_id: str):
    """Proxy de audio real (mismo origen) para un id de YouTube: extrae con yt-dlp y
    reenvía los bytes con los headers correctos + soporte de Range. Lo usa el
    HtmlAudioEngine del frontend (background fiable + espectro real)."""
    import httpx
    cached = _cached_audio_file(video_id)
    if cached:
        return _serve_cached_audio(request, cached)  # ya en disco: instantáneo
    if not AUDIO_PROXY_ENABLED:
        return JSONResponse({"error": "Proxy de audio desactivado (AUDIO_PROXY=off)"}, status_code=503)
    try:
        src = await _get_audio_source(video_id)
    except Exception as e:
        return JSONResponse({"error": f"No se pudo extraer el audio: {e}"}, status_code=502)
    # Guardarla y servirla del disco. Directo de YouTube, solo lo que no se guarda (mixes de horas) o falló
    if await _wait_audio_download(video_id):
        return _serve_cached_audio(request, _cached_audio_file(video_id))

    fwd = dict(src["headers"])  # incluye el User-Agent del cliente android
    fwd["Range"] = _bounded_range(request.headers.get("range"))

    client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0), follow_redirects=True)
    try:
        req = client.build_request("GET", src["stream_url"], headers=fwd)
        upstream = await client.send(req, stream=True)
        upstream.raise_for_status()
        # Un 200 con 'application/vnd.yt-ump' es un error SABR de YouTube, no audio:
        # tratarlo como fallo para que el cliente caiga al iframe en vez de colgarse.
        if "vnd.yt-ump" in upstream.headers.get("content-type", ""):
            await upstream.aclose()
            raise Exception("YouTube devolvió un stream SABR/UMP no reproducible")
    except Exception as e:
        await client.aclose()
        # La URL pudo expirar/fallar: invalidar cache para reintentar limpio
        async with _audio_cache_lock:
            _audio_cache.pop(video_id, None)
        return JSONResponse({"error": str(e)}, status_code=502)

    out_headers = {
        "Accept-Ranges": "bytes",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges",
    }
    if "content-length" in upstream.headers:
        out_headers["Content-Length"] = upstream.headers["content-length"]
    if "content-range" in upstream.headers:
        out_headers["Content-Range"] = upstream.headers["content-range"]
    ctype = upstream.headers.get("content-type", src.get("content_type", "audio/mp4"))

    span = re.match(r"bytes (\d+)-(\d+)/", upstream.headers.get("content-range", ""))

    async def body():
        """Si YouTube corta a mitad, sigue desde el mismo byte."""
        nonlocal upstream
        position, last = (int(span[1]), int(span[2])) if span else (0, None)
        try:
            for attempt in range(4):
                try:
                    if attempt:
                        await upstream.aclose()
                        await asyncio.sleep(attempt)
                        retry = client.build_request("GET", src["stream_url"], headers={**src["headers"], "Range": f"bytes={position}-{last}"})
                        upstream = await client.send(retry, stream=True)
                        upstream.raise_for_status()
                    async for chunk in upstream.aiter_raw(65536):
                        position += len(chunk)
                        yield chunk
                    if last is None or position > last:
                        return
                    raise httpx.ReadError("respuesta incompleta")
                except httpx.HTTPError as e:
                    print(f"[AUDIO] {video_id} cortado en {position}: {type(e).__name__}")
                    if last is None or attempt == 3:
                        raise
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(body(), status_code=upstream.status_code, media_type=ctype, headers=out_headers)

# Streaming: modo directo o archivo local
@app.api_route("/stream/{track_id}", methods=["GET", "HEAD"])
async def stream(request: Request, track_id: str):
    track = store.get_track(track_id)
    if not track:
        return JSONResponse({"error": "Track no encontrado"}, status_code=404)

    mode = track.get("mode", STREAMING_MODE)

    # MODO HÍBRIDO: No procesar con servidor, usar cliente
    if mode == "hybrid":
        return JSONResponse({
            "error": "Track en modo híbrido",
            "message": "Esta canción está siendo reproducida directamente por el cliente (YouTube Player)",
            "track_id": track_id,
            "title": track.get("title", "YouTube Video"),
            "mode": "hybrid"
        }, status_code=503)

    # MODO LIGHTWEIGHT: No hay streaming de servidor, solo gestión de cola
    if mode == "lightweight":
        return JSONResponse({
            "error": "Track en modo lightweight",
            "message": "Esta canción está siendo reproducida directamente por el cliente (YouTube Player). El servidor solo gestiona la cola.",
            "track_id": track_id,
            "title": track.get("title", "YouTube Video"),
            "mode": "lightweight",
            "youtube_url": track.get("url", f"https://www.youtube.com/watch?v={track_id}")
        }, status_code=503)

    # MODO NO DISPONIBLE: YouTube está bloqueando el acceso
    if mode == "unavailable":
        error_msg = track.get("error", "Track no disponible temporalmente")
        return JSONResponse({
            "error": error_msg,
            "message": "YouTube está bloqueando el acceso desde este servidor. Intenta más tarde.",
            "track_id": track_id,
            "title": track.get("title", "Unknown")
        }, status_code=503)

    # MODO DIRECTO: Proxy streaming desde YouTube (evita CORS)
    if mode == "direct":
        stream_url = track.get("stream_url")
        timestamp = track.get("timestamp", 0)

        # Si la URL expiró (> 5 horas), refrescarla
        if not stream_url or time.time() - timestamp > 18000:
            try:
                print(f"Refrescando URL expirada para {track_id}")
                await adaptive_delay()  # Aplicar delay antes de refrescar
                track = await asyncio.to_thread(_get_yt_stream_info_pytubefix, track_id)
                stream_url = track.get("stream_url")
            except Exception as e:
                print(f"Error refrescando stream: {e}")
                # Si falla, intentar usar la URL expirada por si aún funciona
                if stream_url:
                    print(f"Intentando con URL posiblemente expirada...")
                else:
                    return JSONResponse({"error": "No se pudo obtener stream de YouTube. Intenta más tarde."}, status_code=503)

        # Proxy con streaming real (sin bufferizar todo el audio en memoria) y soporte de Range.
        import httpx

        try:
            # Pasar Range header si existe (para seeking en el navegador)
            headers_to_youtube = {}
            range_header = request.headers.get("range")
            if range_header:
                headers_to_youtube["Range"] = range_header
                print(f"[PROXY] Range request: {range_header}")

            # Configurar timeout largo para streaming
            timeout = httpx.Timeout(60.0, connect=10.0)

            # Abrir cliente y request en modo streaming. NO usar 'async with' aquí: cerraría
            # el cliente antes de que StreamingResponse termine de emitir los chunks.
            client = httpx.AsyncClient(timeout=timeout, follow_redirects=True)
            try:
                req = client.build_request("GET", stream_url, headers=headers_to_youtube)
                youtube_response = await client.send(req, stream=True)
                youtube_response.raise_for_status()
            except Exception:
                await client.aclose()
                raise

            # Preparar headers de respuesta
            response_headers = {
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges",
                "Accept-Ranges": "bytes",
            }
            if "content-length" in youtube_response.headers:
                response_headers["Content-Length"] = youtube_response.headers["content-length"]
            if "content-range" in youtube_response.headers:
                response_headers["Content-Range"] = youtube_response.headers["content-range"]

            content_type = youtube_response.headers.get("content-type", "audio/webm")
            status_code = youtube_response.status_code
            print(f"[PROXY] YouTube response: {status_code}, Content-Length: {response_headers.get('Content-Length', 'unknown')}")

            # Generador que transmite los chunks a medida que llegan y cierra recursos al final.
            async def stream_youtube_content():
                try:
                    async for chunk in youtube_response.aiter_bytes(chunk_size=65536):
                        yield chunk
                finally:
                    await youtube_response.aclose()
                    await client.aclose()

            return StreamingResponse(
                stream_youtube_content(),
                status_code=status_code,
                media_type=content_type,
                headers=response_headers
            )

        except httpx.HTTPStatusError as e:
            print(f"[PROXY] HTTP error: {e.response.status_code}")
            return JSONResponse({"error": f"YouTube error: {e.response.status_code}"}, status_code=502)
        except httpx.TimeoutException:
            print(f"[PROXY] Timeout streaming from YouTube")
            return JSONResponse({"error": "Timeout streaming from YouTube"}, status_code=504)
        except Exception as e:
            print(f"[PROXY] Error: {e}")
            import traceback
            traceback.print_exc()
            return JSONResponse({"error": str(e)}, status_code=500)

    # MODO DOWNLOAD: Servir archivo local con Range support
    else:
        file_path = os.path.join(MEDIA_DIR, track.get("filename", f"{track_id}.mp3"))
        if not os.path.exists(file_path):
            return JSONResponse({"error": "Archivo no encontrado"}, status_code=404)

        file_size = os.path.getsize(file_path)
        range_header = request.headers.get("range")

        if range_header is None:
            # sin Range → stream completo
            def full():
                with open(file_path, "rb") as f:
                    while True:
                        data = f.read(CHUNK)
                        if not data: break
                        yield data
            return StreamingResponse(full(), media_type="audio/mpeg")

        # con Range
        bytes_range = range_header.replace("bytes=", "").split("-")
        start = int(bytes_range[0]) if bytes_range[0] else 0
        end = int(bytes_range[1]) if len(bytes_range) > 1 and bytes_range[1] else file_size - 1
        start = max(0, start); end = min(end, file_size - 1)
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(end - start + 1),
            "Content-Type": "audio/mpeg",
        }
        return StreamingResponse(ranged_stream(file_path, start, end), status_code=206, headers=headers)

@app.get("/ready/{video_id}")
def check_ready(video_id: str):
    """Verifica si un video está descargado y listo para reproducir"""
    file_path = os.path.join(MEDIA_DIR, f"{video_id}.mp3")
    track = store.get_track(video_id)

    # Verificar si existe el archivo y está en la base de datos
    if os.path.exists(file_path) and track:
        file_size = os.path.getsize(file_path)
        return JSONResponse({
            "ready": True,
            "id": video_id,
            "status": "completed",
            "progress": 100,
            "file_size": file_size
        }, status_code=200)
    else:
        # Verificar si está en proceso de descarga
        partial_file = os.path.join(MEDIA_DIR, f"{video_id}.mp3.part")
        temp_file = os.path.join(MEDIA_DIR, f"{video_id}.temp")

        progress = 0
        status = "not_found"

        # Buscar archivos temporales o parciales
        for temp_path in [partial_file, temp_file]:
            if os.path.exists(temp_path):
                status = "downloading"
                # Estimar progreso basado en tamaño del archivo temporal
                temp_size = os.path.getsize(temp_path)
                if temp_size > 0:
                    # Estimación muy básica - en un caso real necesitarías más información
                    progress = min(50, (temp_size // 1024) // 10)  # Progreso estimado
                break

        # Siempre devolver 200 para que el frontend pueda procesar el estado
        return JSONResponse({
            "ready": False,
            "id": video_id,
            "status": status,
            "progress": progress
        }, status_code=200)

# -------- Rooms REST API --------
@app.get("/api/rooms")
async def api_list_rooms():
    """Lista todas las rooms disponibles (sin exponer el password_hash)"""
    rooms_safe = [
        {
            "id": r.get("id"),
            "name": r.get("name"),
            "created_by": r.get("created_by"),
            "is_public": r.get("is_public", True),
            "requires_password": (not r.get("is_public", True)) and bool(r.get("password_hash")),
            "queue": r.get("queue", []),
            **_room_live_info(r.get("id"), r.get("is_public", True)),
        }
        for r in store.list_rooms()
    ]
    return {"rooms": rooms_safe}

@app.post("/api/rooms")
@app.post("/acceso/api/rooms")  # misma acción bajo /acceso/*, la ruta que protege Cloudflare Access
async def api_create_room(
    request: Request,
    name: str = Body(...),
    user_id: Optional[str] = Body(None),
    is_public: bool = Body(True),
    password: Optional[str] = Body(None)
):
    """Crea una nueva room (pública o privada con contraseña).
    Desde internet exige Cloudflare Access (ver _may_create_room)."""
    if not await _may_create_room(request):
        return JSONResponse(
            {"error": "access_required", "message": "Verifica tu correo para crear salas"},
            status_code=403,
        )
    import uuid
    room_id = str(uuid.uuid4())[:8]

    # Si es privada y tiene contraseña, hashearla
    password_hash = None
    if not is_public and password:
        password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    room = await get_or_create_room(room_id, user_id, is_public, password_hash)
    room.name = name
    # Token secreto del dueño: solo viaja en esta respuesta; en disco guardamos su hash.
    owner_token = secrets.token_urlsafe(24)
    room.owner_token_hash = _hash_owner_token(owner_token)
    await save_room_state(room)

    return {
        "room_id": room_id,
        "name": name,
        "is_public": is_public,
        "requires_password": not is_public and password_hash is not None,
        "owner_token": owner_token,
    }

@app.post("/api/rooms/{room_id}/join")
async def api_join_room(room_id: str, request: Request):
    """Intenta unirse a una room (verifica contraseña si es privada)"""
    import uuid

    # Leer el body como JSON
    try:
        body = await request.json()
        password = body.get("password")
    except:
        password = None

    print(f"[JOIN] room_id={room_id}, password={'***' if password else 'None'}")

    # Obtener la room
    room_data = store.get_room(room_id)
    if not room_data:
        return JSONResponse({"error": "Room no encontrada"}, status_code=404)

    is_public = room_data.get("is_public", True)
    password_hash = room_data.get("password_hash")

    print(f"[JOIN] is_public={is_public}, has_hash={password_hash is not None}")

    # Si es pública, permitir acceso directo
    if is_public:
        session_token = str(uuid.uuid4())
        store.add_room_session(session_token, room_id)
        return {
            "success": True,
            "session_token": session_token,
            "room_id": room_id,
            "is_public": True
        }

    # Si es privada, verificar contraseña
    if not password:
        return JSONResponse({"error": "Contraseña requerida"}, status_code=401)

    if not password_hash:
        return JSONResponse({"error": "Room privada sin contraseña configurada"}, status_code=500)

    # Verificar contraseña con bcrypt
    if not bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8')):
        return JSONResponse({"error": "Contraseña incorrecta"}, status_code=401)

    # Contraseña correcta, generar token de sesión
    session_token = str(uuid.uuid4())
    store.add_room_session(session_token, room_id)

    return {
        "success": True,
        "session_token": session_token,
        "room_id": room_id,
        "is_public": False
    }

@app.get("/api/rooms/{room_id}")
async def api_get_room(room_id: str):
    """Obtiene información de una room"""
    # No crear rooms fantasma desde un simple GET: solo devolver las existentes (o la default).
    if room_id != "default" and not store.get_room(room_id):
        return JSONResponse({"error": "Room no encontrada"}, status_code=404)
    room = await get_or_create_room(room_id)
    return {
        "id": room.id,
        "name": room.name,
        "created_by": room.created_by,
        "is_public": room.is_public,
        "requires_password": not room.is_public and room.password_hash is not None,
        "queue": await room.get_queue_detailed(),
        "state": room.public_state()
    }

@app.get("/api/rooms/{room_id}/queue")
async def api_get_room_queue(room_id: str):
    """Obtiene solo la cola de una room específica"""
    # Un GET no debe crear salas fantasma (antes cualquier id creaba y persistía una sala).
    if room_id != "default" and not store.get_room(room_id):
        return JSONResponse({"error": "Room no encontrada"}, status_code=404)
    room = await get_or_create_room(room_id)
    return await room.get_queue_detailed()

@app.delete("/api/rooms/{room_id}")
async def api_delete_room(room_id: str, owner_token: str = Body("", embed=True)):
    """Elimina una room. Requiere el owner_token que recibió el creador al crearla
    (el user_id no sirve: es público, viaja en la presencia y en /api/rooms)."""
    # No permitir eliminar la room default
    if room_id == "default":
        return JSONResponse({"error": "No se puede eliminar la room por defecto"}, status_code=403)

    room_data = store.get_room(room_id)
    if not room_data:
        return JSONResponse({"error": "Room no encontrada"}, status_code=404)

    stored_hash = room_data.get("owner_token_hash")
    # Salas antiguas sin owner_token_hash: nadie puede borrarlas por API (antes cualquiera podía).
    if not stored_hash or not owner_token or not hmac.compare_digest(_hash_owner_token(owner_token), stored_hash):
        return JSONResponse({"error": "Solo el creador puede eliminar esta room"}, status_code=403)

    # Eliminar la room de memoria y del archivo
    async with rooms_lock:
        if room_id in rooms:
            # Cerrar todas las conexiones WebSocket de esta room
            room = rooms[room_id]
            async def notify_and_close(ws: WebSocket):
                try:
                    await room.send_to(ws, {"type": "room_deleted", "data": {"message": "Esta room ha sido eliminada"}})
                    await asyncio.wait_for(ws.close(code=4404), timeout=3)
                except Exception:
                    pass
            await asyncio.gather(*(notify_and_close(ws) for ws in list(room.connections)))
            del rooms[room_id]

        store.delete_room(room_id)

    return {"success": True, "message": "Room eliminada correctamente"}

@app.get("/", response_class=HTMLResponse)
def index():
    idx = os.path.join(DIST_DIR, "index.html")
    return FileResponse(idx if os.path.isfile(idx) else "index.html", headers={"Cache-Control": "no-store"})

# -------- WebSocket con Rooms --------
def _reject_json_constant(value: str):
    raise ValueError(f"Constante JSON no válida: {value}")


@app.websocket("/ws/{room_id}")
async def ws_room_endpoint(ws: WebSocket, room_id: str):
    await ws.accept()

    # Obtener session_token de query params
    session_token = ws.query_params.get("session_token")

    # Verificar acceso a la room
    room_data = store.get_room(room_id)
    # La ruta legacy /ws debe funcionar también en una instalación sin salas guardadas.
    if room_id == "default" and not room_data:
        await get_or_create_room("default")
        room_data = store.get_room(room_id)
    # Códigos de cierre propios (4xxx): le dicen al cliente que NO reintente la conexión.
    #   4404 = la sala no existe · 4403 = acceso denegado (sala privada sin token válido)
    if not room_data:
        await ws.send_json({"type":"room_not_found","data":{"message":"Room no encontrada"}})
        await ws.close(code=4404)
        return

    is_public = room_data.get("is_public", True)

    print(f"[WS] Intento de conexión a room {room_id}, is_public={is_public}, has_token={session_token is not None}")

    # Si es privada, verificar session_token
    if not is_public:
        if not session_token:
            print(f"[WS] Rechazado: room privada sin token")
            await ws.send_json({"type":"access_denied","data":{"message":"Token de sesión requerido para room privada"}})
            await ws.close(code=4403)
            return

        # Validar al conectar, sin esperar a la limpieza horaria de sesiones.
        session = store.get_room_session(session_token)
        if not session:
            print(f"[WS] Rechazado: token inválido")
            await ws.send_json({"type":"access_denied","data":{"message":"Token de sesión inválido"}})
            await ws.close(code=4403)
            return

        # Verificar que el token sea para esta room
        if session.get("room_id") != room_id:
            print(f"[WS] Rechazado: token para otra room")
            await ws.send_json({"type":"access_denied","data":{"message":"Token no válido para esta room"}})
            await ws.close(code=4403)
            return
        try:
            expired = time.time() - float(session.get("created_at", 0)) > ROOM_SESSION_TTL
        except (TypeError, ValueError):
            expired = True
        if expired:
            await ws.send_json({"type":"access_denied","data":{"message":"Sesión de sala caducada"}})
            await ws.close(code=4403)
            return

    # Una eliminación concurrente no debe recrear la sala al conectar.
    try:
        room = await get_or_create_room(room_id, must_exist=True)
    except KeyError:
        await ws.send_json({"type":"room_not_found","data":{"message":"Room no encontrada"}})
        await ws.close(code=4404)
        return

    # Con sesión iniciada (token) usamos la cuenta: id estable + nombre visible en la sala
    account = accounts.user_from_token(ws.query_params.get("token"))
    member_id = account["id"] if account else (ws.query_params.get("user_id") or f"anon-{id(ws)}")
    async with rooms_lock:
        still_exists = rooms.get(room_id) is room
        if still_exists:
            room.connections.add(ws)
            room.members[ws] = member_id
            if account:
                room.names[member_id] = account["display_name"]
    if not still_exists:
        await ws.send_json({"type":"room_not_found","data":{"message":"Room no encontrada"}})
        await ws.close(code=4404)
        return

    print(f"[WS] Conexión aceptada a room {room_id}")

    try:
        await room_broadcast_presence(room)
        # Enviar estado inicial de la room
        await room.send_to(ws, {"type":"state","data":{
            **room.public_state(),
            "queue": await room.get_queue_detailed(),
            "room_id": room_id,
            "room_name": room.name,
            "host": room.created_by
        }})

        while True:
            packet = await ws.receive()
            if packet["type"] == "websocket.disconnect":
                break
            raw = packet.get("text")
            if raw is None:
                await room.send_to(ws, {"type": "error", "data": {"message": "Se esperaba un mensaje JSON de texto"}})
                continue
            if len(raw) > 65536:
                await ws.close(code=1009)
                break
            try:
                msg = json.loads(raw, parse_constant=_reject_json_constant)
            except (ValueError, TypeError):
                await room.send_to(ws, {"type": "error", "data": {"message": "JSON inválido"}})
                continue
            if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
                await room.send_to(ws, {"type": "error", "data": {"message": "El mensaje debe incluir un tipo"}})
                continue
            t = msg.get("type")
            if t == "player:update_duration":  # Solo log para este comando específico
                print(f"[DEBUG] WebSocket received: type={t}, msg={msg}")
            # print(f"[DEBUG] WebSocket received: type={t}, msg={msg}")  # Comentado para reducir spam

            if t == "queue:add":
                url_or_id = msg.get("urlOrId") or msg.get("id")
                hybrid_mode = msg.get("hybrid", False)  # Nuevo parámetro para modo híbrido
                if not url_or_id:
                    await room.send_to(ws, {"type":"error","data":{"message":"urlOrId requerido"}});
                    continue
                try:
                    if hybrid_mode:
                        # Verificar si el track ya existe para evitar duplicados.
                        rec = store.get_track(url_or_id)
                        if rec:
                            # Enriquecer un registro placeholder si ahora llega metadata real del cliente
                            meta_title = msg.get("title")
                            if meta_title and str(rec.get("title", "")).startswith("YouTube Video"):
                                rec["title"] = meta_title
                                if msg.get("artist"): rec["uploader"] = msg.get("artist")
                                if msg.get("duration"): rec["seconds"] = rec["duration"] = int(msg.get("duration"))
                                if msg.get("thumbnail"): rec["thumbnail"] = msg.get("thumbnail")
                                store.save_track(rec)
                                print(f"[HYBRID] Track {url_or_id} enriquecido: {rec['title']}")
                        else:
                            # Modo híbrido: usar la metadata que el cliente ya conoce (p. ej. desde
                            # la búsqueda); fallback a placeholder solo si no llega nada.
                            title = msg.get("title") or f"YouTube Video {url_or_id}"
                            duration = int(msg.get("duration")) if msg.get("duration") else 180
                            print(f"[HYBRID] Agregando track {url_or_id} en modo híbrido: {title}")
                            rec = {
                                "id": url_or_id,
                                "title": title,
                                "seconds": duration,
                                "duration": duration,  # Sincronizar ambos campos
                                "mode": "hybrid",
                                "timestamp": time.time(),
                                "thumbnail": msg.get("thumbnail") or f"https://i.ytimg.com/vi/{url_or_id}/hqdefault.jpg",
                                "uploader": msg.get("artist") or "YouTube",
                            }
                            store.save_track(rec)
                        await room.send_to(ws, {"type":"ok","data":{"action":"queue:add","id":rec["id"]}})
                    else:
                        # Modo tradicional: procesar con yt-dlp
                        rec = await ensure_track(url_or_id)
                        if rec.get("mode") == "unavailable":
                            await room.send_to(ws, {
                                "type":"warning",
                                "data":{
                                    "message":"Track agregado pero puede no reproducirse debido a restricciones de YouTube",
                                    "track": {"id": rec["id"], "title": rec["title"]},
                                    "action":"queue:add"
                                }
                            })
                        else:
                            await room.send_to(ws, {"type":"ok","data":{"action":"queue:add","id":rec["id"]}})
                    await room_enqueue_track(room, rec["id"])
                    store.log_request(rec["id"], account, room_id)
                except Exception as e:
                    error_msg = str(e)
                    if "Servicio temporalmente no disponible" in error_msg:
                        error_msg = "YouTube está bloqueando las solicitudes. Intenta más tarde."
                    await room.send_to(ws, {"type":"error","data":{"message":error_msg}})

            elif t == "player:play":
                # print(f"[DEBUG] Received player:play command: {msg}")  # Comentado
                at = msg.get("at")
                try:
                    at = None if at is None else float(at)
                    if at is not None and not math.isfinite(at): raise ValueError()
                except (TypeError, ValueError):
                    await room.send_to(ws, {"type": "error", "data": {"message": "Posición inválida"}})
                    continue
                await room_cmd_play(room, at)
                # print(f"[DEBUG] Completed player:play command")  # Comentado
            elif t == "player:pause":
                await room_cmd_pause(room)
            elif t == "player:seek":
                try:
                    at = float(msg.get("at") or 0)
                    if not math.isfinite(at): raise ValueError()
                except (TypeError, ValueError):
                    await room.send_to(ws, {"type": "error", "data": {"message": "Posición inválida"}})
                    continue
                await room_cmd_seek(room, at)
            elif t == "player:next":
                await room_cmd_next(room)
            elif t == "player:update_duration":
                # Comando para que el cliente actualice la duración real detectada
                print(f"[DEBUG] Received player:update_duration command: {msg}")
                try:
                    new_duration = float(msg.get("duration", 0))
                    if not math.isfinite(new_duration): raise ValueError()
                except (TypeError, ValueError):
                    await room.send_to(ws, {"type": "error", "data": {"message": "Duración inválida"}})
                    continue
                print(f"[DEBUG] Parsed duration: {new_duration}s, current server duration: {room.player.duration}s")
                if 0 < new_duration <= 86400 and room.player.current_id:
                    print(f"[DURATION-UPDATE] Client detected real duration: {new_duration}s (was: {room.player.duration}s)")
                    # Solo actualizar si es significativamente diferente y mejor que placeholder
                    if (room.player.duration in [180, 240] or
                        (new_duration not in [180, 240] and abs(room.player.duration - new_duration) > 2)):
                        room.player.duration = new_duration
                        print(f"[DURATION-UPDATE] Server duration updated to {new_duration}s")
                        await room_broadcast_state(room)
                    else:
                        print(f"[DURATION-UPDATE] Duration not updated - not significant difference")
                else:
                    print(f"[DURATION-UPDATE] Command ignored - new_duration: {new_duration}, current_id: {room.player.current_id}")
            elif t == "heartbeat:ping":
                await room.send_to(ws, {"type": "heartbeat:pong", "data": {}})
            elif t == "state:get":
                await room.send_to(ws, {"type":"state","data":{
                    **room.public_state(),
                    "queue": await room.get_queue_detailed(),
                    "room_id": room_id
                }})
            else:
                await room.send_to(ws, {"type": "error", "data": {"message": "Comando desconocido"}})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        # Mensaje malformado u otro error: no dejar al cliente como oyente fantasma.
        print(f"[WS] Conexión cerrada por error en room {room_id}: {e}")
    finally:
        room.remove_connection(ws)
        await room_broadcast_presence(room)

# WebSocket legacy (default room) para compatibilidad con frontend actual
@app.websocket("/ws")
async def ws_endpoint_legacy(ws: WebSocket):
    # Redirigir a room "default"
    await ws_room_endpoint(ws, "default")


# -------- SPA: servir el build del front (Vue) con fallback de rutas ----------
# IMPORTANTE: va DESPUÉS de todas las rutas /api, /audio, /stream, /health, /ws...
# para no eclipsarlas. Sirve los assets del build y devuelve index.html para las
# rutas del SPA (/search, /room/x, /playlist/x) cuando se recargan.
_SPA_CT = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".html": "text/html",
}

@app.get("/{full_path:path}")
async def spa(full_path: str):
    base = os.path.realpath(DIST_DIR)
    target = os.path.realpath(os.path.join(DIST_DIR, full_path))
    # Archivo real del build (assets, favicon, manifest, sw...), con anti path-traversal
    if full_path and target.startswith(base + os.sep) and os.path.isfile(target):
        ext = os.path.splitext(target)[1].lower()
        # /assets lleva el hash en el nombre: nunca cambia. Lo demás se revalida siempre
        # (si no, Cloudflare y el navegador guardan horas un icono o un manifest viejos).
        if full_path == "sw.js":
            cache = "no-store"
        elif full_path.startswith("assets/"):
            cache = "public, max-age=31536000, immutable"
        else:
            cache = "no-cache"
        headers = {"Cache-Control": cache}
        return FileResponse(target, media_type=_SPA_CT.get(ext), headers=headers)
    # Un modulo antiguo no debe recibir index.html como si fuera JavaScript.
    if full_path.startswith("assets/") or full_path in ("sw.js", "manifest.webmanifest"):
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    # Resto de rutas -> index.html del SPA (o el monolito viejo si aún no hay build)
    idx = os.path.join(DIST_DIR, "index.html")
    return FileResponse(idx if os.path.isfile(idx) else "index.html", headers={"Cache-Control": "no-store"})


# -------- Arranque --------
# Permite levantar la app con `python main.py`. En producción usar:
#   uvicorn main:app --host 0.0.0.0 --port $PORT
if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    reload = os.getenv("RELOAD", "false").lower() in ("1", "true", "yes")
    print(f"[STARTUP] Iniciando servidor en http://{host}:{port} (reload={reload})")
    # Con reload se requiere el import string; sin reload pasamos el objeto app
    # directamente para no reimportar el módulo (evita duplicar los logs de arranque).
    uvicorn.run("main:app" if reload else app, host=host, port=port, reload=reload)
