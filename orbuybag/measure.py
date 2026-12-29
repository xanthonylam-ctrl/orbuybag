"""A comparison is only defined for the same attribute and unit family.

All numbers are supplied by the local catalog. Free-form questions, suggested
names and previously generated answers are never treated as measurements.
"""
from __future__ import annotations

import re
from decimal import Decimal

from .language import compact

_NUM = re.compile(r"(?:0|[1-9]\d{0,6})(?:\.\d{1,5})?$")
_FIELDS = {
    "length": ("长度", "length", "length"),
    "width": ("宽度", "width", "length"),
    "height": ("高度", "height", "length"),
    "depth": ("深度", "depth", "length"),
    "thickness": ("厚度", "thickness", "length"),
    "diameter": ("直径", "diameter", "length"),
    "heel": ("跟高", "heel height", "length"),
    "drop": ("肩带落差", "strap drop", "length"),
    "strap": ("肩带长度", "strap length", "length"),
    "chain": ("链长", "chain length", "length"),
    "mass": ("重量", "weight", "mass"),
    "capacity": ("容量", "capacity", "capacity"),
    "slots": ("专用卡位", "dedicated card slots", "slots"),
    "reserve": ("标称动力储存", "listed power reserve", "reserve"),
    "water": ("标称防水", "listed water resistance", "water"),
}
_UNITS = {"length": ("mm", "cm"), "mass": ("g", "kg"), "capacity": ("L",),
          "slots": ("count",), "reserve": ("h",), "water": ("m", "bar")}
_UNIT_WORDS = {"mm": "毫米", "cm": "厘米", "kg": "千克", "g": "克", "L": "升",
               "count": "个", "h": "小时", "m": "米", "bar": "巴"}
_KEYS = (
    ("heel", r"跟高|鞋跟|heel height|high.*heel"),
    ("diameter", r"直径|表径|diameter"),
    ("chain", r"链长|链子.{0,6}长|chain length"),
    ("drop", r"肩带落差|垂直落差|背带落差|strap drop"),
    ("strap", r"肩带.{0,5}长|背带.{0,5}长|strap length"),
    ("mass", r"重量|多重|轻重|多少克|多少斤|更轻|更重|重多少|轻多少|哪(?:个|款|只).{0,3}轻|重量差|weigh|heavier|lighter|heavy"),
    ("capacity", r"多少升|几升|多少公升|装得多|容量|更能装|litres?|liters?|capacity|volume"),
    ("slots", r"卡位|卡槽|card slots?"),
    ("reserve", r"动力|动储|满链|能走多久|power reserve"),
    ("water", r"防水|几巴|几米|water resistance"),
    ("thickness", r"厚度|多厚|薄多少|更薄|thick|thinner"),
    ("depth", r"深度|多深|depth|deeper"),
    ("length", r"长度|多长|长多少|length|longer"),
    ("width", r"宽度|多宽|宽多少|width|wider"),
    ("height", r"高度|多高|高多少|height|taller"),
)
_SCALE = {"cm": ("mm", 10), "kg": ("g", 1000)}


