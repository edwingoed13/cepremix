"""Videos cortos de fondo, como los "Canvas" de Spotify: 18 s con escenas del videoclip, mudos y en bucle.

No son GIF: son MP4 (AV1 o H.264), que pesan unas diez veces menos y los mueve el chip de video del
teléfono. Se sacan una sola vez por canción y se guardan en media/canvas (1 o 2 MB). Solo
se conserva ese trozo: el videoclip se baja a un archivo temporal y se borra al terminar.

GET /canvas/{id} -> 200 video | 202 preparándose | 404 esta canción no tiene videoclip
Se prepara solo el formato que piden: el otro, cuando alguien lo necesite.
GET /canvas/{id}?solo=1 -> lo deja preparándose sin descargarlo (204 si ya está)

El trabajo corre en otro proceso con prioridad baja (`python canvas.py --id=ID carpeta formato`), de uno
en uno y nunca a la vez que se escucha una letra: ambos piden mucha CPU y memoria. CANVAS=off lo desactiva.
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import subprocess
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from fastapi.responses import FileResponse, Response

from turns import Turns

router = APIRouter(tags=["canvas"])

SCENES = 6  # escenas de distintas partes del videoclip
SCENE = 3  # segundos de cada una
SHRINK = 4  # las muestras se miran a un cuarto de tamaño: mucha menos memoria
SAMPLES = 12  # momentos que se miran para elegirlas
FADE = 10  # fotogramas que se funden entre escenas, y del final al principio
WIDTH, HEIGHT = 608, 1080  # vertical, como la pantalla del celular
VERSION = "v3"  # al cambiar la calidad se sube, aquí y en canvas.ts: los anteriores se rehacen
# AV1 pesa cerca de la mitad y lo leen Chrome, Android, Edge y Firefox. H.264, para el resto (iPhone).
FORMATS = {
    "av1": ("libsvtav1", {"preset": "6", "crf": "38", "svtav1-params": "tune=0:lp=2:film-grain=0:mbr=800"}),
    "h264": ("libx264", {"preset": "medium", "crf": "28", "maxrate": "750k", "bufsize": "3000k", "profile": "high", "tune": "film"}),
}
NO_VIDEO = 3  # código de salida: la canción no tiene videoclip

DIR = os.path.join("media", "canvas")
MAX_BYTES = int(os.getenv("CANVAS_CACHE_MAX_MB", "5000")) * 1024 * 1024
ENABLED = os.getenv("CANVAS", "on").strip().lower() not in ("off", "0", "false", "no")
NONE = "novideo"  # marca de que la canción no tiene videoclip
NONE_TTL = 7 * 86400  # por si más adelante sale el videoclip o la búsqueda no lo encontró
RETRY = 3600  # tras un fallo de red o de YouTube
MAX_WAITING = 6
TIMEOUT = 180
CHUNK = 2 * 1024 * 1024
PARALLEL = 4  # trozos a la vez
MAX_SOURCE = 80 * 1024 * 1024  # si pesa más, se usa la calidad siguiente
# protocol=https: las versiones m3u8 (como la "premium" de 1080p) no se pueden bajar de golpe y tardan minutos
SOURCE = (
    f"bestvideo[protocol=https][ext=mp4][dynamic_range=?SDR][height<=1080][height>=340][filesize<{MAX_SOURCE}]"
    "/bestvideo[protocol=https][height<=1080]/bestvideo[height<=1080]"
)
LIGHT = "bestvideo[protocol=https][vcodec^=avc1][height<=480]/bestvideo[protocol=https][height<=480]"  # segundo intento
_ID_RE = re.compile(r"^[\w-]{11}$")


# ------------------------------------------------------------------ elegir el videoclip
def _words(text: str) -> List[str]:
    text = unicodedata.normalize("NFD", text.casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))


def same_song(title: str, artist: str, other_title: str, other_artist: str) -> bool:
    """El video es de esa canción: están todas las palabras del título y el artista principal."""
    core = _words(re.sub(r"[(\[].*?[)\]]", " ", title)) or _words(title)
    other = _words(other_title)
    main = _words(re.split(r",|&| y | feat| ft", artist)[0])
    who = set(_words(other_artist)) | set(other)
    versions = {"live", "vivo", "cover", "karaoke", "remix", "acustico", "acoustic", "lyric", "lyrics", "letra"}
    if (versions & set(other)) - set(_words(title)):
        return False  # es otra versión, o solo la letra escrita
    return bool(core and main) and set(core) <= set(other) and set(main) <= who


def find_video(video_id: str) -> Optional[str]:
    """Id del videoclip oficial. Las canciones de YouTube Music suelen ser la carátula fija."""
    from ytmusicapi import YTMusic

    yt = YTMusic(language="en", location="PE")
    song = next(iter(yt.get_watch_playlist(video_id, limit=1).get("tracks") or []), None)
    if not song:
        return None
    if song.get("videoType") == "MUSIC_VIDEO_TYPE_OMV":
        return video_id
    title = song.get("title") or ""
    artist = ", ".join(a["name"] for a in song.get("artists") or [] if a.get("name"))
    # YouTube no responde siempre lo mismo: con el artista delante acierta más, y se prueba de dos formas
    for query in (f"{artist} {title}", f"{artist} - {title} (Video Oficial)"):
        for video in yt.search(query, filter="videos", limit=10):
            names = " ".join(a.get("name") or "" for a in video.get("artists") or [])
            if video.get("videoType") == "MUSIC_VIDEO_TYPE_OMV" and same_song(title, artist, video.get("title") or "", names):
                return video.get("videoId")
    return None


def stream_url(video_id: str, cookies: Optional[str], source: str = SOURCE) -> Dict[str, Any]:
    import yt_dlp

    options: Dict[str, Any] = {
        "format": source,
        "quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True,
        "js_runtimes": {"deno": {}, "node": {}},
    }
    if cookies:
        options["cookiefile"] = cookies
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    wait = float(info.get("available_at") or 0) - time.time()  # YouTube responde 403 antes de esa hora
    if 0 < wait < 30:
        time.sleep(wait + 0.3)
    return info


def download(url: str, headers: Dict[str, str], size: int, out: str) -> None:
    """Por trozos: YouTube frena las descargas de una sola pieza."""
    import httpx

    with httpx.Client(timeout=30, follow_redirects=True) as client, ThreadPoolExecutor(PARALLEL) as pool, open(out, "wb") as f:

        def get(start: int) -> bytes:
            end = min(start + CHUNK, size) - 1
            part = client.get(url, headers={**headers, "Range": f"bytes={start}-{end}"})
            part.raise_for_status()
            if len(part.content) != end - start + 1:
                raise RuntimeError("descarga cortada")
            return part.content

        for data in pool.map(get, range(0, size, CHUNK)):
            f.write(data)


# ------------------------------------------------------------------ recortar y codificar
def make_clip(url: str, headers: Dict[str, str], outs: Dict[str, str]) -> bool:
    """Guarda el bucle en cada formato de `outs`. False si la imagen no se mueve (carátula fija)."""
    import av
    import numpy as np

    http = {"headers": "".join(f"{k}: {v}\r\n" for k, v in headers.items()), "multiple_requests": "1"} if url.startswith("http") else {}
    with av.open(url, options=http, timeout=30) as source:
        stream = source.streams.video[0]
        stream.codec_context.thread_count = 2
        length = float(source.duration or 0) / av.time_base
        if length < SCENES * (SCENE + 1) * 1.5:
            return False

        def frame_at(second: float) -> Any:
            source.seek(int(second / stream.time_base), stream=stream)
            return next(source.decode(stream))

        # Muestras repartidas por todo el video: para quitar bandas negras y elegir las mejores escenas
        looks: List[Any] = []
        small_w, small_h = stream.codec_context.width // SHRINK, stream.codec_context.height // SHRINK
        for part in np.linspace(0.12, 0.85, SAMPLES):
            frame = frame_at(length * float(part))
            if not looks or frame.time - looks[-1][0] > SCENE + 1:
                looks.append((frame.time, frame.reformat(small_w, small_h, "rgb24").to_ndarray().astype(np.int16)))
        if len(looks) < SCENES:
            return False
        images = np.stack([image for _, image in looks])
        if np.abs(images[1:] - images[:-1]).mean() < 4:
            return False
        lit = images.max(axis=(0, 3)) > 40
        rows, cols = np.where(lit.mean(axis=1) > 0.1)[0], np.where(lit.mean(axis=0) > 0.1)[0]
        if not len(rows) or not len(cols):
            return False
        # De vuelta al tamaño real; si hay banda, un poco más adentro para que no asome
        top, left = (int(edge[0]) and (int(edge[0]) + 1) * SHRINK for edge in (rows, cols))
        height = (int(rows[-1]) + (int(rows[-1]) == small_h - 1)) * SHRINK - top
        width = (int(cols[-1]) + (int(cols[-1]) == small_w - 1)) * SHRINK - left
        crop_w = min(width, int(height * WIDTH / HEIGHT)) // 2 * 2
        crop_h = min(height, int(crop_w * HEIGHT / WIDTH)) // 2 * 2
        left, top = left + (width - crop_w) // 2, top + (height - crop_h) // 2

        def appeal(image: Any) -> float:
            light = image.mean()
            return min(light, 110.0) + (image.max(axis=2) - image.min(axis=2)).mean() * 0.6

        best = sorted(looks, key=lambda look: appeal(look[1]), reverse=True)[:SCENES]
        starts = sorted(time_ for time_, _ in best)  # en el orden del videoclip

        rate = float(stream.average_rate or 25)
        step = 2 if rate > 31 else 1  # a 50-60 fps, la mitad: pesa menos y no se nota
        fps = max(1, round(rate / step))
        each = round(SCENE * fps)
        shaper = av.video.reformatter.VideoReformatter()

        def scene(start: float) -> Any:
            """`each` + FADE fotogramas recortados desde ese segundo."""
            source.seek(int(start / stream.time_base), stream=stream)
            count = 0
            for i, frame in enumerate(source.decode(stream)):
                if i % step:
                    continue
                part = frame.to_ndarray(format="rgb24")[top:top + crop_h, left:left + crop_w]
                small = av.VideoFrame.from_ndarray(np.ascontiguousarray(part), format="rgb24")
                yield shaper.reformat(small, width=WIDTH, height=HEIGHT, format="rgb24", interpolation="AREA").to_ndarray()
                count += 1
                if count == each + FADE:
                    return

        targets = []
        try:
            for name, out in outs.items():
                target = av.open(out, "w", format="mp4", options={"movflags": "+faststart"})
                encoder, options = FORMATS[name]
                video = target.add_stream(encoder, rate=fps)
                targets.append((target, video))
                codec = video.codec_context
                codec.width, codec.height, codec.pix_fmt = WIDTH, HEIGHT, "yuv420p"
                codec.colorspace = codec.color_primaries = codec.color_trc = 1  # BT.709: sin esto cambian los tonos
                codec.color_range = 1
                codec.thread_count = 2
                codec.gop_size = fps * 10  # solo se ve de corrido: pocos fotogramas completos, pesa menos
                codec.options = options

            def emit(pixels: Any) -> None:
                for target, video in targets:
                    frame = av.VideoFrame.from_ndarray(pixels.astype(np.uint8), format="rgb24")
                    target.mux(video.encode(frame.reformat(format="yuv420p", dst_colorspace="ITU709")))

            def blend(old: Any, new: Any, i: int) -> Any:
                mix = (i + 1) / (FADE + 1)
                return old * (1 - mix) + new * mix

            first: List[Any] = []  # el principio, para fundirlo con el final y que el bucle no salte
            tail: List[Any] = []  # el final de cada escena, para fundirlo con la siguiente
            for start in starts:
                ending: List[Any] = []
                count = 0
                for count, pixels in enumerate(scene(start), 1):
                    if count > each:
                        ending.append(pixels)
                    elif count > FADE:
                        emit(pixels)
                    elif tail:
                        emit(blend(tail[count - 1], pixels, count - 1))
                    else:
                        first.append(pixels)
                if count < each + FADE:
                    return False
                tail = ending
            for i in range(FADE):
                emit(blend(tail[i], first[i], i))
            for target, video in targets:
                target.mux(video.encode())
        finally:
            for target, _ in targets:
                target.close()
        return True


# ------------------------------------------------------------------ servidor
_jobs: Dict[Any, "asyncio.Task[None]"] = {}  # (id, formato)
_failed: Dict[str, float] = {}
_turns = Turns()
hold = lambda: False  # la pone main.py: cierto mientras se escucha una letra
cookies_file = lambda: None  # la pone main.py


def available() -> bool:
    return ENABLED and all(importlib.util.find_spec(name) for name in ("av", "numpy", "yt_dlp", "ytmusicapi"))


def _path(video_id: str, ext: str = f"{VERSION}.h264.mp4") -> str:
    return os.path.join(DIR, f"{video_id}.{ext}")


def _fresh(path: str, ttl: float) -> bool:
    return os.path.exists(path) and time.time() - os.path.getmtime(path) < ttl


def _run(video_id: str, name: str) -> int:
    flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    env = {**os.environ, "CANVAS_COOKIES": cookies_file() or "", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run(
        # "--id=": un id puede empezar por guion
        [sys.executable, os.path.abspath(__file__), f"--id={video_id}", DIR, name],
        capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT, creationflags=flags, env=env,
    )
    if done.returncode not in (0, NO_VIDEO):
        raise RuntimeError((done.stderr or "").strip()[-200:])
    return done.returncode


def _trim() -> None:
    """Borra los de versiones anteriores y, si se pasa del límite, los que llevan más tiempo sin verse."""
    for name in os.listdir(DIR):
        path = os.path.join(DIR, name)
        old = name.endswith(".none") or name.endswith(".mp4") and f".{VERSION}." not in name
        lost = name.endswith(".part") and not _fresh(path, RETRY)  # el servidor se apagó a medias
        if old or lost:
            os.remove(path)
    files = [(os.path.getmtime(p), os.path.getsize(p), p) for p in (os.path.join(DIR, n) for n in os.listdir(DIR)) if p.endswith(".mp4")]
    total = sum(size for _, size, _ in files)
    for _, size, path in sorted(files):
        if total <= MAX_BYTES:
            break
        os.remove(path)
        total -= size


async def _make(video_id: str, name: str) -> None:
    key = (video_id, name)
    try:
        await _turns.wait(key, lambda: hold())
        code = await asyncio.to_thread(_run, video_id, name)
        if code == NO_VIDEO:
            with open(_path(video_id, NONE), "w"):
                pass
        else:
            _trim()
        print(f"[CANVAS] {video_id} {'listo' if code == 0 else 'no tiene videoclip'}")
    except Exception as e:
        if len(_failed) > 500:
            _failed.clear()
        _failed[video_id] = time.time()
        print(f"[CANVAS] {video_id} falló: {str(e)[-200:]}")
    finally:
        _turns.done(key)
        _jobs.pop(key, None)


@router.get("/canvas/{video_id}")
async def get_canvas(video_id: str, f: str = "h264", solo: bool = False):
    none = Response(status_code=404, headers={"Cache-Control": "no-store"})
    if not _ID_RE.match(video_id) or f not in FORMATS or not available():
        return none
    path = _path(video_id, f"{VERSION}.{f}.mp4")
    if os.path.exists(path):
        if solo:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        os.utime(path)
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "public, max-age=604800"})
    if _fresh(_path(video_id, NONE), NONE_TTL) or time.time() - _failed.get(video_id, 0) < RETRY:
        return none
    key = (video_id, f)
    if key not in _jobs:
        if len(_jobs) >= MAX_WAITING:
            return Response(status_code=503, headers={"Cache-Control": "no-store"})
        os.makedirs(DIR, exist_ok=True)
        _jobs[key] = asyncio.create_task(_make(video_id, f))
    _turns.ask(key, now=not solo)
    return Response(status_code=202, headers={"Cache-Control": "no-store"})


def main(video_id: str, folder: str, name: str) -> int:
    Thread(target=importlib.import_module, args=("yt_dlp",), daemon=True).start()  # se carga mientras se busca
    clip = find_video(video_id)
    if not clip:
        return NO_VIDEO
    try:
        return build(clip, video_id, folder, name, SOURCE)
    except Exception as e:
        print(f"segundo intento, más ligero: {e}", file=sys.stderr)
        return build(clip, video_id, folder, name, LIGHT)


def build(clip: str, video_id: str, folder: str, name: str, quality: str) -> int:
    info = stream_url(clip, os.getenv("CANVAS_COOKIES"), quality)
    out = os.path.join(folder, f"{video_id}.{VERSION}.{name}.mp4")
    part, full = out + ".part", out + ".full.part"
    source, headers, size = info["url"], info.get("http_headers") or {}, info.get("filesize") or 0
    try:
        if 0 < size <= MAX_SOURCE:
            download(source, headers, size, full)
            source, headers = full, {}
        if not make_clip(source, headers, {name: part}):
            return NO_VIDEO
        os.replace(part, out)
        return 0
    finally:
        for path in (part, full):
            if os.path.exists(path):
                os.remove(path)


if __name__ == "__main__":
    if hasattr(os, "nice"):
        os.nice(10)
    sys.exit(main(sys.argv[1].removeprefix("--id="), sys.argv[2], sys.argv[3]))
