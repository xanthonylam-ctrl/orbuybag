"""Compose answers from bounded evidence and preserve source attribution."""
from __future__ import annotations

import re

from .facts import scoped_facts, detail_strength
from .measure import compare as compare_numbers
from .context import AUTH, CURRENT, MONEY, MORE, PHOTO, SOURCE, corrected
from .language import compact, english, normalize, similarity, vectorize
from .retrieval import categories, topics

_HELP = re.compile(
    r"^(hi|hello|hey|help|how do i start|what can you do|who are you|"
    r"你(好|是谁|能(做|干)什么|能干嘛|能做啥|会什么)|您好|在吗|有什么功能|帮[助忙]|能做什么|介绍一下你自己|怎么用|开始|嗨)[！!?？ 。.]*$", re.I)
_THANKS = re.compile(r"^(?:好的?|谢谢[你啦]?|明白了|收到|谢了|thank you|thanks|ok|懂了)[！!？? 。.]*$", re.I)
_SENSITIVE = re.compile(r"密码|验证码|银行卡号|身份证号码?|密码重置|password|one.time code|credit card number", re.I)
_OTHER = re.compile(r"写代码|写首诗|天气|股票|选举|足球|程序报错|天气预报|weather|python code|stock market|politics", re.I)
_MISSING_PHOTO = re.compile(r"(看|凭|根据|从|按|图上|帮忙).{0,8}(这[张个几些]|我[发传]的)?(图片|照片|图上|张图|实拍)|看图|这张图|图中|这照片|in (?:this|the|my) (?:photo|image)|look at (?:my|this|the) (?:photo|image)", re.I)
_LOOK = {
    "bag": ("正面全形、两侧和底角，再拍提手根部、开合和内里。磨损处用一张中景说明位置。",
            "Show the whole front, both sides and base corners, then the handle joins, closure and lining. Include a wider view around each detail."),
    "shoe": ("两只鞋同向平放，拍鞋面、外底、后跟和内侧尺码标。再补一张磨损处连着鞋边的近照。",
             "Align the pair and show the uppers, soles, heels and inside sizing marks. Include the edge in any close-up of wear."),
    "watch": ("先拍正对表盘的清晰图，再拍表侧、表耳、表扣和外底盖。不要为拍照自行开盖，遮住完整序列号。",
              "Show the dial head-on, then the case side, lugs, clasp and exterior case back. Keep the watch closed and cover the full serial number."),
    "jewelry": ("先拍整件，再用柔和侧光拍镶口、接合处、扣头和印记。拍成对饰品时让两件处在相同光线下。",
                "Start with the whole piece, then use soft side light for settings, joins, closures and marks. Keep paired pieces in the same light."),
    "wallet": ("拍开合两面、空卡槽、内折和四角，取出卡片及证件。", "Photograph both sides, empty slots, folds and corners. Remove personal cards first."),
    "apparel": ("拍正反全长、肩线、里料、成分和洗护标，再补袖口及下摆。", "Show the full front and back, shoulders, lining, fiber and care labels, cuffs and hem."),
    "luggage": ("拍箱体正面、两个侧面、底轮与拉杆。查看接地时镜头要与地面齐平。", "Show the shell, both sides, wheel mounts and handle. For wheel contact, shoot from floor level."),
    "glasses": ("拍镜框正面、铰链和两侧镜腿内侧的型号与尺寸，避免灯光遮住字样。", "Show the frame straight on, both hinges, and model and size marks inside the temples without glare."),
    "accessory": ("拍完整轮廓、正反面、边缘、接合与扣件，并说明尺寸。", "Show the outline, front, back, edges and closures. Include dimensions."),
    "general": ("先拍整体，再拍有疑问的局部，留一张中景把两者连起来。遮住姓名、住址和完整编号。",
                "Start with the whole item, then show the detail and a wider view that connects them. Cover names, addresses and full serial numbers."),
}


def photo_advice(category, en):
    return _LOOK.get(category, _LOOK["general"])[int(en)]


def _name(row, en):
    guide = row.get("guide", {})
    return guide.get("en" if en else "zh") or (row["en"]["title"] if en and "en" in row else row["entity"])


def _point(row, en):
    content = row.get("en", row) if en else row
    key = "point_en" if en else "point"
    return row.get("guide", {}).get(key, content["facts"][0])


def _suggest(rows, en, count=3, skip=""):
    result = []
    for row in rows:
        options = [q for q in row["queries"] if english(q) == en and compact(q) != compact(skip)]
        if options:
            result.append(options[0])
        if len(result) >= count:
            break
    return result


