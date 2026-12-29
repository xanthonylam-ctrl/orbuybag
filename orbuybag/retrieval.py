"""Sparse matching, explicit reference tracking and learned candidate ranking."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .facts import Locators, occurs, _flat_and_bounds
from .language import compact, normalize, similarity, tokens, vectorize, words
from .network import Prediction

# Category hints only break ties. They never identify an item by themselves.
CATEGORY = {
    "wallet": r"银包|卡包|钱包|皮夹|短夹|长夹|卡套|卡槽|卡位|wallet|card ?holder",
    "luggage": r"拉杆箱|登机箱|旅行箱|行李|万向轮|旅行喼|luggage|suitcase|carry.on",
    "bag": r"(?:只|个|款|件)包|包包|包袋|背包|手袋|提包|包底|包角|肩带|斜挎|皮包|包型|手挽袋|handbag|tote|\bbag[s]?\b",
    "shoe": r"鞋|凉拖|脚背|脚掌|脚趾|脚面|靴|前掌|sneaker|loafer|footwear|shoe|sandal|\bheels?\b",
    "watch": r"腕表|手表|表[壳带盘链扣镜耳冠款]|机芯|走时|上链|游丝|日历|watch|movement|lug width",
    "jewelry": r"珠宝|首饰|珍珠|耳饰|耳夹|耳钉|耳环|祖母绿|宝石|翡翠|钻石|戒指|吊坠|指环|手镯|项链|手链|珠链|铂金(?!包)|jewell?ery|earring|\bring[s]?\b|pearl|diamond|necklace|bracelet",
    "apparel": r"羽绒|衣服|大衣|西装|外套|风衣|羊绒|衬衫|毛衣|针织|成衣|夹克|裙|裤|jacket|cardigan|coat|sweater|cashmere|tweed",
    "glasses": r"眼镜|墨镜|镜片|镜框|镜架|镜腿|太阳镜|夹片|glasses|eyewear|sunglass|lenses",
    "accessory": r"皮带|腰带|围巾|丝巾|领带|\bbelt\b|scarf|scarves",
}

_INTENTS = {
    "care": r"酒精|湿布|防潮|存放|收藏|化学|溶剂|清洗|洗涤|雨天|防水|能泡|浸泡|干洗|清洗剂|alcohol|护理|收纳|处理|保存|收存|洗|脏|清洁|受潮|掉色|沾|染色|污|擦|发霉|潮湿|淋雨|收起来|打理|干燥|划痕|保管|擦拭|clean|care|stain|storage|store|protect|wash",
    "sizing": r"大小|厚度|多大|多[厚宽长高]|尺寸|规格|尺码|穿几码|号码|选码|试穿|脚背|合脚|脚感|毫米|厘米|表径|怎么量|size|measure|sizing|\bfit\b|length|dimensions",
    "materials": r"皮质|材质|材料|什么皮|用料|成分|面料|质地|皮料|手感|纹理|material|fabric|made (?:of|from)|leather",
    "craft": r"工艺|结构|缝线|缝法|针脚|制作|编织|stitch|technique|craft|sewn",
    "history": r"起源|由来|哪年|诞生|年份|生产年|为什么叫|历史|故事|年代|year|histor|originated",
    "service": r"维修|修理|翻新|换底|保养|售后|返厂|抛光|service|repair|polish",
    "evidence": r"证书|真假|真伪|鉴定|报告|核验|证据|证明|真品|假货|authentic|certificate|report|fake|genuine",
}

COMPARE = re.compile(
    r"区别|差[在异别]|怎么分|有何不同|哪[个款只种双一]|哪个好|更[耐合适轻重贵大好]|"
    r"比较|对比|对照|二选一|区分|两[种者款个双只]|分别|和.+比|与.+比|"
    r"\b(?:vs\.?|versus|difference|differ|compare|choose|which)\b",
    re.I,
)


def categories(text):
    return [name for name, pattern in CATEGORY.items() if re.search(pattern, normalize(text))]


def topics(text):
    return [k for k, pattern in _INTENTS.items() if re.search(pattern, normalize(text))]


def _field_terms(row):
    forms = [row["title"], row["entity"], *row["aliases"], *row["queries"]]
    forms.extend(row.get("guide", {}).get("keys", []))
    forms.extend(row.get("signals", {}).get("names", []))
    anchors = row.get("locators", {})
    forms.extend(anchors.get("names", []))
    forms.extend(anchors.get("codes", []))
    more = row.get("en")
    if more:
        forms.append(more["title"])
    return forms




@dataclass
class Match:
    row: dict
    score: float
    lexical: float
    coverage: float
    neural: float
    exact: bool
    mention: tuple[int, int] | None

    @property
    def id(self):
        return self.row["id"]

    @property
    def category(self):
        return self.row["category"]

    def usable(self):
        return bool(
            self.exact or self.mention
            or self.lexical >= .46
            or self.lexical >= .34 and self.score >= .49 and self.coverage >= .21
            or (self.lexical >= .24 and self.coverage >= .4 and self.score >= .31)
            or (self.lexical >= .14 and self.neural >= .55 and self.coverage >= .24)
        )


class Index:
    """Accumulate only overlapping postings. Score ceilings keep weak guesses out."""

    def __init__(self, rows, encoder=None):
        self.rows = {r["id"]: r for r in rows}
        self.encoder = encoder
        self.locators = Locators(rows)
        self.postings = defaultdict(list)
        self.forms = defaultdict(set)
        self.references = defaultdict(set)
        self.tokens = {}
        self.mentions = {}
        self.cues = {}
        df = Counter()
        for row in rows:
            key = row["id"]
            fields = _field_terms(row)
            self.forms[key].update(map(compact, fields))
            signals = row.get("signals", {})
            self.cues[key] = sorted(set(map(compact, signals.get("cues", []))), key=lambda s: (-len(s), s))
            refs = [row["entity"], *row["aliases"], *row.get("guide", {}).get("keys", []),
                    *signals.get("names", []), *row.get("locators", {}).get("names", []),
                    *row.get("locators", {}).get("codes", [])]
            for phrase in refs:
                for unit in words(phrase):
                    if (unit.isascii() and len(unit) >= 4 and
                            (unit.isalpha() or any(c.isdigit() for c in unit))):
                        self.references[unit].add(key)
                self.references[compact(phrase)].add(key)
            facts = [*row["facts"], row["advice"]]
            if "en" in row:
                facts.extend(row["en"]["facts"])
            terms = set(tokens(" ".join(fields + facts)))
            df.update(terms)
            self.tokens[key] = terms
        self.idf = {k: 1 + math.log((len(rows) + 1) / (n + 1)) for k, n in df.items()}
        for key, row in self.rows.items():
            fields = [(s, 1.) for s in _field_terms(row)]
            for page in (row, row.get("en", {})):
                fields.extend((s, .79) for s in page.get("facts", []))
                if page:
                    fields.append((page["advice"], .68))
            for i, (s, boost) in enumerate(fields):
                for word, weight in vectorize(s, self.idf).items():
                    self.postings[word].append((key, i, weight * boost))
        for alias, owners in self.references.items():
            if len(alias) < 2:
                continue
            strong = {k for k in owners if alias in self.forms[k]}
            if strong:
                self.mentions[alias] = strong
            elif alias.isascii() and len(alias) >= 5 and any(c.isdigit() for c in alias):
                self.mentions[alias] = owners

    def cue(self, case_id, text):
        remaining = compact(text)
        weight = 0.
        for phrase in self.cues[case_id]:
            if phrase and phrase in remaining:
                remaining = remaining.replace(phrase, " ")
                weight += min(1., len(phrase) * (.24 if phrase.isascii() else .5))
        return min(2., weight)

    def rank(self, text, *, prior=(), allow=()):
        key_text = compact(text)
        clean = normalize(text)
        vec = vectorize(text, self.idf)
        bare = vectorize(text)
        present = sum(bare[token] ** 2 for token in vec)
        scores = defaultdict(Counter)
        for term, query_weight in vec.items():
            for key, field, feature_weight in self.postings[term]:
                scores[key][field] += feature_weight * query_weight
        mentions = {}
        _, boundaries = _flat_and_bounds(clean)
        for word, owners in self.mentions.items():
            if word not in key_text:
                continue
            location = next(occurs(key_text, boundaries, word), None)
            if not location:
                continue
            pos = location[0]
            for owner in owners:
                if len(word) > mentions.get(owner, (-1, -1))[1]:
                    mentions[owner] = (pos, len(word))
        prediction = self.encoder.predict(text) if self.encoder else Prediction({}, {}, {}, 0.)
        hints, intents = categories(text), topics(text)
        results = []
        for key, row in self.rows.items():
            if allow and row["category"] not in allow:
                continue
            lexical = max(scores[key].values(), default=0.) * (.45 + .55 * math.sqrt(present))
            overlap = sum(v * v for k, v in vec.items() if k in self.tokens[key]) * present
            net = prediction.cases.get(key, 0.) * math.sqrt(prediction.coverage)
            score = (.79 * lexical + .21 * overlap + .26 * net)
            if hints:
                score += .09 if row["category"] in hints else -.15
            if intents and row["topic"] in intents:
                score += .035
            if self.cues[key]:
                score += .12 * self.cue(key, key_text)
            score += .025 * prediction.categories.get(row["category"], 0.)
            score += .015 * prediction.topics.get(row["topic"], 0.)
            if row.get("locators") and (key in mentions or key in prior or lexical > .085):
                score += min(.17, .058 * self.locators.strength(key, text))
            if key in prior:
                score += .045
            if key in mentions:
                score += .43 + min(.1, .009 * mentions[key][1])
            exact = key_text in self.forms[key]
            if exact:
                score += 1.45
            results.append(Match(row, score, lexical, overlap, net, exact, mentions.get(key)))
        return sorted(results, key=lambda r: (-r.score, r.id))