def validate(row):
    meta = row.get("measures")
    if meta is None:
        return
    codes = set(row.get("locators", {}).get("codes", []))
    scope = meta["scope"]
    if not isinstance(scope, list) or len(scope) != len(row["facts"]):
        raise ValueError("invalid fact scopes")
    for group in scope:
        if (not isinstance(group, list) or len(group) > 40
                or (group != ["other"] and not set(group).issubset(codes))):
            raise ValueError("invalid reference in fact scope")
    values = meta["values"]
    if not isinstance(values, list) or len(values) > 128:
        raise ValueError("invalid measurement list")
    seen = set()
    for key, number, unit, line, code in values:
        if (key not in _FIELDS or unit not in _UNITS[_FIELDS[key][2]]
                or not isinstance(number, str) or not _NUM.fullmatch(number) or Decimal(number) <= 0
                or type(line) is not int or not 1 <= line <= len(scope)
                or (code != "" and code not in codes) or (key, unit if key == "water" else "", code) in seen):
            raise ValueError("invalid or duplicate measurement")
        if key == "slots" and not number.isdigit():
            raise ValueError("card slots must be counted in whole numbers")
        if scope[line - 1] and code not in scope[line - 1]:
            raise ValueError("measurement points at another reference")
        # Require the editor's exact numerical token in the cited fact, even
        # when a display unit will be converted later.
        fact = row["facts"][line - 1]
        if not re.search(r"(?<![\d.])" + re.escape(number) + r"(?!\d|\.\d)", fact):
            # A count can also be written out in Chinese ("十二个卡槽").
            if key != "slots" or int(number) > 99:
                raise ValueError("measurement has no literal supporting number")
            digits = "零一二三四五六七八九"
            tens, ones = divmod(int(number), 10)
            token = (digits[tens] if tens > 1 else "") + ("十" if tens else "") + (digits[ones] if ones else "")
            if not re.search(r"(?<![零一二三四五六七八九十百])" + token + r"(?:个|处)?(?:专用|信用)?卡(?:槽|位)", fact):
                raise ValueError("missing corresponding slot count")
        seen.add((key, unit if key == "water" else "", code))


def _get(row, ref, name, *, required_unit=None):
    shared, specific = [], []
    options = row.get("locators", {}).get("codes", [])
    if not ref and len(options) == 1:
        ref = compact(options[0])
    for key, number, unit, line, code in row.get("measures", {}).get("values", []):
        if name == key and (required_unit is None or required_unit == unit):
            if not code:
                shared.append((Decimal(number), unit, line))
            elif ref and compact(code) == ref:
                specific.append((Decimal(number), unit, line))
    selected = specific or shared
    return selected[0] if len(selected) == 1 else None


def _format(num, unit, en):
    amount = format(num, "f")
    if "." in amount:
        amount = amount.rstrip("0").rstrip(".")
    if en:
        return amount if unit == "count" else amount + " " + unit
    return amount + _UNIT_WORDS[unit]


def compare(rows, refs, text, en):
    if len(rows) != 2 or len(refs) != 2 or rows[0]["category"] != rows[1]["category"]:
        return []
    dimensions = re.search(r"三围|长宽高|尺寸差|尺寸对比|dimensions", text)
    names = [name for name, pattern in _KEYS if re.search(pattern, text, re.I)]
    if dimensions:
        names = list(dict.fromkeys([*names, "length", "width", "height", "depth"]))
    output = []
    for name in names:
        if name == "water":
            for chosen in ("m", "bar"):
                nums = [_get(row, ref, name, required_unit=chosen) for row, ref in zip(rows, refs)]
                if all(nums):
                    break
        else:
            nums = [_get(row, ref, name) for row, ref in zip(rows, refs)]
        if not all(nums):
            continue
        (left, a, _), (right, b, _) = nums
        if a != b:
            a, factor = _SCALE.get(a, (a, 1))
            left *= factor
            b, factor = _SCALE.get(b, (b, 1))
            right *= factor
        if a != b:
            continue
        label = _FIELDS[name][int(en)]
        first, second = _format(left, a, en), _format(right, b, en)
        if left == right:
            note = f"Both have the same {label} ({first})." if en else f"两款的{label}相同，都是{first}。"
        else:
            gap = _format(abs(left-right), a, en)
            higher = 1 if left > right else 2
            lower = 3 - higher
            if en:
                note = f"{label.capitalize()} — 1. {first} · 2. {second}. The difference is {gap}."
            else:
                adjective = {"mass": "重", "width": "宽", "height": "高", "depth": "深", "thickness": "厚",
                             "length": "长", "drop": "大", "strap": "长", "chain": "长", "reserve": "长", "heel": "高",
                             "slots": "多", "capacity": "多"}.get(name, "大")
                note = f"{label}按提问顺序为{first}、{second}，第{higher}款比第{lower}款{adjective}{gap}。"
        output.append(note)
    return output[:4]
