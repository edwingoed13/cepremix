"""Audio: archivo normal para iPhone, nada a medias, reanudar cortes y turnos de los trabajos pesados. Sin red."""

import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["CEPREMIX_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import av
import httpx
import numpy as np
from starlette.requests import Request

import main
from turns import Turns

ID = "abcdefghijk"


def fragmented(path, seconds=20):
    with av.open(path, "w", format="mp4", options={"movflags": "+frag_keyframe+empty_moov", "frag_duration": "2000000"}) as out:
        stream = out.add_stream("aac", rate=44100)
        for i in range(seconds * 44100 // 1024):
            tone = np.sin(np.arange(i * 1024, (i + 1) * 1024) * 0.05).astype(np.float32) * 0.3
            frame = av.AudioFrame.from_ndarray(np.stack([tone, tone]), format="fltp", layout="stereo")
            frame.sample_rate, frame.pts = 44100, i * 1024
            out.mux(stream.encode(frame))
        out.mux(stream.encode())


class AudioTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.source = os.path.join(self.dir, "source.m4a")
        fragmented(self.source)
        with open(self.source, "rb") as f:
            self.data = f.read()
        self.cache = tempfile.mkdtemp()
        self.requests = []
        self.reply = self.whole
        real = httpx.AsyncClient

        def client(**options):
            return real(transport=httpx.MockTransport(lambda r: self.reply(r)), **options)

        async def source(_id):
            return {"stream_url": "http://youtube/x", "headers": {}, "ext": "m4a", "content_type": "audio/mp4"}

        for p in (patch.object(main, "AUDIO_CACHE_DIR", self.cache), patch.object(httpx, "AsyncClient", client),
                  patch.object(main, "_get_audio_source", source), patch.object(main, "_download_sem", asyncio.Semaphore(2))):
            p.start()
            self.addCleanup(p.stop)

    def part(self, request, body=None):
        start, end = (int(n) for n in request.headers["range"][6:].split("-"))
        end = min(end, len(self.data) - 1)
        self.requests.append(start)
        headers = {"content-range": f"bytes {start}-{end}/{len(self.data)}", "content-length": str(end - start + 1), "content-type": "audio/mp4"}
        return httpx.Response(206, headers=headers, stream=body(start, end) if body else httpx.ByteStream(self.data[start:end + 1]))

    def whole(self, request):
        return self.part(request)

    async def get(self):
        response = await main.audio_proxy(Request({"type": "http", "method": "GET", "headers": [(b"range", b"bytes=0-")]}), ID)
        return response, b"".join([chunk async for chunk in response.body_iterator])

    async def test_first_play_is_already_a_plain_file(self):
        self.assertIn(b"moof", self.data)
        response, body = await self.get()
        self.assertEqual(response.status_code, 206)
        self.assertNotIn(b"moof", body)
        path = main._cached_audio_file(ID)
        with av.open(path) as audio:
            self.assertAlmostEqual(audio.duration / av.time_base, 20, delta=0.3)
        self.assertEqual((await self.get())[1], body)
        self.assertEqual(os.listdir(self.cache), [ID + ".m4a"])

    async def test_never_keeps_half_a_song(self):
        half = len(self.data) // 2

        def cut(request):
            start = int(request.headers["range"][6:].split("-")[0])
            size = 0 if start else half
            return httpx.Response(206, headers={"content-range": f"bytes {start}-{start + size}/{len(self.data)}"}, content=self.data[start:start + size])

        self.reply = cut
        main._ensure_audio_download(ID)
        await asyncio.wait(set(main._downloads.values()))
        self.assertEqual(os.listdir(self.cache), [])

    async def test_resumes_when_youtube_cuts(self):
        half = len(self.data) // 2

        class Cut(httpx.AsyncByteStream):
            def __init__(self, data):
                self.data = data

            async def __aiter__(self):
                yield self.data
                raise httpx.ReadError("corte")

        self.reply = lambda r: self.part(r, (lambda a, b: Cut(self.data[a:a + half])) if not self.requests else None)
        with patch.object(main, "_ensure_audio_download"):  # como un mix largo: directo de YouTube
            _, body = await self.get()
        self.assertEqual(body, self.data)
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(0 < self.requests[1] <= half)  # sigue donde quedó, no desde el principio

    async def test_turns(self):
        turns, order, held = Turns(), [], [True]

        async def job(key):
            await turns.wait(key, lambda: held[0])
            self.assertTrue(turns.busy())
            order.append(key)
            await asyncio.sleep(0.01)
            turns.done(key)

        jobs = []
        for key, now in (("siguiente", False), ("anterior", True), ("suena", True)):
            turns.ask(key, now)
            jobs.append(asyncio.create_task(job(key)))
            await asyncio.sleep(0.02)
        self.assertEqual(order, [])
        held[0] = False
        await asyncio.gather(*jobs)
        self.assertEqual(order, ["suena", "anterior", "siguiente"])
        self.assertFalse(turns.busy())


if __name__ == "__main__":
    unittest.main()
