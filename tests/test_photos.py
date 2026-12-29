"""Only in-memory synthetic shapes. No downloads or real photos."""
import unittest
from io import BytesIO
from unittest.mock import patch

try:
    from PIL import Image
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest("photo dependencies are optional") from exc

from orbuybag import create
from orbuybag.machine import Capacity
from orbuybag.vision import Pipeline


def pattern(side=192, color="white"):
    stream = BytesIO()
    with Image.new("RGB", (side, side), color) as image:
        image.putpixel((0, 0), (120, 85, 20))
        image.save(stream, "PNG")
    return stream.getvalue()


class PhotoCase(unittest.TestCase):
    def setUp(self):
        caps = patch("orbuybag.machine.capacity", return_value=Capacity(6072, 8150, 12))
        caps.start()
        self.addCleanup(caps.stop)

    def test_bright_dark_and_repeat(self):
        with create(profile="lite", learn_demo=False) as app:
            white, black = pattern(), pattern(color="black")
            out = app.ask("", [white, black, white])
            first, second, third = out["images"]
            self.assertIn("白色", first["advice"])
            self.assertIn("黑色", second["advice"])
            self.assertIn("相同", third["label"])
            self.assertTrue(all(not row["boxes"] for row in out["images"]))
            self.assertNotIn("候选", first["label"])

    def test_bad_image_does_not_hide_text(self):
        with create(learn_demo=False) as app:
            text = app.index.rows["demo-watch"]["queries"][0]
            reply = app.ask(text, [b"not a photo"])
            self.assertIn("虚构案例", reply["answer"])
            self.assertIn("未能读取", reply["images"][0]["label"])

    def test_oversize_never_reaches_encoder(self):
        image = pattern(2001)
        with patch.object(Pipeline, "_features", side_effect=AssertionError("unexpected call")):
            with create(profile="lite", learn_demo=False, vision_model="unused") as app:
                message = app.ask("", [image, pattern()])["images"]
        self.assertIn("未能读取", message[0]["label"])
        self.assertIn("内存", message[1]["advice"])

    def test_plugin_contract(self):
        class TestHooks:
            @staticmethod
            def quality(rgb):
                return {"state": "suggest", "regions": [
                    {"box": [.05, .15, .4, .9], "reason": "dark"},
                    {"box": [-2, 0, 3, .1], "reason": "blur"}]}

            @staticmethod
            def scene(features):
                return "bag", "front"

        with patch.object(Pipeline, "_features", return_value=np.ones((4, 768), dtype=np.float32)):
            with create(vision_heads=TestHooks(), vision_model="unused", learn_demo=False) as app:
                result = app.ask("请看手表", [pattern()])["images"][0]
                self.assertIn("出入", result["advice"])
                self.assertEqual(len(result["boxes"]), 1)
                self.assertNotIn("包袋", result["label"])
                match = app.ask("bag", [pattern()])["images"][0]
                self.assertIn("front", match["label"])
                self.assertEqual(match["boxes"][0]["xyxy"], [.05, .15, .4, .9])

    def test_no_inference_when_memory_falls(self):
        with create(learn_demo=False) as app:
            with patch("orbuybag.machine.capacity", return_value=Capacity(210, 1000, 2)):
                reply = app.ask("Photo", [pattern()])
                self.assertEqual(reply["images"][0]["label"], "Text only")


if __name__ == "__main__":
    unittest.main()

