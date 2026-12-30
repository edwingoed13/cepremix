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
        for p in (patch.object(canvas, "DIR", tempfile.mkdtemp()), patch.object(canvas, "_turns", canvas.Turns()), patch.object(canvas, "ENABLED", True)):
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

    def test_source_is_a_plain_download(self):
        import yt_dlp

        def video(format_id, vcodec, height, protocol="https", ext="mp4", size=20_000_000):
            return {"filesize": size if protocol == "https" else None, "format_id": format_id, "url": "http://x", "ext": ext, "vcodec": vcodec, "acodec": "none", "height": height, "width": height * 16 // 9, "protocol": protocol}

        formats = [
            video("135", "avc1.4D401E", 480), video("137", "avc1.640028", 1080), video("248", "vp9", 1080, ext="webm"),
            video("399", "av01.0.08M.08", 1080), video("401", "av01.0.12M.08", 2160), video("616", "vp09.00.40.08", 1080, "m3u8_native"),
        ]
        def pick(source, formats):
            with yt_dlp.YoutubeDL({"quiet": True, "format": source, "skip_download": True, "simulate": True}) as ydl:
                data = {"id": "x", "title": "x", "extractor": "x", "webpage_url": "http://x", "formats": [dict(f) for f in formats]}
                return ydl.process_video_result(data, download=False)["format_id"]

        self.assertEqual(pick(canvas.SOURCE, formats), "399")
        self.assertEqual(pick(canvas.LIGHT, formats), "135")
        # Un videoclip muy largo: baja de calidad en vez de ir por el camino lento
        heavy = [{**f, "filesize": 200_000_000} if f["height"] >= 1080 and f["filesize"] else f for f in formats]
        self.assertEqual(pick(canvas.SOURCE, heavy + [video("398", "av01.0.05M.08", 720)]), "398")

    def test_second_try_is_lighter(self):
        with patch.object(canvas, "find_video", return_value="x"), patch.object(canvas, "build", side_effect=[RuntimeError("403"), 0]) as build:
            self.assertEqual(canvas.main("abcdefghijk", ".", "av1"), 0)
        self.assertEqual([c.args[-1] for c in build.call_args_list], [canvas.SOURCE, canvas.LIGHT])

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