def welcome(rows, demo, en):
    if en:
        text = ("This offline demo uses fictional cases. Try comparing two pieces, then ask what to check next."
                if demo else "I can compare designs, explain materials and walk through care or evidence. Tell me the model, material or detail you have in mind.")
    else:
        text = ("这是离线演示，用虚构案例练习观察和比较。选一个问题开始，再接着问细节。"
                if demo else "我能比较款式、解释用料与工艺，也能帮你判断保养前要先确认什么。告诉我想看的款式或遇到的问题就好。")
    first = {}
    for row in rows:
        first.setdefault(row["category"], row)
    selected = [first[c] for c in ("bag", "jewelry", "watch", "shoe", "apparel", "luggage") if c in first]
    return text, _suggest(selected or rows, en)


def _price_auth(q, en):
    limits = []
    if AUTH.search(q):
        limits.append(
            "I can't confirm authenticity from a photo, a mark or a matching code. Check the item's provenance, reconcile the documents and have the object examined in person before relying on a verdict." if en else
            "照片、刻印或编号吻合都不足以判定真伪。先核对实物、来源和凭证能否相互印证，需要定论时再做实物检验。")
    if MONEY.search(q):
        limits.append(
            "I don't have live transactions. Compare completed sales for the same reference, material, condition, accessories, date and region. Separate asking prices from sale prices." if en else
            "我没有实时成交记录，无法给出当前报价或保值承诺。可按同款号、材质、成色、附件、地区和成交日期比较，挂牌价要和成交价分开看。")
    if CURRENT.search(q):
        limits.append(
            "I can't check live stock. Ask the store about the exact reference, color and size." if en else
            "我不能查询即时库存。可用准确款号、颜色和尺寸向门店核实。")
    return limits


_CHEM = re.compile(r"酒精|消毒液|丙酮|洗甲水|漂白|除胶剂|alcohol|bleach|acetone", re.I)
_LOCK = re.compile(r"店里能|[去到]柜台|代购|专卖店|能退|接受退|允许换|店铺政策|store policy|return policy", re.I)
_STORAGE = re.compile(r"怎么收|收起来|存放|存放条件|长期保存|how (?:do i|to) store", re.I)


def _display_ref(row, code):
    return next((s for s in row.get("locators", {}).get("codes", []) if compact(s) == code), "")


def _short(row, text, en, code, specific):
    data = row.get("en", row) if en else row
    name = _display_ref(row, code) or _name(row, en)
    if code or detail_strength(row, text, code) > 0:
        positions = scoped_facts(row, text, code, brief=True)
        takeaway = (" " if en else "").join(data["facts"][i] for i in positions)
        if takeaway:
            return name, takeaway
    if specific and "locators" in row:
        focus = ("I can't confirm that detail. " if en else "这一项还缺少明确依据。")
        return name, focus + _point(row, en)
    return name, _point(row, en)


