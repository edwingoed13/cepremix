"""Letras: limpieza de títulos, formatos, elección por duración y una sola descarga. Sin red."""

import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CEPREMIX_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import httpx

import align
import lyrics
import store

WORDS = """version: '1.0'
metadata:
  title: Demo
lines:
- text: 'uno: dos'
  start_ms: 1000
  end_ms: 2000
  words:
  - text: 'uno: '
    start_ms: 1000
  - text: dos
    start_ms: 1500
- text: ''
  start_ms: 2000
plain: |
  uno: dos
"""


def row(title="Demo", artist="Ana", duration=100.0, synced="[00:01.00]uno\n[00:03.50]dos", plain="uno\ndos", **extra):
    return {"trackName": title, "artistName": artist, "duration": duration, "syncedLyrics": synced, "plainLyrics": plain, **extra}


class LyricsTests(unittest.TestCase):
    def setUp(self):
        store.init(os.path.join(tempfile.mkdtemp(), "t.db"), tempfile.mkdtemp())
        self.calls = []
        self.rows = [row()]

        async def search(params):
            self.calls.append(params)
            await asyncio.sleep(0.01)
            if isinstance(self.rows, Exception):
                raise self.rows
            return self.rows

        p = patch.object(lyrics, "_search", search)
        p.start()
        self.addCleanup(p.stop)

    def find(self, title="Demo", artist="Ana", duration=100):
        return asyncio.run(lyrics.find(title, artist, duration))

    def test_clean(self):
        for given, expected in (
            (("Yellow (Official Video)", "ColdplayVEVO"), ("Yellow", "Coldplay")),
            (("Coldplay - Yellow [Video Oficial HD]", "Un canal"), ("Yellow", "Coldplay")),
            (("Yellow - Coldplay", "Coldplay"), ("Yellow", "Coldplay")),
            (("De Música Ligera (Remasterizado 2007)", "Soda Stereo"), ("De Música Ligera", "Soda Stereo")),
            (("LUNA", "Feid, ATL Jacob"), ("LUNA", "Feid")),
            (("Algo", "YouTube"), ("Algo", "")),
        ):
            self.assertEqual(lyrics.clean(*given), expected)

    def test_formats(self):
        self.assertEqual(
            lyrics.parse_lrc("[ar:x]\n[00:05.00][01:02.5]coro\n[00:01.10]<00:01.10>hola"),
            [{"t": 1.1, "text": "hola"}, {"t": 5.0, "text": "coro"}, {"t": 62.5, "text": "coro"}],
        )
        self.assertEqual(
            lyrics.parse_words(WORDS),
            [{"t": 1.0, "text": "uno: dos", "words": [[1.0, "uno: "], [1.5, "dos"]]}, {"t": 2.0, "text": ""}],
        )
        broken = row(hasWordSync=True, lyricsfile="lines:\n- text: |\n    raro")
        self.assertEqual(lyrics.pick_versions([broken])[0]["synced"][0]["text"], "uno")

    def test_times_only_when_duration_matches(self):
        self.rows = [row(duration=100), row(duration=140, synced="[00:09.00]en vivo")]
        self.assertEqual(self.find(duration=102)["lines"][0]["t"], 1.0)
        self.assertEqual(self.find(duration=139)["lines"][0]["text"], "en vivo")
        near = self.find(duration=110)  # otra edición parecida: vale más que nada
        self.assertEqual((near["kind"], near["lines"][0]["t"]), ("synced", 1.0))
        other = self.find(duration=300)
        self.assertEqual((other["kind"], other["lines"]), ("plain", [{"text": "uno"}, {"text": "dos"}]))
        self.assertEqual(len(self.calls), 1)

    def test_align_uses_the_known_text(self):
        lines = ["Uno dos tres cuatro", "", "Cinco seis siete ocho", "Nueve diez once doce", "Uno dos tres cuatro"]
        said = "uno dos tres cuatro sinco seis ziete ocho uno dos tres cuatro".split()
        at = [10, 10.3, 10.6, 11, 20, 20.3, 20.6, 21, 40, 40.3, 40.6, 41]
        times = align.match(lines, list(zip(said, at)))
        self.assertAlmostEqual(times[0], 10 + align.EARLY)
        self.assertAlmostEqual(times[2], 20 + align.EARLY)
        self.assertAlmostEqual(times[4], 40 + align.EARLY)  # el estribillo repetido, en su segunda vez
        self.assertTrue(times[2] < times[3] < times[4])     # la que no se entendió, entre sus vecinas
        self.assertEqual(times, sorted(times))
        self.assertIsNone(align.match(lines, [("nada", 1.0), ("que", 2.0), ("ver", 3.0)]))
        self.assertIsNone(align.match(["", "♪"], [("uno", 1.0)]))

    def listen(self, run, times=3, video="abcdefghijk", path="x.m4a"):
        self.rows = [row(synced=None)]

        async def go():
            out = []
            for _ in range(times):
                out.append(await lyrics.find("Demo", "Ana", 100, video))
                await asyncio.sleep(0.05)
            return out

        lyrics._align_paused_until = 0.0
        with patch.object(align, "available", return_value=True), patch.object(align, "run", side_effect=run) as spy, \
                patch.object(lyrics, "audio_file", lambda _v: path), patch.object(lyrics, "_listening", asyncio.Semaphore(1)):
            return asyncio.run(go()), spy

    def test_listens_once_and_saves_it(self):
        out, spy = self.listen(lambda path, lines: [1.5, 4.0])
        self.assertEqual((out[0]["kind"], out[0]["aligning"]), ("plain", True))
        self.assertEqual(out[2], {"kind": "synced", "lines": [{"t": 1.5, "text": "uno"}, {"t": 4.0, "text": "dos"}]})
        self.assertEqual(spy.call_count, 1)
        # los tiempos son de ese video, no de otros
        self.assertEqual(self.find()["kind"], "plain")

    def test_listening_that_fails(self):
        out, spy = self.listen(lambda path, lines: None)  # no se entiende: se recuerda
        self.assertEqual((out[2]["kind"], "aligning" in out[2], spy.call_count), ("plain", False, 1))
        store.init(os.path.join(tempfile.mkdtemp(), "t.db"), tempfile.mkdtemp())
        out, spy = self.listen(RuntimeError("sin modelo"))  # falla el servidor: se reintenta luego
        self.assertEqual((out[2]["kind"], "aligning" in out[2], spy.call_count), ("plain", False, 1))
        out, spy = self.listen(lambda path, lines: [1.0, 2.0])
        self.assertEqual(out[2]["kind"], "synced")
        store.init(os.path.join(tempfile.mkdtemp(), "t.db"), tempfile.mkdtemp())
        out, spy = self.listen(None, path=None)  # el audio aún no está en disco
        self.assertEqual((out[2]["aligning"], spy.call_count), (True, 0))

    def test_rejects_other_songs(self):
        self.rows = [row(title="Demo de otra cosa muy distinta"), row(artist="Luis")]
        self.assertEqual(self.find()["kind"], "none")

    def test_missing_is_remembered_and_retried_later(self):
        self.rows = []
        self.find(), self.find()
        self.assertEqual(len(self.calls), 2)  # dos formas de buscar, una sola vez
        with patch.object(lyrics.time, "time", return_value=lyrics.time.time() + 15 * 86400):
            self.rows = [row()]
            self.assertEqual(self.find()["kind"], "synced")

    def test_whole_room_downloads_once(self):
        async def room():
            return await asyncio.gather(*(lyrics.find("Demo", "Ana", 100) for _ in range(30)))

        self.assertEqual({r["kind"] for r in asyncio.run(room())}, {"synced"})
        self.assertEqual(len(self.calls), 1)

    def test_network_errors_are_not_stored(self):
        self.rows = httpx.ConnectError("x")
        with self.assertRaises(httpx.HTTPError):
            self.find()
        self.rows = [row()]
        self.assertEqual(self.find()["kind"], "synced")


if __name__ == "__main__":
    unittest.main()
