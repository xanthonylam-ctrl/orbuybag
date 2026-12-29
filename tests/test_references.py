"""Fictional specifications for ordered reference and unit tests."""
import json
import tempfile
import unittest
from pathlib import Path

from orbuybag import create
from orbuybag.catalog import EXAMPLE, load_catalog
from orbuybag.measure import compare, validate


def models():
    row = load_catalog(EXAMPLE)[0]
    row.update(id="paper-kite", entity="Paper kite", aliases=["Folded kite"], title="纸风筝",
               facts=["纸风筝 XA-70001 的宽度是 23 厘米。", "纸风筝 XA-70002 的宽度为 210 毫米。"],
               advice="测量时请保持展开。", limit="只比较这两个纸模型。", queries=["两只纸风筝有多宽？"],
               sources=[dict(title="Test source", url="https://example.org/paper")],
               locators=dict(codes=["XA-70001", "XA-70002"], names=["纸风筝"],
                             facts=[["宽度", "width"], ["宽度", "width"]]),
               measures=dict(scope=[["XA-70001"], ["XA-70002"]],
                             values=[["width", "23", "cm", 1, "XA-70001"],
                                     ["width", "210", "mm", 2, "XA-70002"]]))
    row["en"] = dict(title="Two paper kites", facts=["XA-70001 is 23 cm wide.", "XA-70002 is 210 mm wide."],
                     advice="Unfold before measuring.", limit="Two paper models only.")
    return [row]


class ReferenceCase(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kite.json"
            path.write_text(json.dumps(models()), encoding="utf-8")
            self.app = create(path)

    def test_two_items_one_article(self):
        result = self.app.ask("XA-70002 和 XA-70001 哪个更宽？宽度差多少？")
        self.assertIn("20毫米", result["answer"])
        self.assertEqual(result["state"]["refs"], ["xa70002", "xa70001"])
        self.assertEqual(len(result["sources"]), 1)
        second = self.app.ask("第二个呢？", [], [result])
        self.assertIn("23 厘米", second["answer"])
        self.assertNotIn("210 毫米", second["answer"])
        first = self.app.ask("And the other one?", [], [second])
        self.assertIn("210 mm", first["answer"])
        self.assertNotIn("23 cm", first["answer"])

    def test_unlisted(self):
        old = self.app.ask("XA-70001")
        for q in ("XA-70003", "Folded kite XA-70001X", "型号 XA-70001-4", "XA-70001 and XA-70003"):
            with self.subTest(q=q):
                result = self.app.ask(q, [], [old])
                self.assertEqual(result["mode"], "unlisted")
                self.assertEqual(result["sources"], [])
                self.assertFalse(result["state"]["order"])

    def test_correction(self):
        old = self.app.ask("XA-70001")
        correction = self.app.ask("不是 XA-70001，是 XA-70002", [], [old])
        self.assertEqual(correction["state"]["refs"], ["xa70002"])
        self.assertIn("210 毫米", correction["answer"])
        self.assertNotIn("23 厘米", correction["answer"])

    def test_units(self):
        pair = models() * 2
        self.assertFalse(compare(pair, ["", ""], "width", True))
        self.assertFalse(compare(pair, ["xa70002", "xa70001"], "how long", True))
        row = models()[0]
        row["measures"]["values"][1][1] = "220"
        with self.assertRaises(ValueError):
            validate(row)
        row = models()[0]
        row["measures"]["values"][0][4] = "XA-70002"
        with self.assertRaises(ValueError):
            validate(row)

    def test_invalid_fact_keys(self):
        row = models()[0]
        row["locators"]["facts"].pop()
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "f.json"
            p.write_text(json.dumps([row]), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_catalog(p)


if __name__ == "__main__":
    unittest.main()