def _per_case(row, text, en, follow, source_only, code="", aspect=""):
    content = row.get("en", row) if en else row
    if source_only and row["sources"]:
        return ("See the linked references for " + _name(row, en) + ". " if en else "下面列出" + _name(row, en) + "的核对来源。") + content["limit"]
    if not row["sources"]:
        intro = "Fictional example · " if en else "虚构案例 · "
        steps = [*content["facts"], content["advice"], content["limit"]]
        if follow:
            if re.search(r"why|reason|为什么|原因|怎么回事", text):
                steps = [steps[0], steps[-1]]
            elif re.search(r"怎么|如何|先|接着|下一步|再|试|next|how|step", text):
                steps = [content["facts"][-1], content["advice"]]
            else:
                steps = [content["advice"], content["limit"]]
        return intro + content["title"] + "\n" + (" " if en else "").join(steps)
    # Preserve the fact order where a sentence depends on a preceding one.
    locations = scoped_facts(row, text, code)
    facts = [content["facts"][i] for i in locations]
    if not facts:
        return "I don't have a matching specification." if en else "这份资料没有列明对应款号的规格。"
    named = _name(row, en)
    topic = topics(text)
    if _LOCK.search(text):
        return ("I can't confirm a store's policy. Ask that specific store what documents it accepts and which services it offers." if en else
                "这项门店政策我无法确认。建议先向目标门店核实受理范围、所需凭证和办理条件。")
    if _CHEM.search(text) and not any(_CHEM.search(s) for s in facts):
        return (f"For {named}, I can't verify that this product is safe to use. Hold off on applying it. " if en else
                f"针对{named}，我没有依据确认这种清洁剂适用，先别试擦。") + content["advice"]
    if follow and _STORAGE.search(text) and not any(
            re.search("存放|保存|收纳|收存|收起|储存|storage|store", part, re.I)
            for part in [*facts, content["advice"]]):
        return (f"I don't have a storage procedure for {named}. " if en else
                f"现有资料没有给出{named}的具体收存步骤。") + content["limit"]
    strength = detail_strength(row, text, code)
    if follow and not strength and not aspect and not MORE.search(text) and not topic and not (SOURCE.search(text) or AUTH.search(text)):
        if re.search(r"注意|核对|怎么做|怎么办|接下来|怎么选|为什么|下一步|how|next", text, re.I):
            return f"{named}\n{content['advice']}\n\n{content['limit']}"
    if aspect and "locators" in row and not strength and not MORE.search(text) and not (aspect == "材质" and row["topic"] == "materials"):
        # An exact linked field can be present in the source sentence even
        # when a short, reviewed tag is missing.
        if not any(aspect in row["facts"][i] for i in locations):
            if en:
                return f"I can't verify that detail for {named} in the material I have. {content['limit']}"
            return f"现有资料没有明确说明{named}的这项细节。{content['limit']}"
    compatible = row["topic"] == "care" and "保养" in text
    if not compatible and not strength and topic and row["topic"] not in topic and not AUTH.search(text):
        query = vectorize(text)
        supported = max((similarity(query, vectorize(part)) for part in facts + [content["advice"]]), default=0.)
        if supported < .13 and topic[0] in {"care", "service", "sizing", "materials"}:
            if en:
                return f"For {named}, I can't verify that specific point from the current material. {_point(row, True)}\n\n{content['limit']}"
            return f"关于{named}，现有资料无法确认你问的这个细节。能核实的是，{_point(row, False)}\n\n{content['limit']}"
    opening = (" ".join(facts) if en else "".join(facts))
    if (strength or code) and not MORE.search(text) and "locators" in row:
        values = scoped_facts(row, text, code, brief=True)
        if values:
            core = (" " if en else "").join(content["facts"][i] for i in values)
            # Keep scope limitations visible, including on short follow-ups.
            fields = [core]
            if row["topic"] in {"care", "evidence", "service"} or "care" in topic or "service" in topic:
                fields.append(content["advice"])
            fields.append(content["limit"])
            return "\n\n".join(dict.fromkeys(fields))
    if follow and MORE.search(text):
        return f"{content['advice']}\n\n{opening}\n\n{content['limit']}"
    return f"{opening}\n\n{content['advice']}\n{content['limit']}"


