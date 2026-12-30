"""Videos de fondo: elección del videoclip, recorte en bucle y respuestas de la ruta. Sin red."""

import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import av
import numpy as np

import canvas


def sample(path: str, moving: bool) -> None:
    """60 s de 320×240 con bandas negras arriba y abajo."""
    with av.open(path, "w") as out:
        stream = out.add_stream("libx264", rate=10)
        size = stream.codec_context
        size.width, size.height, size.pix_fmt, size.gop_size = 320, 240, "yuv420p", 10
        for i in range(600):
            image = np.zeros((240, 320, 3), np.uint8)
            image[40:200] = (200, 60, 60)
            if moving:
                x = i * 7 % 260
                image[60:180, x:x + 60] = (40, 220, 240)
            out.mux(stream.encode(av.VideoFrame.from_ndarray(image, format="rgb24")))
        out.mux(stream.encode())


class Matching(unittest.TestCase):
    def test_same_song(self):
        same = canvas.same_song
        self.assertTrue(same("Un día sin ti (Spending My Time)", "Roxette", "Roxette - Un Dia Sin Ti (Official Video)", "Roxette"))
        self.assertTrue(same("Me Enamore", "Benja Torres, Rochy", "Me Enamore", "Benja Torres Rochy Ameneiro"))
        self.assertFalse(same("No Debiste Volver", "Eddy Lover", "Perdóname", "Eddy Lover"))
        self.assertFalse(same("Tú me dejaste de querer", "Afónica Naranjo", "Tú Me Dejaste De Querer", "C. Tangana"))
        self.assertFalse(same("Numb", "Linkin Park", "Numb (Live in Texas)", "Linkin Park"))
        self.assertTrue(same("Numb (Live in Texas)", "Linkin Park", "Numb (Live in Texas)", "Linkin Park"))
        self.assertFalse(same("", "", "Algo", "Alguien"))


class Clip(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_loop_without_bars_or_sound(self):
        source = os.path.join(self.dir, "a.mp4")
        outs = {name: os.path.join(self.dir, f"{name}.mp4.part") for name in canvas.FORMATS}
        sample(source, moving=True)
        self.assertTrue(canvas.make_clip(source, {}, outs))
        for out in outs.values():
            with av.open(out) as clip:
                self.assertEqual(len(clip.streams.audio), 0)
                frames = [f.to_ndarray(format="rgb24").astype(int) for f in clip.decode(video=0)]
            self.assertEqual(len(frames), canvas.SCENES * canvas.SCENE * 10)
            self.assertEqual(frames[0].shape, (canvas.HEIGHT, canvas.WIDTH, 3))
            self.assertGreater(frames[0][:20].mean(), 60)  # sin la banda negra
            self.assertLess(os.path.getsize(out), 1_800_000)

    def test_still_image_is_rejected(self):
        source = os.path.join(self.dir, "a.mp4")
        sample(source, moving=False)
        self.assertFalse(canvas.make_clip(source, {}, {"h264": os.path.join(self.dir, "b.mp4")}))


class Route(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        canvas._failed.clear()
        for p in (patch.object(canvas, "DIR", tempfile.mkdtemp()), patch.object(canvas, "_one", None), patch.object(canvas, "ENABLED", True)):
            p.start()
            self.addCleanup(p.stop)

    async def status(self, video_id="abcdefghijk"):
        return (await canvas.get_canvas(video_id)).status_code

    async def finish(self):
        await asyncio.gather(*canvas._jobs.values())

    async def test_prepares_once_then_serves(self):
        runs = []

        def make(video_id, _first):
            runs.append(video_id)
            with open(canvas._path(video_id), "wb") as f:
                f.write(b"x")
            return 0

        with patch.object(canvas, "_run", make):
            self.assertEqual([await self.status(), await self.status()], [202, 202])
            await self.finish()
            self.assertEqual(await self.status(), 200)
            self.assertEqual((await canvas.get_canvas("abcdefghijk", "gif")).status_code, 404)
            self.assertEqual((await canvas.get_canvas("abcdefghijk", "h264", True)).status_code, 204)
        self.assertEqual(runs, ["abcdefghijk"])

    async def test_no_video_and_failures_are_remembered(self):
        with patch.object(canvas, "_run", return_value=canvas.NO_VIDEO) as run:
            await self.status()
            await self.finish()
            self.assertEqual(await self.status(), 404)
            self.assertEqual(run.call_count, 1)
        with patch.object(canvas, "_run", side_effect=RuntimeError("red")):
            await self.status("bbbbbbbbbbb")
            await self.finish()
            self.assertEqual(await self.status("bbbbbbbbbbb"), 404)

    async def test_bad_ids_and_off(self):
        self.assertEqual(await self.status("../../etc"), 404)
        with patch.object(canvas, "ENABLED", False):
            self.assertEqual(await self.status(), 404)

    async def test_trim_keeps_recent(self):
        for i, name in enumerate("abc"):
            path = canvas._path(name * 11)
            with open(path, "wb") as f:
                f.write(b"x" * 100)
            os.utime(path, (i, i))
        with open(os.path.join(canvas.DIR, "ddddddddddd.av1.mp4"), "wb") as f:
            f.write(b"x")  # de una versión anterior
        for name, when in (("lost.full.part", 0), ("now.full.part", None)):
            path = os.path.join(canvas.DIR, name)
            open(path, "wb").close()
            if when is not None:
                os.utime(path, (when, when))
        with patch.object(canvas, "MAX_BYTES", 200):
            canvas._trim()
        self.assertEqual(sorted(os.listdir(canvas.DIR)), [os.path.basename(canvas._path(n * 11)) for n in "bc"] + ["now.full.part"])


if __name__ == "__main__":
    unittest.main()
