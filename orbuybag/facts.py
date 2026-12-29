"""Resolve product references and find the supporting sentences inside one record.

Entries may add optional, reviewed locators. Search hints never become evidence
in an answer. Facts, scope notes and links still come from the original entry.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from .language import compact, normalize

# Length, dates and alloy marks can look like product codes. Require strong
# evidence before treating an unrecognized number as a reference.
_WORD = re.compile(r"[a-z0-9]+(?:[-._/][a-z0-9]+)*")
_MARK = re.compile(r"(?:款号|型号|货号|参考编号|编号为|ref(?:erence)?\.?|model (?:no\.?|number))\s*[:#]?\s*$")
_MEASURE = re.compile(r"^(?:us|uk|eu|it|fr|cn|jp)?\d+(?:\.\d+)?(?:mm|cm|in|inch|kg|km|ft|ml|bar|atm|gb|kt|mp|px|k|g|m|h|l|s|ct|oz|年)?$")
_COMPARING = re.compile(
    r"和|与|跟|还是|还是说|另[一外]|相比|对比|区别|及|同|、|[,+/&]|\b(?:and|or|vs|versus|compare|against|between)\b")
# Pairs are intentionally conservative. A cue ranks source sentences. It is
# never used to generate a number or a care instruction.
_TAGS = (
    "厚度|多厚|厚多少|厚薄|thickness|how thick|depth",
    "宽度|多宽|多阔|有多宽|width|how wide",
    "直径|表径|盘径|diameter|case size",
    "图案|吊坠尺寸|图案尺寸|上下高度|motif|pendant size",
    "外尺寸|长宽高|尺寸|有多大|多大|多长|规格|多高|dimensions|how big|what size|measurement|how tall|how long",
    "电脑|笔记本|laptop|computer|容量|多少升|装几升|多少公升|容积|多少l|几升|装得下|能装|capacity|volume|liters|litres|hold more",
    "重量|多重|更轻|更重|多少克|哪个轻|几公斤|几斤|重量差|轻一点|重多少|weighs|how heavy|weight|lighter|heavier",
    "卡槽|插卡|卡位|能放几张卡|card slots|how many cards|card pockets",
    "里料|内衬|内里|里面的料|lining|lined with",
    "包身|袋身|皮面|配皮|涂层帆布|天然牛皮|小牛皮|羊毛|驼毛|羊绒含量|cowhide|leather|canvas|camel hair|wool|布料|面布|面料|用料|材质|质地|成分|什么皮|材料|哪种皮|皮种|material|fabric|made of|made from",
    "链子|链长|颈链|链条长度|项链长度|chain length|chain measures",
    "扣子|怎么开|锁扣|开合|闭合|拉链|扣头|怎么关|closure|fastening|clasp|zipper",
    "肩带|背带|调节|可调|带长|斜挎|肩背|strap|crossbody|adjustable",
    "鞋跟|跟高|多高的跟|鞋跟高度|跟有多高|heel height|how high|high heel",
    "鞋码|试穿|尺码|几码|偏大|偏小|脚背|大半码|选码|fit|sizing|shoe size",
    "研发时间|什么时候|哪年|几年推出|何时|最早|起源|年份|诞生|首发|问世|推出|历史|设计师|谁先|when|year|history|origin|designer|designed",
    "机芯|机械芯|自动上链|手动上链|movement|calibre|caliber|winding",
    "动力储存|动储|续航|能走多久|满链|满弦|能用多久|power reserve|autonomy|hours|battery life",
    "防水|下水|下潜|几巴|几米|water resistance|waterproof|swim",
    "日历|日期窗|有历|无历|快调|小窗|date window|calendar|date display",
    "储存|不用的时候|放起来|闲着|存放|保存|收纳|收存|放起来|不用时|闲置|防潮|防尘袋|保形|store|keep it|humidity|storage",
    "清洁|洗护|水洗|干洗|洗涤|清洗|能洗|机洗|擦拭|能擦|怎么擦|擦干|打理|clean|wash|wipe|launder",
    "淋雨|淋湿|沾水|湿了|受潮|水渍|雨淋|弄湿|gets wet|water stain|rain",
    "变色|染色|沾色|褪色|色差|串色|掉色|移色|染料转移|color transfer|dye transfer|fading",
    "刻印|印记|标志|印章|成色标|数字标记|hallmark|stamp|marking",
    "光泽|反光|色泽|珠光|光彩|luster|lustre",
    "证书|报告|凭证|证据|怎么看报告|报告核对|鉴定书|report|certificate|documents",
    "成色|含金量|多少k|gold content|fineness",
    "保养|维修|修理|返厂|售后|翻新|service|repair|maintenance",
)
_GROUPS = tuple(tuple(compact(s) for s in row.split("|")) for row in _TAGS)


def _group_matches(text):
    return frozenset(i for i, group in enumerate(_GROUPS) if any(term in text for term in group))


def _flat_and_bounds(text):
    value, bounds = [], set()
    previous = ""
    for ch in text:
        if ch.isalnum():
            if not previous or not (ch.isascii() and previous.isascii() and previous.isalnum()):
                bounds.add(len(value))
            value.append(ch)
        previous = ch
    bounds.add(len(value))
    return "".join(value), bounds


def occurs(text, bounds, phrase):
    """Match full words for ASCII. Han script does not require word separators."""
    if not phrase:
        return
    start = text.find(phrase)
    while start >= 0:
        end = start + len(phrase)
        if ((not phrase[0].isascii() or start in bounds)
                and (not phrase[-1].isascii() or end in bounds)):
            yield start, end
        start = text.find(phrase, start + 1)


def _unlisted(token, marked):
    clean = compact(token)
    n = sum(c.isdigit() for c in clean)
    if n == 0 or n < 3 and not marked:
        return False
    if _MEASURE.fullmatch(token) and not clean.isdecimal():
        return False
    if marked and len(clean) >= 3:
        return True
    if clean.isdigit():
        return len(clean) >= 5 and not re.fullmatch(r"\d{4}[-./]\d{1,2}(?:[-./]\d{1,2})?", token)
    return n >= 3 and len(clean) >= 5


@dataclass(frozen=True)
class Anchor:
    begin: int
    end: int
    key: str
    owners: frozenset
    code: bool


class Locators:
    """Read-only inverted index for exact references and fact-level questions."""

    def __init__(self, rows):
        self.codes = defaultdict(dict)
        self.names = defaultdict(set)
        self.tags = {}
        self.accepted = {}
        self.groups = {}
        self.search = {}
        for item in rows:
            uid = item["id"]
            meta = item.get("locators", {})
            for code in meta.get("codes", []):
                self.codes[compact(code)][uid] = code
            fields = [item["entity"], *item.get("guide", {}).get("keys", []),
                      *item.get("signals", {}).get("names", []), *meta.get("names", [])]
            for name in fields:
                key = compact(name)
                if len(key) >= 2:
                    self.names[key].add(uid)
            tags = meta.get("facts", [[] for _ in item["facts"]])
            self.accepted[uid] = item.get("measures", {}).get("scope") or [[] for _ in tags]
            self.tags[uid] = [tuple(dict.fromkeys(compact(v) for v in bag if compact(v))) for bag in tags]
            self.groups[uid] = [_group_matches(" ".join(bag)) for bag in self.tags[uid]]
            self.search[uid] = [compact(x) + " " + compact(y)
                                for x, y in zip(item["facts"], item.get("en", item)["facts"])]

    def inspect(self, text):
        """Return non-overlapping code matches in user order and any mismatch."""
        clean = normalize(text)
        flat, bounds = _flat_and_bounds(clean)
        hits = []
        for key, owners in self.codes.items():
            if key in flat:
                for lo, hi in occurs(flat, bounds, key):
                    hits.append(Anchor(lo, hi, key, frozenset(owners), True))
        chosen = []
        for hit in sorted(hits, key=lambda x: x.begin - x.end):
            if not any(hit.end > h.begin and hit.begin < h.end for h in chosen):
                chosen.append(hit)
        unknown = False
        for match in _WORD.finditer(clean):
            token = match[0]
            if not _unlisted(token, _MARK.search(clean[:match.start()])):
                continue
            lo = len(compact(clean[:match.start()]))
            hi = lo + len(compact(token))
            if any(h.begin <= lo and h.end >= hi for h in chosen):
                continue
            # A slash can separate two references. All parts must belong.
            if "/" in token and all(compact(unit) in self.codes for unit in token.split("/")):
                continue
            if compact(token) in self.names and not _MARK.search(clean[:match.start()]):
                continue
            unknown = True
            break
        chosen.sort(key=lambda h: h.begin)
        return chosen, unknown

    def for_row(self, uid, text):
        """Rank facts but never match a different catalog record here."""
        flat, bounds = _flat_and_bounds(normalize(text))
        points = _group_matches(flat)
        scores = []
        for n, (tags, groups) in enumerate(zip(self.tags[uid], self.groups[uid])):
            if self.accepted[uid][n] == ["other"]:
                scores.append(0.)
                continue
            score = .8 * len(points & groups)
            for term in tags:
                if len(term) >= 2 and term in flat and next(occurs(flat, bounds, term), None):
                    score += 1.0 + min(1., .15 * len(term))
            scores.append(score)
        return scores

    def strength(self, uid, text):
        return max(self.for_row(uid, text), default=0.)

    def span(self, text, uid):
        matches = self.inspect(text)[0]
        return next((m.key for m in matches if uid in m.owners), "")


def scoped_facts(row, text, code="", *, brief=False):
    """Select exact-reference facts with their shared conditions in source order."""
    meta = row.get("locators", {})
    uid = row["id"]
    locator = Locators([row])
    allowed = []
    codes = [compact(v) for v in meta.get("codes", [])]
    for i, entry in enumerate(locator.search[uid]):
        if row.get("measures", {}).get("scope"):
            scope = locator.accepted[uid][i]
            if scope != ["other"] and (not scope or not code or code in map(compact, scope)):
                allowed.append(i)
            continue
        present = {key for key in codes if key in entry}
        if not code or not present or code in present:
            allowed.append(i)
    if not allowed:
        return []
    values = locator.for_row(uid, text)
    targeted = [i for i in allowed if values[i] > 0]
    if brief and targeted:
        high = max(values[i] for i in targeted)
        return [i for i in targeted if values[i] >= min(.8, high * .5)]
    if brief and code:
        anchored = [i for i in allowed if code in locator.search[uid][i]]
        if anchored:
            return anchored
    return allowed


def detail_strength(row, text, code=""):
    scores = Locators([row]).for_row(row["id"], text)
    return max((scores[n] for n in scoped_facts(row, text, code)), default=0.)