def respond(index, text, turn, revision, demo, photos):
    """Render one plain-text answer without persisting a conversation."""
    q = normalize(text).strip()
    en = turn.lang == "en"
    rows = list(index.rows.values())
    selected = list(turn.rows)
    mode = turn.mode
    order, focus = list(turn.order), turn.focus
    lead = _price_auth(q, en)
    scoped = corrected(q)
    evidentiary = scoped + (" " + turn.aspect if turn.aspect else "")
    pos = turn.position
    refs = list(turn.refs)
    code = refs[pos] if 0 <= pos < len(refs) else ""
    followups = []
    sources = []
    if _SENSITIVE.search(q) or _OTHER.search(q):
        mode, selected, order, focus = "off-topic", [], [], ""
        lead = ["I can help with luxury goods. Please keep passwords, verification codes and private account details out of the conversation." if en else
                "我主要回答奢侈品相关问题。请不要在对话里提供账号密码、验证码或完整证件信息。"]
        if not _SENSITIVE.search(q):
            lead = ["This assistant covers luxury goods. Please ask about an item or material." if en else
                    "我的专长是奢侈品，可以问具体的款式、材质或保养问题。"]
    if _HELP.fullmatch(q):
        selected, order, focus, mode = [], [], "", "intro"
        body, followups = welcome(rows, demo, en)
    elif _THANKS.fullmatch(q):
        selected, mode = [], "thanks"
        body = "You're welcome." if en else "不客气。"
    elif not q and photos:
        body = ""
    elif lead and (MONEY.search(q) or CURRENT.search(q)) and not AUTH.search(q):
        selected = []
        mode = "boundary"
        body = ""
    elif mode == "off-topic":
        body = ""
    elif turn.alternatives:
        options = [index.rows[k] for k in turn.alternatives]
        body = ("Which did you mean?" if en else "你想了解哪一项？") + "\n" + "\n".join(
            f"{n}. {_name(item, en)}" for n, item in enumerate(options, 1))
        followups = _suggest(options, en)
    elif mode == "unlisted":
        body = ("I couldn't match that exact reference. I won't substitute a similar model. Please check the full product reference and brand. Omit personal serial numbers." if en else
                "没有核到完全一致的款号，不能套用相近款的规格。请核对品牌、完整商品款号和后缀，无需提供实物的唯一序列号。")
    elif mode == "too-many":
        body = ("Please compare two or three pieces at a time." if en else "一次先比较两到三件，我会按你说的顺序逐项核对。")
    elif mode == "absent":
        body = "Which one? Please use a name or reference." if en else "刚才没有对应这个序号的项目。你说的是哪一款？"
    elif not selected:
        hints = categories(q)
        pool = [r for r in rows if r["category"] in hints]
        if PHOTO.search(q):
            body = photo_advice(hints[0] if len(hints) == 1 else "general", en)
        elif lead or photos:
            body = ""
        elif demo:
            body = ("I couldn't match this to a fictional case in the offline demo. Try a question below." if en else
                    "当前离线演示没有匹配到这个问题。可以换个说法，或选下面的虚构案例。")
        elif pool:
            body = ("What is the exact model or material, and which detail matters most?" if en else
                    "能补充具体的款名或材质，以及最想确认的细节吗？")
        else:
            body = ("I don't have enough evidence for this. Please give the category and model or describe the detail." if en else
                    "现有资料还不能回答这个问题。可以说说品类、款名或最想弄清的一处细节。")
        followups = _suggest(pool, en) if pool else welcome(rows, demo, en)[1]
    elif mode == "compare":
        paragraphs = []
        if demo:
            paragraphs.append("Fictional examples" if en else "虚构案例")
        differences = compare_numbers(selected, refs, evidentiary, en)
        if differences:
            paragraphs.append("\n".join(differences))
        if not differences and not demo and all(r["category"] in {"bag", "luggage", "wallet"} for r in selected) and re.search(r"谁更大|哪个.*(?:大|装|重|长)|更能装|which.*(?:bigger|fits more|larger)", q):
            paragraphs.append("To compare capacity, use the exact sizes and the same items inside each piece." if en else
                              "只看系列名还比不出容量，需要两款的具体尺寸。可以用同一组随身物件试装，看看开合是否自然。")
        for i, row in enumerate(selected, 1):
            key = refs[i - 1] if i <= len(refs) else ""
            title, message = _short(row, evidentiary, en, key, turn.aspect)
            scope = row.get("locators", {}).get("codes", [])
            if differences and not key and len(scope) == 1 and compact(scope[0]) not in compact(title):
                title += f" · {scope[0]}"
            paragraphs.append(f"{i}. {title}\n{message}")
        if not demo:
            limits = list(dict.fromkeys((r.get("en", r) if en else r)["limit"] for r in selected))
            if (turn.aspect or AUTH.search(q) or _CHEM.search(q) or "care" in topics(q)) and limits:
                paragraphs.append((" " if en else "").join(limits))
        if len(selected) == 2:
            followups = (["Tell me more about the first one", "And the second one?"] if en else
                         ["第一个再展开讲讲", "第二个呢？"])
        body = "\n\n".join(paragraphs)
    else:
        row = selected[0]
        body = _per_case(row, evidentiary, en, mode == "follow", SOURCE.search(scoped), code, turn.aspect)
        if PHOTO.search(q):
            body = photo_advice(row["category"], en) + "\n\n" + (row.get("en", row) if en else row)["advice"]
        other = [r for r in rows if r["category"] == row["category"] and r["id"] != row["id"]]
        followups = _suggest([row, *other], en, skip=text)
    if not photos and _MISSING_PHOTO.search(q) and not PHOTO.search(q):
        lead.insert(0, "I don't have an image in this turn. Attach it here if you'd like me to inspect it." if en else
                    "这轮没有收到图片。如需看实物细节，请在当前这条消息附图。")
    seen = set()
    for row in selected:
        for source in row["sources"]:
            if source["url"] not in seen:
                seen.add(source["url"])
                sources.append({k: source[k] for k in ("title", "url")})
    if demo and body and selected and not ("Fictional" in body or "虚构" in body):
        body = ("Fictional example\n" if en else "虚构案例\n") + body
    state = {"revision": revision, "order": order, "focus": focus, "lang": turn.lang,
             "refs": refs if len(refs) == len(order) else [""] * len(order),
             "position": pos if 0 <= pos < len(order) else -1, "aspect": turn.aspect if order else ""}
    return {"answer": "\n\n".join(p for p in [*lead, body] if p),
            "sources": sources, "state": state, "suggestions": followups,
            "images": [], "mode": mode}

