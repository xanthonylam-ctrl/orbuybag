"""Executable examples. No internet, API, graphical display or wheels required."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from orbuybag import create
from orbuybag.__main__ import main
from orbuybag.catalog import EXAMPLE, load_catalog
from orbuybag.language import compact, english, normalize
from orbuybag.learn import train, save
from orbuybag.machine import Capacity, choose
from orbuybag.network import Encoder


def previous(question, response):
    return {k: v for k, v in {"question": question, "answer": response["answer"],
                               "state": response["state"]}.items()}


class TextCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create(profile="text")
        cls.rows = load_catalog(EXAMPLE)

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def test_case_integrity(self):
        self.assertEqual(len(self.rows), 8)
        self.assertEqual(len({case["category"] for case in self.rows}), 8)
        self.assertTrue(self.app.demo)
        self.assertTrue(all(not case["sources"] for case in self.rows))

    def test_prompts_are_navigable(self):
        # An interface check on known text, not a generalization benchmark.
        for case in self.rows:
            for q in case["queries"]:
                with self.subTest(case=case["id"], question=q):
                    answer = self.app.ask(q)
                    self.assertEqual(answer["state"]["focus"], case["id"])
                    self.assertIn("Fictional" if english(q) else "虚构", answer["answer"])
                    self.assertFalse(answer["sources"])

    def test_change_subject(self):
        q = self.rows[0]["queries"][0]
        answer = self.app.ask(q)
        history = [previous(q, answer)]
        follow = self.app.ask("再讲详细一点", [], history)
        self.assertEqual(follow["state"]["focus"], self.rows[0]["id"])
        next_case = self.rows[3]
        self.assertEqual(self.app.ask(next_case["queries"][0], [], history)["state"]["focus"], next_case["id"])
        self.assertFalse(self.app.ask("第二个呢？")["state"]["order"])
        self.assertEqual(len(history), 1)

    def test_ordered_comparison(self):
        q = "软皮提包底角凹陷和四轮箱触地检查，分别看什么？"
        first = self.app.ask(q)
        self.assertEqual(first["state"]["order"], ["demo-bag", "demo-luggage"])
        after = self.app.ask("第二个呢？", [], [previous(q, first)])
        self.assertEqual(after["state"]["focus"], "demo-luggage")
        second = self.app.ask("第一个呢？", [], [previous(q, after)])
        self.assertEqual(second["state"]["focus"], "demo-bag")

    def test_switch_back(self):
        q = "软皮提包底角凹陷和四轮箱触地检查，分别看什么？"
        pair = self.app.ask(q)
        selected = self.app.ask("第二个呢？", [], [previous(q, pair)])
        other = self.app.ask("the other one", [], [previous("", selected)])
        self.assertEqual(other["state"]["focus"], "demo-bag")
        again = self.app.ask("另一个呢", [], [previous("", other)])
        self.assertEqual(again["state"]["focus"], "demo-luggage")

    def test_boundaries(self):
        self.assertIn("真伪", self.app.ask("这只包是真货吗？")["answer"])
        self.assertIn("成交", self.app.ask("现在值多少钱？")["answer"])
        self.assertIn("authenticity", self.app.ask("Is it genuine?")["answer"])
        self.assertIn("虚构", self.app.ask("量子星云眼影的试色编号")["answer"])
        self.assertEqual(self.app.ask("What is the weather?")["mode"], "off-topic")
        self.assertNotIn("123456", self.app.ask("验证码123456")["answer"])

    def test_wrong_revision_or_no_history(self):
        result = self.app.ask("第二个呢？", [], [{"state": {
            "revision": "previous", "order": ["demo-bag", "demo-watch"]}}])
        self.assertFalse(result["state"]["order"])
        result = self.app.ask("第二个呢？", [], [{"state": {"revision": self.app.revision, "order": [None]}}])
        self.assertFalse(result["state"]["order"])

    def test_text_only_avoids_opening_photos(self):
        with patch.dict("sys.modules", {"PIL": None, "numpy": None, "onnxruntime": None}):
            result = self.app.ask("这张图呢", [b"example", b"example"])
        self.assertIn("未能分析", result["answer"])
        self.assertEqual([x["index"] for x in result["images"]], [1, 2])
        self.assertIn("相同文件", result["images"][1]["label"])
        self.assertNotIn("example", json.dumps(result["state"]))
        self.assertFalse(self.app.ask("还有吗", [], [previous("", result)])["images"])

    def test_input_limits(self):
        for files in [[b""], ["name.png"], [b"x"] * 7, b"raw"]:
            with self.assertRaises(ValueError):
                self.app.ask("show", files)
        with self.assertRaises(ValueError):
            self.app.ask("x" * 4097)

    def test_unicode(self):
        self.assertEqual(normalize("鐘錶")[-1], "表")
        self.assertEqual(compact("ＴôTＥ"), "tote")
        self.assertEqual(compact("旅行箱 · 輪子"), "旅行箱轮子")

    def test_json_cli(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["--demo", "--lexical", "--json", "--lang", "en"]), 0)
        reply = json.loads(buf.getvalue())
        self.assertIn("Fictional", reply["answer"])
        self.assertEqual(reply["state"]["lang"], "en")


class ModelCase(unittest.TestCase):
    def test_round_trip_and_consistency(self):
        rows = load_catalog(EXAMPLE)
        model = train(rows, width=16, epochs=2)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "demo.obm"
            save(model, target)
            with self.assertRaises(FileExistsError):
                save(model, target)
            network = Encoder.load(target, rows)
            result = network.predict("提包底角")
            self.assertEqual(len(result.cases), 8)
            for table in (result.cases, result.categories, result.topics):
                self.assertAlmostEqual(sum(table.values()), 1.)
            with self.assertRaises(ValueError):
                Encoder.load(target, rows[::-1])
            model["width"] += 1
            target.write_text(json.dumps(model), encoding="utf-8")
            with self.assertRaises(ValueError):
                Encoder.load(target, rows)

    def test_random_seed(self):
        rows = load_catalog(EXAMPLE)
        self.assertEqual(train(rows, seed=12, epochs=1), train(rows, seed=12, epochs=1))

    def test_unknown_features(self):
        rows = load_catalog(EXAMPLE)
        network = Encoder(train(rows, epochs=1), rows)
        self.assertEqual(network.predict("♠").cases, {})

    def test_no_mixed_content(self):
        entries = load_catalog(EXAMPLE)
        entries[0]["id"] = "real-entry"
        entries[0]["sources"] = [{"url": "https://example.org/a", "title": "Sample"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.json"
            path.write_text(json.dumps(entries), encoding="utf-8")
            with self.assertRaises(ValueError):
                create(catalog=path)

    def test_invalid_references(self):
        row = load_catalog(EXAMPLE)[0]
        row["id"] = "not-a-fictional-case"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.json"
            for url in ("http://example.org", "file:///unused", "", "https://a@example.org/x"):
                row["sources"] = [{"title": "Sample", "url": url}]
                path.write_text(json.dumps([row]), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_catalog(path)


class PhotoPathCase(unittest.TestCase):
    def test_regular_only(self):
        from orbuybag.__main__ import photo
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            with self.assertRaises(ValueError):
                photo(root)
            p = root / "sample.jpg"
            p.write_bytes(b"")
            with self.assertRaises(ValueError):
                photo(p)
            p.write_bytes(b"local file")
            self.assertEqual(photo(p), b"local file")

    def test_no_network_paths(self):
        from orbuybag.__main__ import photo
        with patch("os.lstat", side_effect=AssertionError("unexpected lookup")):
            for value in ("//example.invalid/share/photo.jpg", r"\\example.invalid\share\photo.jpg"):
                with self.assertRaises(ValueError):
                    photo(Path(value))


class DeviceCase(unittest.TestCase):
    def test_budget_selection(self):
        cases = [
            (Capacity(250, 640, 2), "text", 0, 1),
            (Capacity(900, 1800, 2), "lite", 4, 1),
            (Capacity(None, None, 1), "lite", 4, 1),
            (Capacity(5000, 600, 32), "text", 0, 1),
            (Capacity(2500, 3000, 4), "standard", 12, 1),
            (Capacity(16384, 20480, 12), "performance", 25, 4),
        ]
        for capacity, label, limit, threads in cases:
            with self.subTest(capacity=capacity):
                picked = choose(hardware=capacity)
                self.assertEqual((picked.profile, picked.megapixels, picked.threads), (label, limit, threads))

    def test_nested_limits(self):
        from orbuybag.machine import _limits, MIB
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "units"
            child = parent / "job"
            child.mkdir(parents=True)
            (parent / "memory.max").write_text(str(900 * MIB))
            (parent / "memory.current").write_text(str(400 * MIB))
            (child / "cpu.max").write_text("200000 100000")
            (child / "memory.max").write_text("max")
            self.assertEqual(_limits(65536, 32, root, "0::/units/job"), (500, 2))
            self.assertEqual(_limits(333, 1, root, "0::/units/job"), (333, 1))
            self.assertEqual(_limits(1234, 16, root, "0::/../units/job"), (1234, 16))
            legacy = root / "memory" / "example"
            legacy.mkdir(parents=True)
            (legacy / "memory.limit_in_bytes").write_text(str(500 * MIB))
            (legacy / "memory.usage_in_bytes").write_text(str(510 * MIB))
            self.assertEqual(_limits(None, 2, root, "6:memory:/example"), (0, 2))

    def test_diagnostics(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["--doctor", "--profile", "text"])
        check = json.loads(buf.getvalue())
        self.assertEqual(check["profile"], "text")
        self.assertFalse(check["photos_enabled"])
        self.assertGreaterEqual(check["capacity"]["cpus"], 1)

    def test_profile_is_ceiling(self):
        self.assertEqual(choose("performance", Capacity(580, None, 2)).profile, "text")
        self.assertFalse(choose("lite", Capacity(8192, None, 8)).allow_encoder)
        self.assertEqual(choose("text", Capacity(8192, 16384, 32)).profile, "text")
        with self.assertRaises(ValueError):
            choose("invalid", Capacity(None, None, 0))


if __name__ == "__main__":
    unittest.main()

