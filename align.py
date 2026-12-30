"""Pone tiempos a una letra que no los trae, escuchando la canción.

Un reconocedor de voz local (Whisper, paquete faster-whisper; el audio no sale del servidor) da
palabras con su segundo y se emparejan con la letra conocida. Lo que oye mal no importa: el texto
siempre es el de la letra, de aquí solo salen los tiempos.

Se ejecuta como proceso aparte (`python align.py cancion.m4a`, líneas en JSON por la entrada): así
no frena al servidor y la memoria del modelo se libera al terminar. Responde los segundos de cada
línea, o null si reconoció demasiado poco como para fiarse.
"""
import importlib.util
import json
import os
import re
import statistics
import subprocess
import sys
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

MODEL = os.getenv("LYRICS_MODEL", "base")  # "small" acierta algo más y tarda unas 4 veces más
MODEL_DIR = os.getenv("LYRICS_MODEL_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "media", "models")
MIN_LINES = 0.7     # fracción de líneas reconocidas para dar el resultado por bueno
WORD_SECONDS = 0.33
SKIP = 0.35         # coste de saltarse una palabra al emparejar
EARLY = 0.35        # Whisper marca el inicio un poco antes de que se cante (medido: 0.4-0.5 s)

Heard = List[Tuple[str, float]]


def available() -> bool:
    enabled = os.getenv("LYRICS_ALIGN", "on").strip().lower() not in ("off", "0", "false", "no")
    return enabled and importlib.util.find_spec("faster_whisper") is not None


def tokens(text: str) -> List[str]:
    plain = unicodedata.normalize("NFKD", text.casefold())
    return re.findall(r"\w+", "".join(ch for ch in plain if not unicodedata.combining(ch)))


def _likeness(a: str, b: str) -> float:
    if a == b:
        return 2.0 if len(a) > 2 else 1.2
    return 1.2 if min(len(a), len(b)) > 2 and SequenceMatcher(None, a, b).ratio() >= 0.7 else -1.0


def _pair(words: List[str], heard: Heard) -> Dict[int, float]:
    """Mejor emparejamiento en orden (programación dinámica): índice de palabra -> segundo."""
    n, m = len(words), len(heard)
    score = [[0.0] * (m + 1) for _ in range(n + 1)]
    known: Dict[Tuple[str, str], float] = {}
    for a in range(1, n + 1):
        score[a][0] = -SKIP * a
    for b in range(1, m + 1):
        score[0][b] = -SKIP * b
    for a in range(1, n + 1):
        for b in range(1, m + 1):
            key = (words[a - 1], heard[b - 1][0])
            if key not in known:
                known[key] = _likeness(*key)
            score[a][b] = max(score[a - 1][b - 1] + known[key], score[a - 1][b] - SKIP, score[a][b - 1] - SKIP)
    pairs: Dict[int, float] = {}
    a, b = n, m
    while a and b:
        like = known[(words[a - 1], heard[b - 1][0])]
        if abs(score[a][b] - score[a - 1][b - 1] - like) < 1e-9:
            if like > 0:
                pairs[a - 1] = heard[b - 1][1]
            a, b = a - 1, b - 1
        elif abs(score[a][b] - score[a - 1][b] + SKIP) < 1e-9:
            a -= 1
        else:
            b -= 1
    return pairs


def match(lines: List[str], heard: Heard) -> Optional[List[float]]:
    """Segundo en que empieza cada línea, o None si no hay bastante coincidencia."""
    split = [tokens(line) for line in lines]
    total = sum(1 for words in split if words)
    if not total or not heard:
        return None
    pairs = _pair([word for words in split for word in words], heard)

    # Inicio de cada línea reconocida, descartando palabras sueltas emparejadas lejos de las demás
    starts: Dict[int, float] = {}
    first = 0
    for i, words in enumerate(split):
        guesses = [(k, pairs[first + k] - k * WORD_SECONDS) for k in range(len(words)) if first + k in pairs]
        first += len(words)
        if not guesses:
            continue
        middle = statistics.median(g for _, g in guesses)
        near = [(k, g) for k, g in guesses if abs(g - middle) <= 3]
        if near and (len(near) > 1 or len(words) <= 2):
            starts[i] = near[0][1]
    if len(starts) / total < MIN_LINES:
        return None

    # Las demás: repartidas entre sus vecinas; si sobra tiempo (un solo), pegadas a la siguiente
    length = [max(1.2, len(words) * WORD_SECONDS) for words in split]
    known = sorted(starts)
    out: List[float] = []
    for i in range(len(lines)):
        if i in starts:
            out.append(starts[i])
            continue
        before = max((k for k in known if k < i), default=None)
        after = min((k for k in known if k > i), default=None)
        if after is None:
            out.append(starts[before] + sum(length[before:i]))  # type: ignore[index]
        elif before is None:
            out.append(starts[after] - sum(length[i:after]))
        else:
            room = starts[after] - starts[before]
            need = sum(length[before:after])
            if room <= need * 1.6:
                out.append(starts[before] + room * sum(length[before:i]) / need)
            else:
                out.append(starts[after] - sum(length[i:after]))
    # En orden y sin negativos
    last = 0.0
    for i, t in enumerate(out):
        last = max(last, t + EARLY, 0.0)
        out[i] = round(last, 2)
    return out


def hear(path: str) -> Heard:
    import av
    import numpy as np
    from faster_whisper import WhisperModel

    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    parts = []
    with av.open(path) as audio:
        for frame in audio.decode(audio=0):
            parts += [out.to_ndarray().reshape(-1) for out in resampler.resample(frame)]
    os.makedirs(MODEL_DIR, exist_ok=True)
    threads = max(1, min(4, (os.cpu_count() or 2) // 2))
    model = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=threads, download_root=MODEL_DIR)
    segments, _ = model.transcribe(
        np.concatenate(parts).astype(np.float32), beam_size=2, word_timestamps=True,
        temperature=(0.0, 0.4),            # un solo reintento en los trozos difíciles
        condition_on_previous_text=False,  # que un error no se arrastre
        language_detection_segments=4,     # la introducción suele ser instrumental
    )
    return [(token, float(word.start)) for s in segments for word in (s.words or []) for token in tokens(word.word)]


def run(path: str, lines: List[str], timeout: int = 900) -> Optional[List[float]]:
    """Lanza el proceso aparte con prioridad baja. Lanza excepción si no pudo escuchar."""
    flags = 0
    if os.name == "nt":
        flags = subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW
    done = subprocess.run(
        [sys.executable, os.path.abspath(__file__), path], input=json.dumps(lines), encoding="utf-8",
        capture_output=True, timeout=timeout, creationflags=flags,
    )
    if done.returncode:
        raise RuntimeError((done.stderr or "").strip()[-300:])
    return json.loads(done.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    if hasattr(os, "nice"):
        os.nice(10)
    print(json.dumps(match(json.load(sys.stdin), hear(sys.argv[1]))))
