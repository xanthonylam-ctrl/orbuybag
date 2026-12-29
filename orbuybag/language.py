"""Small, shared text features for retrieval and supervised learning."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

# Only fold for search. Always present the original strings and model numbers.
_FOLD = dict(pair for pair in """
個个 錢钱 錶表 鏡镜 帶带 袋袋 質质 檢检 辨辨 歷历 時时 間间 簡简
識识 隻只 貨货 賣卖 買买 與与 鑽钻 鑑鉴 鑒鉴 真真 偽伪 點点 鬆松
驗验 證证 實实 紋纹 顆颗 鏈链 鎖锁 銀银 針针 細细 織织 號号 標标
會会 認认 雙双 長长 規规 護护 養养 濕湿 潤润 著着 後后 內内 這这
還还 請请 講讲 價价 膠胶 釦扣 藝艺 類类 門门 別别 為为 舊旧 變变
對对 應应 選选 兩两 對对 比比 較较 哪哪 幾几 樣样 黃黄 綠绿 藍蓝
紅红 絲丝 緞缎 絨绒 師师 產产 輕轻 畫画 據据 風风 樹树 磨磨 損损
處处 華华 結结 愛爱 馬马 爾尔 歐欧 勞劳 萬万 龍龙 奧奥 麗丽 蘭兰
寶宝 璣玑 達达 義义 漢汉 亞亚 專专 購购 檔档 廠厂 鋼钢 機机 維维
與与 給给 碼码 繩绳 鈕钮 轉转 鉑铂 鈦钛 輪轮 開开 關关 發发 鈴铃
讀读 顯显 問问 來来 說说 帳帐 擇择 縫缝 該该 從从 見见 體体 過过
險险 經经 線线 圖图 潔洁 夠够 燈灯 鍊链 裡里 還还 讓让 裝装 夾夹
搖摇 調调 適适 懷怀 學学 檯台 層层 油油 邊边 乾干 種种 記记 聞闻
縮缩 題题 連连 貴贵 參参 數数 爛烂 資资 嗎吗 貝贝 黴霉 顏颜 髮发
幫帮 稱称 塊块 備备 條条 張张 詳详 製制 識识 歲岁 夥伙 歡欢 遠远
漿浆 鑲镶 齊齐 運运 綜综 殼壳 響响 閃闪 額额 負负 褲裤 隱隐 張张
閒闲 語语 誤误 組组 獨独 現现 緊紧 區区 閱阅 禮礼 啲的 計计 壓压
壞坏 清清 觸触 純纯 書书 錯错 飾饰 報报 設设 於于 誰谁 無无 效效
濾滤 滿满 襯衬 確确 說说 賞赏 偵侦 終终 筆笔 電电 薦荐 優优
驗验 顆颗 磚砖 覺觉 罕罕 瑪玛 薄薄 漲涨 遲迟 背背 緩缓 譯译
""".split())
_TABLE = str.maketrans(_FOLD)
_LATIN = re.compile(r"[a-z0-9]+(?:[./-][0-9a-z]+)*|[\u3400-\u9fff]+")
_COMMON = frozenset(
    "a an all and are as can could do does for from get have how i in is it its me my of "
    "on or please should tell that the there these they this to was what when where which "
    "why with would you your about any if like vs by more s t".split()
)
_LIGHT = frozenset("你我你的了吧请们这有一下想可吗能怎样呀呢是有不在和那要看什么来帮好也说里去能很只上个会哪个么跟还给")
_FILL = re.compile("能不能|能否|想请教|想问下|怎么回事|怎么|如何|什么|可以|哪个|哪些|麻烦|请问|帮我|告诉我|一下|那种|这款|这个|那个|有没有|不一样|不太懂|为什么|有啥|是啥|的话|我想知道|我想问|区别|不同|说说|比较|对比")
_REPLACEMENTS = (
    ("點樣", "怎样"), ("點解", "为什么"), ("邊隻", "哪种"), ("唔係", "不是"),
    ("係咪", "是不是"), ("可唔可以", "可以"), ("有冇", "有没有"),
    ("邊個", "哪个"), ("邊款", "哪款"), ("點睇", "怎么看"), ("點揀", "怎么选"),
    ("包包", "包"), ("幫手", "帮我"),
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    for source, target in _REPLACEMENTS:
        text = text.replace(source, target)
    return text.translate(_TABLE)


def compact(text: str) -> str:
    return "".join(ch for ch in normalize(text) if ch.isalnum())


def words(text: str) -> list[str]:
    return _LATIN.findall(normalize(text))


def english(text: str) -> bool:
    return not re.search(r"[\u3400-\u9fff]", text) and bool(re.search(r"[a-zA-Z]{2}", text))


def tokens(text: str) -> Counter[str]:
    """Keep spelling, CJK substrings, and item codes as separate evidence."""
    features: Counter[str] = Counter()
    normalized = _FILL.sub(" ", normalize(text))
    for word in _LATIN.findall(normalized):
        if word[0].isascii():
            if word in _COMMON:
                continue
            features["w" + word] += 1
            flat = re.sub(r"[^a-z0-9]", "", word)
            if flat != word:
                features["w" + flat] += 1
                for part in re.split(r"[-./]", word):
                    if len(part) > 2:
                        features["w" + part] += 1
            if len(flat) > 3:
                for i in range(len(flat) - 2):
                    features["s" + flat[i:i + 3]] += 1
            continue
        for size, prefix in [(1, "c"), (2, "b"), (3, "t")]:
            for pos in range(len(word) - size + 1):
                chunk = word[pos:pos + size]
                if all(ch in _LIGHT for ch in chunk):
                    continue
                features[prefix + chunk] += 1
    return features


def feature_weight(feature: str, frequency: int) -> float:
    multiplier = {"c": .55, "b": 1.45, "t": 1.24, "s": .62, "w": 2.15}[feature[0]]
    return multiplier * (1 + math.log(min(frequency, 3)))


def vectorize(text: str, idf: dict[str, float] | None = None) -> dict[str, float]:
    """Unit-length sparse vector. Fit IDFs on training records only."""
    freq = tokens(text)
    weights = {key: feature_weight(key, n) * (1 if idf is None else idf.get(key, 0))
               for key, n in freq.items()}
    length = math.sqrt(sum(x * x for x in weights.values())) or 1
    return {key: x / length for key, x in weights.items() if x > 0}


def similarity(first: dict[str, float], second: dict[str, float]) -> float:
    if len(first) > len(second):
        first, second = second, first
    return sum(x * second.get(key, 0) for key, x in first.items())

