"""Validation for local, versioned reading material."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .language import compact
from .measure import validate as validate_measures

EXAMPLE = Path(__file__).with_name("demo.json")
CATEGORIES = {
    "bag": ("包袋", "bags"),
    "shoe": ("鞋履", "shoes"),
    "watch": ("腕表", "watches"),
    "jewelry": ("珠宝", "jewelry"),
    "apparel": ("服饰", "clothing"),
    "wallet": ("钱包", "wallets"),
    "luggage": ("旅行箱", "luggage"),
    "glasses": ("眼镜", "eyewear"),
    "accessory": ("配饰", "accessories"),
    "general": ("综合", "general"),
}
TOPICS = ("design", "history", "care", "materials", "craft", "evidence", "sizing", "service")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_json(path: Path, limit: int = 8_000_000):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("local file exceeds the size limit")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)


def digest(data) -> str:
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _line(value, limit=1200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("missing or invalid text")
    if re.search(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", value):
        raise ValueError("control characters in text")


def _lines(value, count):
    if not isinstance(value, list) or not 1 <= len(value) <= count:
        raise ValueError("invalid list of lines")
    for line in value:
        _line(line)


def _paragraph(row):
    for key in ("title", "advice", "limit"):
        _line(row.get(key))
    _lines(row.get("facts"), 8)


def load_catalog(path: Path) -> list[dict]:
    """Check the complete batch before displaying any of it."""
    rows = read_json(path)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2048:
        raise ValueError("expected a nonempty JSON list of at most 2048 cases")
    seen = set()
    for position, item in enumerate(rows, 1):
        try:
            _line(item["id"], 96)
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", item["id"]) or item["id"] in seen:
                raise ValueError("invalid or duplicate id")
            seen.add(item["id"])
            if item["category"] not in CATEGORIES or item["topic"] not in TOPICS:
                raise ValueError("invalid category or topic")
            _line(item["entity"])
            _lines(item["queries"], 40)
            _lines(item["aliases"], 40)
            _paragraph(item)
            if "guide" in item:
                guide = item["guide"]
                _lines(guide["keys"], 16)
                for key in ("zh", "en", "point", "point_en"):
                    _line(guide[key])
            if "locators" in item:
                extra = item["locators"]
                for name in ("codes", "names"):
                    group = extra[name]
                    if not isinstance(group, list) or len(group) > 40:
                        raise ValueError("invalid locator keys")
                    for entry in group:
                        _line(entry, 120)
                        if not compact(entry):
                            raise ValueError("empty locator")
                points = extra["facts"]
                if not isinstance(points, list) or len(points) != len(item["facts"]):
                    raise ValueError("expected a locator list per fact")
                for group in points:
                    _lines(group, 24)
            if "signals" in item:
                for field in ("names", "cues"):
                    _lines(item["signals"][field], 32)
            if "en" in item:
                _paragraph(item["en"])
                if len(item["en"]["facts"]) != len(item["facts"]):
                    raise ValueError("fact count differs by language")
            validate_measures(item)
            sources = item["sources"]
            if not isinstance(sources, list) or len(sources) > 12:
                raise ValueError("invalid sources")
            if not sources and not item["id"].startswith("demo-"):
                raise ValueError("real records need references")
            for source in sources:
                _line(source.get("title"))
                _line(source.get("url"), 2048)
                uri = urlsplit(source["url"])
                if uri.scheme != "https" or not uri.hostname or uri.username is not None:
                    raise ValueError("references must be HTTPS web addresses without account details")
            if any(not compact(q) for q in item["queries"]):
                raise ValueError("empty query")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"invalid catalog entry {position}: {exc}") from exc
    for row in rows:
        related = row.get("related", [])
        if (not isinstance(related, list) or len(related) > 64
                or not all(isinstance(k, str) and k in seen and k != row["id"] for k in related)):
            raise ValueError("invalid related record")
    return rows


def training_view(rows: list[dict]) -> list[dict]:
    """Training inputs deliberately exclude reference text and answers."""
    fields = ("id", "category", "topic", "queries", "aliases", "title", "entity")
    return [{**{field: row[field] for field in fields},
             "aliases": list(dict.fromkeys([*row["aliases"], *row.get("guide", {}).get("keys", [])]))}
            for row in rows]

