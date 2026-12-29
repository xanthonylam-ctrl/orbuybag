# SPDX-License-Identifier: Apache-2.0
"""Small in-memory tests. No weights, network or ONNX Runtime required."""
from io import BytesIO
from pathlib import Path
import unittest

try:
    import numpy as np
    from PIL import Image, features
except ImportError as exc:
    raise unittest.SkipTest("optional photo libraries are missing") from exc

from orbuybag import vision_input as vision


def snapshot(image, kind="PNG", **kwargs):
    with BytesIO() as buffer:
        image.save(buffer, format=kind, **kwargs)
        return buffer.getvalue()


class ImageTests(unittest.TestCase):
    def test_owned_rgb(self):
        data = snapshot(Image.new("L", (120, 90), color=27))
        rgb = vision.decode(data, max_side=40)
        self.assertEqual(rgb.shape, (30, 40, 3))
        self.assertEqual(rgb.dtype, np.uint8)
        self.assertTrue(rgb.flags.c_contiguous and rgb.flags.owndata)
        self.assertTrue(np.all(rgb == 27))

    def test_upright_jpeg(self):
        source = Image.new("RGB", (40, 16), "white")
        source.paste("black", (0, 0, 16, 16))
        exif = Image.Exif()
        exif[274] = 6
        rgb = vision.decode(snapshot(source, "JPEG", exif=exif))
        self.assertEqual(rgb.shape, (40, 16, 3))
        self.assertLess(rgb[4, 4].max(), 16)
        self.assertGreater(rgb[35, 4].min(), 240)

    def test_white_background(self):
        picture = Image.new("RGBA", (2, 1), (19, 3, 50, 0))
        picture.putpixel((1, 0), (255, 0, 0, 128))
        got = vision.decode(snapshot(picture))
        np.testing.assert_array_equal(got, [[[255, 255, 255], [255, 127, 127]]])

    def test_palette_and_gray(self):
        palette = Image.new("P", (1, 1))
        palette.putpalette([33, 50, 220] + [0] * 765)
        self.assertTrue(np.all(vision.decode(snapshot(palette, transparency=0)) == 255))
        gray = Image.fromarray(np.array([[0, 128 * 257, 65535]], dtype=np.uint16))
        np.testing.assert_array_equal(vision.decode(snapshot(gray))[0, :, 0], [0, 128, 255])

    @unittest.skipUnless(features.check("webp"), "WebP support unavailable")
    def test_webp(self):
        image = Image.new("RGB", (30, 18), "blue")
        for lossless in (True, False):
            result = vision.decode(snapshot(image, "WEBP", lossless=lossless))
            self.assertEqual(result.shape, (18, 30, 3))
        multi = snapshot(image, "WEBP", save_all=True, append_images=[Image.new("RGB", image.size, "white")])
        with self.assertRaises(ValueError):
            vision.decode(multi)

    def test_budgets(self):
        raw = snapshot(Image.new("RGB", (800, 400)))
        self.assertEqual(vision.decode(raw).shape, (256, 512, 3))
        with self.assertRaises(ValueError):
            vision.decode(raw, max_pixels=319_999)
        for key, value in (("max_pixels", 25_000_001), ("max_side", 513), ("max_side", 0)):
            with self.assertRaises(ValueError):
                vision.decode(raw, **{key: value})

    def test_bad_containers(self):
        image = Image.new("RGB", (3, 5), "green")
        animated = snapshot(image, save_all=True, append_images=[Image.new("RGB", image.size, "black")])
        jpeg = snapshot(image, "JPEG")
        png = snapshot(image)
        for payload in (animated, jpeg[:-2], png[:-8], png[:-1] + bytes([png[-1] ^ 1]),
                        snapshot(image, "GIF"), snapshot(image, "BMP"), b""):
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                vision.decode(payload)
        with self.assertRaises(TypeError):
            vision.decode("image.png")


class FeatureTests(unittest.TestCase):
    def test_budget_and_lifecycle(self):
        with vision.Encoder() as engine:
            self.assertEqual(engine.threads, 1)
            self.assertFalse(engine.loaded)
            with self.assertRaises(ValueError):
                engine.encode(np.empty((1, 1), dtype=np.uint8))
        engine.close()
        self.assertFalse(engine.loaded)
        self.assertLessEqual(vision.Encoder(threads=4).threads, 4)
        for count in (-1, 0, 5, True):
            with self.assertRaises(ValueError):
                vision.Encoder(threads=count)

    def test_reject_non_model_file(self):
        with vision.Encoder(Path(__file__)) as engine:
            with self.assertRaisesRegex(ValueError, "length"):
                engine.encode(np.zeros((4, 5, 3), np.uint8))
            self.assertFalse(engine.loaded)

    def test_patch_order_without_model(self):
        tensor = vision._tensor(np.zeros((15, 30, 3), dtype=np.uint8))
        self.assertEqual(tensor.shape, (1, 3, 224, 224))
        self.assertTrue(np.all(tensor == -1.0))
        # Use different, orthogonal directions for the perimeter, centre and pool.
        grid = np.zeros((14, 14, 768), np.float32)
        grid[:, :, 0] = 1
        grid[1:-1, 1:-1, :2] = (0, 1)
        pool = np.zeros((1, 768), np.float32)
        pool[0, 2] = 1
        got = vision._summarize(tensor, grid.reshape(1, 196, 768), pool)
        self.assertEqual(got.shape, (4, 768))
        self.assertTrue(got.flags.c_contiguous and got.dtype == np.float32)
        ref = np.array([[52, 144, 0], [0, 1, 0], [-0.4, 1, 0], [0, 0, 1]], np.float32)
        ref /= np.linalg.norm(ref, axis=1, keepdims=True)
        np.testing.assert_allclose(got[:, :3], ref, atol=0.0005)
        self.assertFalse(np.any(got[:, 3:]))
        np.testing.assert_array_equal(got, got.astype("<f2").astype(np.float32))


if __name__ == "__main__":
    unittest.main()
