"""Bounded conversational reference resolution. The caller owns the history."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .language import compact, english, normalize
from .retrieval import COMPARE, categories, topics

AUTH = re.compile(
    r"真假|真伪|正品|真品|真货|保真|真迹|仿冒|假[货包表鞋的]|仿[品货包]|赝品|高仿|是[不]?是真|是真的吗|"
    r"真不真|是假的|假不假|这是真的吗|是否为真|能保真|保真吗|鉴别真|辨真|鉴定一下|鉴定下|断真|几成真|一眼真|"
    r"\b(authentic(?:ate|ation|ity)?|fake|counterfeit|legit|replica|genuine|real (?:or|deal))\b", re.I)
MONEY = re.compile(
    r"多少钱|什么价|售价|市价|行情|报价|涨价|价格|估值|估价|值钱|值不值|值多少|保值|"
    r"回收价|入手价|公价|专柜价|投资|升值|跌价|"
    r"\b(how much (?:does|is|would|can|could|for)|prices?|resale|worth|valuation|investment)\b", re.I)
CURRENT = re.compile(r"有货吗|现在有货|实时库存|今天有货|还在卖|现货|哪里有卖|in stock|stock today|available now", re.I)
PHOTO = re.compile(r"补拍|重拍|拍[摄照哪]|怎么拍|拍什么|照片不够|还缺[哪什]|要拍|角度|need photos|what to photograph|retake|which photos|pictures to take", re.I)
SOURCE = re.compile(r"出处|依据|链接|资料来源|从哪知道|哪查|哪里查|查证|哪里写|核对来源|官网地址|\bsources?\b|\breferences?\s*[.?!]*$|\bcite\b|where did you", re.I)
MORE = re.compile(r"说下去|多说|然后呢|再说|展开|详细|具体|更多|举例|接着|继续|还有呢|再讲|细说|more|go on|elaborate|details?|explain", re.I)
CORRECT = re.compile(r"说错|记错|改成|改一下|换成|换一个|换个|纠正|说的[是为]|问的[是为]|其实是|我指[的]?是|更正|i meant|i mean|instead|rather than", re.I)
FOLLOW = re.compile(r"^(那|这|它|他|她|此|还|有没|又|再|上[个面]|前[面者]|后[面者]|第[一二12]|另外|两个|两者|哪[个款种]|and |what about|how about|does it|what if|is it|can i|its |that |the (?:first|other|second)|which one)|[吗呢呀啊]$|它的|这款|那款|\b(?:it|that one|both|them|these|those)\b", re.I)
FIRST = re.compile(r"前者|第一[个款只件种条项双个]?|第1|左边那款|前一[个款只件双种条]|第一个|the first|former", re.I)
SECOND = re.compile(r"后者|第二[个款只件种条项双]?|第2|右边那款|后一[个款只件双种条]|另一个|the second|latter|other one", re.I)
THIRD = re.compile(r"第三[个款只件种条项双]?|第3|the third", re.I)


def corrected(question):
    """Drop a rejected referent while retaining a genuine negative question."""
    q = normalize(question).strip()
    replacement = re.search(
        r"(?:并?不是|并非|不说|不要|别看|不看|不问).{1,65}?(?:而是|[,，。 ]+(?:我说的是|我要问|是|看|问|换成|我指的是))(.+)$", q)
    if replacement:
        return replacement[1].strip()
    switched = re.search(
        r"(?:并?不是|并非|不用|不说|不问)[^,。;]{1,64}?(?:是|而是|换成|改说|改问)(.+)$|"
        r"(?:^|[ ,:])not\s+[^,]{1,80}?,\s*(?:i meant |but |it's |it is )?(.+)$", q)
    if switched:
        return (switched[1] or switched[2]).strip()
    q = re.sub(r"^(?:更正一下|记错了|改一下|说错了|更正)[, :]*(?:我想?问(?:的)?是?)?", "", q)
    hit = re.search(r"(?:我说的[是为]|我问的是|改成|换成|其实是|说错了[,， ]*|我指的是|i meant |i mean )(.+)", q)
    if hit:
        return hit[1].strip()
    return re.split(r"\s+(?:not|rather than|instead of)\s+|[,，]\s*不是(?!吗)", q)[0].strip() or q


@dataclass(frozen=True)
class Turn:
    rows: tuple
    lang: str
    mode: str
    order: tuple
    focus: str = ""
    alternatives: tuple = ()
    refs: tuple = ()
    position: int = -1
    aspect: str = ""


def _explicit(matches):
    """Choose a single topic for each non-overlapping named reference."""
    spans, result = [], []
    for item in sorted((m for m in matches if m.mention),
                       key=lambda m: (-m.mention[1], -m.score)):
        position, length = item.mention
        end = position + length
        if any(position < hi and end > lo for lo, hi in spans):
            continue
        spans.append((position, end))
        result.append(item)
    return sorted(result, key=lambda m: m.mention[0])


def _past(index, history, revision):
    if not history or not isinstance(history[-1], dict):
        return [], "", "zh"
    state = history[-1].get("state")
    if not isinstance(state, dict) or state.get("revision") != revision:
        return [], "", "zh"
    ids = state.get("order")
    if not isinstance(ids, list) or not all(isinstance(k, str) and k in index.rows for k in ids):
        return [], "", "zh"
    focus = state.get("focus")
    return ids[:3], focus if focus in ids else "", "en" if state.get("lang") == "en" else "zh"


def _pick(rows, lang, mode, ids=None):
    order = tuple(ids or (r["id"] for r in rows))
    return Turn(tuple(rows), lang, mode, order, rows[0]["id"] if len(rows) == 1 else "")


def full_category(q):
    return bool(re.fullmatch(
        r"(?:我想看|我有|看看|说说|了解|推荐|我想了解|我的|一个|一只|这只|这款|这件)?"
        r"(?:包|包包|手袋|皮包|手表|腕表|珠宝|鞋子?|眼镜|耳环|大衣|钱包|服装|行李箱|旅行箱|"
        r"bags?|shoes?|watches|a watch|wallet|jewell?ery)[?？。！!]*", q))


def _linked(index, source, matches, q, hints):
    """Change aspect only on an explicit edge between two related records."""
    related = index.rows[source].get("related", ())
    if not related:
        return None
    def relevance(key):
        return index.cue(key, q) + min(2., .8 * index.locators.strength(key, q))
    current = relevance(source)
    found = []
    for entry in matches:
        if entry.id not in related:
            continue
        if hints and entry.category not in hints:
            continue
        rate = relevance(entry.id)
        if rate and rate > current:
            found.append((rate, entry))
    if not found:
        return None
    found.sort(key=lambda pair: (-pair[0], -pair[1].score))
    return found[0][1]


def _resolve(index, question, history, revision, matches):
    old, active, prior_lang = _past(index, history, revision)
    q = corrected(question)
    lang = "en" if english(question) else "zh"
    if old and not re.search(r"[\u3400-\u9fff]|[a-z]{3}", question.casefold()):
        lang = prior_lang
    if not q:
        return Turn((), lang, "unknown", ())
    fixing = CORRECT.search(q) or q != normalize(question).strip()
    hints = categories(q)
    intent = topics(q)
    named = _explicit(matches)
    best = matches[0]
    two = bool(COMPARE.search(q))
    ranks = [m for m in matches if m.usable()]
    item = active or (old[0] if len(old) == 1 else "")
    order_number = next((i for i, pat in enumerate([FIRST, SECOND, THIRD])
                         if pat.search(q) or q.strip(" .?!。？") == str(i + 1)), None)

    if len(old) == 2 and active and re.search(
            r"另[一1]?[个款只件种双条]|另外那[个款只件]|the other(?: one)?\b", q, re.I):
        order_number = 1 - old.index(active)

    if not old and order_number is not None and not named and not best.exact and not best.usable():
        return Turn((), lang, "absent", ())
    if best.exact and (not two or len(named) < 2 or best.row["id"].startswith("demo-")):
        return _pick([best.row], lang, "detail")
    if len(named) >= 2 and (two or re.search(r"和|与|跟|、|[，,+]|以及|\band\b", q)):
        return _pick([m.row for m in named[:3]], lang, "compare")
    if len(named) >= 1:
        hit = named[0]
        if two and len(old) == 1 and hit.id not in old and re.search(r"跟它|和它|那跟|相比|to (?:it|that)|with (?:it|that)", q):
            return _pick([index.rows[old[0]], hit.row], lang, "compare")
        linked = _linked(index, hit.id, matches, q, hints)
        if linked and linked.category != hit.category and hit.category not in hints:
            options = (hit.id, linked.id)
            return Turn((), lang, "clarify", options, "", options)
        if linked and (hit.category not in hints or linked.category == hit.category):
            return _pick([linked.row], lang, "detail")
        if hints and hit.category not in hints and not two:
            if linked:
                return _pick([linked.row], lang, "detail")
            if not ("bag" in hints and "wallet" == hit.category):
                return Turn((), lang, "unknown", ())
        if len(hints) > 1 and linked and hit.category != linked.category:
            options = (hit.id, linked.id)
            return Turn((), lang, "clarify", options, "", options)
        return _pick([hit.row], lang, "detail")
    if old and order_number is not None and not fixing:
        if order_number < len(old):
            return _pick([index.rows[old[order_number]]], lang, "follow", old)
        return Turn((), lang, "absent", tuple(old), item)
    if fixing and old and hints and len(compact(q)) <= 8:
        same = [key for key in old if index.rows[key]["category"] in hints]
        if len(same) == 1:
            return _pick([index.rows[same[0]]], lang, "detail")
        linked = {k for prior in old for k in index.rows[prior].get("related", ())
                  if index.rows[k]["category"] in hints}
        if len(linked) == 1:
            return _pick([index.rows[next(iter(linked))]], lang, "detail")
    if old and fixing and item and not named and (intent or index.rows[item].get("related")):
        linked = _linked(index, item, matches, q, hints)
        if linked and index.locators.strength(linked.id, q) > 0:
            return _pick([linked.row], lang, "follow")
    if old and not fixing:
        compatible = [key for key in old if not hints or index.rows[key]["category"] in hints]
        refer = bool(FOLLOW.search(q) or MORE.search(q) or SOURCE.search(q))
        if re.search(r"(?:两款|两个|两者|都|分别|both|the two)", q) or two and refer:
            if len(compatible) > 1 and (refer or best.lexical < .34):
                return _pick([index.rows[k] for k in compatible], lang, "compare")
        chosen = item if item in compatible else (compatible[0] if len(compatible) == 1 else "")
        if chosen and (refer or len(compact(q)) <= 24 or intent):
            row = index.rows[chosen]
            linked = _linked(index, chosen, matches, q, hints)
            if linked and not SOURCE.search(q):
                return _pick([linked.row], lang, "follow")
            if (best.id == chosen or best.lexical < .28 or MORE.search(q)
                    or index.locators.strength(chosen, q) > 0
                    or hints and row["category"] in hints and len(compact(q)) <= 24 and best.lexical < .55
                    or SOURCE.search(q) or PHOTO.search(q) or AUTH.search(q)
                    or not hints and best.category != row["category"] and best.lexical < .56
                    or not hints and intent and best.lexical < .45):
                return _pick([row], lang, "follow", old)
        if len(compatible) > 1 and refer and not (ranks and best.lexical > .3):
            return Turn((), lang, "clarify", tuple(compatible), "", tuple(compatible))

    if (not named and len(compact(q)) <= 4 and not hints and not AUTH.search(q)
            and not PHOTO.search(q) and re.fullmatch(
                r"(?:怎么|如何|怎样|能否|能)?(?:清洗|保养|维修|护理|保存|收藏|修理|打理|清洁|水洗|防潮|干洗|去污|辨别|尺寸|材料)[？?]*", q)):
        return Turn((), lang, "unknown", ())
    if full_category(q):
        options = tuple(m.id for m in matches if m.category in hints)[:3]
        if len(options) > 1:
            return Turn((), lang, "clarify", options, "", options)
        if not options:
            return Turn((), lang, "unknown", ())
    if ranks and best.usable():
        rival = ranks[1] if len(ranks) > 1 else None
        if rival and best.score - rival.score < .04 and best.lexical < .46:
            options = (best.id, rival.id)
            return Turn((), lang, "clarify", options, "", options)
        return _pick([best.row], lang, "detail")
    return Turn((), lang, "unknown", ())



# A position and a catalog reference are different things. Two variants can
# share an article without sharing their specifications.
_OTHER_ITEM = re.compile(r"另(?:外)?[一1那]?[个款只件种双条]|the other(?: one)?\b", re.I)
_TOGETHER = re.compile(r"和|与|跟|还是|并列|对比|分别|相比|或者|及|、|[,+/&]|\b(?:and|or|vs|versus|against)\b")
_TINY = re.compile(r"^(?:那|且|而|还有|说说|看看)?(?:前者|后者|第[一二三123]|另(?:外)?[一1那]?|前一|后一)"
                   r"[个款只件种双条]?(?:怎么[样说])?[呢吗呀啊]?[?？。!！ ]*$|"
                   r"^(?:(?:and|how about|what about) )?(?:the )?(?:first|second|third|other|former|latter)(?: one)?[?!. ]*$")
_ASPECTS = (
    ("尺寸", r"规格|尺寸|大小|多大|长宽高|表径|\bsize\b|dimensions"),
    ("厚度", r"多厚|厚度|thickness|how thick"),
    ("链长", r"链长|链子.*长|chain length"),
    ("跟高", r"跟高|鞋跟|heel height|how high.*heel"),
    ("重量", r"轻重|轻了|哪个轻|谁轻|重量|多重|谁重|更轻|更重|重多少|多少克|几公斤|weigh|how heavy|heavier|lighter"),
    ("容量", r"容量|多少升|几升|更能装|capacity|litres?|liters?"),
    ("材质", r"面料|材质|什么皮|羊毛|驼毛|羊绒含量|成分|材料|用料|material|fabric|made of|camel hair"),
    ("里料", r"里料|内衬|内里|\blining\b"),
    ("机芯", r"机芯|movement|calib[er]"),
    ("防水", r"防水|water resist"),
    ("卡位", r"卡位|卡槽|card slot"),
    ("肩带", r"肩带|背带|shoulder strap"),
    ("存放", r"保存|收存|收纳|存放|收起来|store it|storage"),
    ("清洗", r"机洗|清洗|清洁|水洗|洗涤|washing|wash|clean"),
    ("年份", r"年代|哪年|年份|起源|最早|推出|首发|问世|when|year|earlier|history"),
)


def _previous_slots(history, old, focus, index):
    if not old:
        return (), -1, ""
    prev = history[-1]["state"]
    refs = prev.get("refs")
    if not isinstance(refs, list) or len(refs) != len(old):
        refs = [""] * len(old)
    safe = tuple(ref if isinstance(ref, str) and key in index.locators.codes.get(ref, {}) else ""
                 for key, ref in zip(old, refs))
    pos = prev.get("position")
    if not (type(pos) is int and 0 <= pos < len(old) and old[pos] == focus):
        pos = old.index(focus) if focus in old else -1
    aspect = prev.get("aspect")
    return safe, pos, aspect if aspect in [name for name, pattern in _ASPECTS] else ""


def _which(q, count, position):
    if _OTHER_ITEM.search(q):
        if count == 2:
            return 1 - position if position in (0, 1) else 1
        return count
    for i, pattern in enumerate((FIRST, SECOND, THIRD)):
        if pattern.search(q) or q.strip(" .?!。？") == str(i + 1):
            return i
    return None


def _anchored(index, anchors, matches, q, lang, aspect):
    items = []
    for hit in anchors:
        if any(hit.key == key for _, _, key in items):
            continue
        # Use the requested facet to distinguish articles about one model.
        ranked = [m for m in matches if m.id in hit.owners]
        if not ranked:
            return Turn((), lang, "unlisted", ())
        winner = max(ranked, key=lambda m: m.score + .4 * min(
            4., index.locators.strength(m.id, q.replace(hit.key, " "))))
        items.append((hit.begin, winner.row, hit.key))
    if not items:
        return None
    if COMPARE.search(q) or _TOGETHER.search(q):
        # A name can stand alongside a code. Do not add competing mentions
        # already covered by a reference or by its explicitly linked articles.
        owned = set().union(*(a.owners for a in anchors))
        for m in _explicit(matches):
            lo, length = m.mention
            if m.id in owned or any(lo < a.end and lo + length > a.begin for a in anchors):
                continue
            if any(other in owned for other in m.row.get("related", ())):
                continue
            items.append((lo, m.row, ""))
    items.sort(key=lambda item: item[0])
    if len(items) > 3:
        return Turn((), lang, "too-many", ())
    ids = tuple(row["id"] for _, row, _ in items)
    refs = tuple(key for _, _, key in items)
    return Turn(tuple(row for _, row, _ in items), lang, "compare" if len(items) > 1 else "detail",
                ids, ids[0] if len(ids) == 1 else "", refs=refs,
                position=0 if len(ids) == 1 else -1, aspect=aspect)


def resolve(index, question, history, revision):
    old, focus, prior_lang = _past(index, history, revision)
    previous_refs, previous_pos, last_aspect = _previous_slots(history, old, focus, index)
    q = corrected(question)
    lang = "en" if english(question) else "zh"
    if old and not re.search(r"[\u3400-\u9fff]|[a-z]{3}", question.casefold()):
        lang = prior_lang
    if not q:
        return Turn((), lang, "unknown", ())
    fixing = bool(CORRECT.search(question) or q != normalize(question).strip())
    anchors, unknown = index.locators.inspect(q)
    if unknown and index.locators.codes:
        return Turn((), lang, "unlisted", ())
    aspect = next((name for name, pattern in _ASPECTS if re.search(pattern, q)), "")
    selected = _which(q, len(old), previous_pos)
    if not aspect and _TINY.search(q):
        aspect = last_aspect
    matches = index.rank(q, prior=() if fixing else old)
    if anchors and old and compact(question) == anchors[0].key:
        lang = prior_lang
    if anchors:
        return _anchored(index, anchors, matches, q, lang, aspect)
    if old and selected is not None and not matches[0].exact and not fixing:
        if selected >= len(old):
            return Turn((), lang, "absent", tuple(old), focus, refs=previous_refs, position=previous_pos)
        if not _explicit(matches) or _TINY.search(q):
            uid = old[selected]
            return Turn((index.rows[uid],), lang, "follow", tuple(old), uid,
                        refs=previous_refs, position=selected, aspect=aspect)
    if old and previous_pos >= 0 and not fixing and not _explicit(matches):
        if len(old) == 1 or (not COMPARE.search(q) and not re.search(r"两[个款者只]|都|分别|\bboth\b", q)):
            uid = old[previous_pos]
            token = previous_refs[previous_pos]
            same_model = index.locators.codes.get(token, {})
            if token and len(same_model) > 1 and not SOURCE.search(q):
                candidates = [m for m in matches if m.id in same_model]
                target = max(candidates, key=lambda m: m.score + .35 * index.locators.strength(m.id, q))
                if (target.id != uid and index.locators.strength(target.id, q) >
                        index.locators.strength(uid, q) and not categories(q)):
                    fresh = list(old)
                    fresh[previous_pos] = target.id
                    return Turn((target.row,), lang, "follow", tuple(fresh), target.id, refs=previous_refs,
                                position=previous_pos, aspect=aspect)
    result = _resolve(index, question, history, revision, matches)
    ids = result.order
    pos = ids.index(result.focus) if result.focus and result.focus in ids else -1
    refs = ("",) * len(ids)
    if not fixing and old and tuple(old) == ids and result.mode in {"compare", "follow", "absent"}:
        refs = previous_refs
        if result.focus == focus:
            pos = previous_pos
    if result.mode == "follow" and len(ids) == 1 and old and previous_pos >= 0:
        previous = previous_refs[previous_pos]
        if result.focus in index.locators.codes.get(previous, {}):
            refs = (previous,)
    return replace(result, position=pos, refs=refs, aspect=aspect)

