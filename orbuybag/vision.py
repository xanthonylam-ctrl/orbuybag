"""Optional offline photo observations. Never identify a brand or a person."""
from __future__ import annotations

import hashlib
import math
from pathlib import Path

from .answer import photo_advice
from .catalog import CATEGORIES
from .machine import choose
from .retrieval import categories

_REASON = {
    "blur": ("疑似模糊", "Possible blur"),
    "glare": ("疑似反光", "Possible glare"),
    "dark": ("暗部待核", "Check shadows"),
}
_TIP = {
    "blur": ("稳住相机，轻点标出的部位对焦，补一张近照。", "Steady the camera and focus on the marked area."),
    "glare": ("关掉闪光灯，改变光线角度再拍同一处。", "Turn off the flash and move the light to one side."),
    "dark": ("用柔和的侧光补拍暗处，保留原图。", "Add gentle side lighting and keep the original photo."),
}
_VIEW = {
    "front": ("正面", "front"), "back": ("背面", "back"), "side": ("侧面", "side"),
    "inside": ("内部", "inside"), "sole": ("鞋底", "sole"), "base": ("底面", "base"),
    "oblique": ("斜侧", "angled"), "top": ("俯视", "top"),
    "close": ("局部", "detail"), "worn": ("穿戴", "worn"),
}


def _box(xyxy):
    if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
        return None
    if not all(type(v) in (int, float) and math.isfinite(v) for v in xyxy):
        return None
    x, y, x2, y2 = xyxy
    return list(xyxy) if 0 <= x < x2 <= 1 and 0 <= y < y2 <= 1 else None


def _signals(rgb, en):
    """Report observable clipping, without deciding whether it is a defect."""
    height, width = rgb.shape[:2]
    fraction = max(1, height // 100)
    small = rgb[::fraction, ::fraction]
    bright = float((small.min(axis=2) >= 250).mean())
    dark = float((small.max(axis=2) <= 6).mean())
    result = []
    if min(height, width) < 96:
        result.append("The preview is small. Check the original at full resolution." if en else
                      "图像短边较小，细节请回到原图核对。")
    if bright >= .45:
        result.append("Much of the preview is near white. Check whether detail is still visible against the background." if en else
                      "预览图较大面积接近白色。请区分白色背景与被亮光遮住的细节。")
    if dark >= .45:
        result.append("Much of the preview is near black. Check shadow detail in the original." if en else
                      "预览图较大面积接近黑色，请在原图上检查暗处细节。")
    return result


def _quality(heads, rgb, en):
    if heads is None:
        return [], []
    result = heads.quality(rgb)
    if result.get("state") != "suggest":
        if result.get("state") == "quiet":
            return [], ["No region flagged. Inspect important details manually." if en else
                        "没有标出具体位置，仍需人工检查关键细节。"]
        return [], ["Not enough detail to localize a region." if en else "无法可靠定位，请人工核对原图。"]
    boxes, advice = [], []
    for area in result.get("regions", [])[:2]:
        reason = area.get("reason")
        box = _box(area.get("box"))
        if reason in _REASON and box:
            boxes.append({"xyxy": box, "label": _REASON[reason][en]})
            if _TIP[reason][en] not in advice:
                advice.append(_TIP[reason][en])
    if not boxes:
        advice.append("Check the original image." if en else "区域数据不足，请查看原图。")
    return boxes, advice


class Pipeline:
    """One decoder at a time. The optional encoder is released after each turn.

    A caller may supply its own heads object with quality(rgb) and scene(matrix)
    methods. Built-in observations require no model or application data.
    """

    def __init__(self, *, profile, reserve, model=None, heads=None):
        self.profile, self.reserve = profile, reserve
        self.model = Path(model) if model else None
        self.heads = heads
        self.encoder = None

    def close(self):
        if self.encoder is not None:
            self.encoder.close()
            self.encoder = None

    def _features(self, rgb, budget):
        from .vision_input import Encoder
        if not self.encoder:
            prepare = getattr(self.heads, "prepare_encoder", None)
            if prepare is not None:
                prepare()
            self.encoder = Encoder(self.model, threads=budget.threads)
        return self.encoder.encode(rgb)

    def _one(self, data, item, hints, en):
        budget = choose(self.profile, reserve=self.reserve)
        if budget.profile == "text":
            item.update(label="Text only" if en else "纯文字",
                        advice="This photo was not opened." if en else "本轮未打开照片，已保留文字问答。")
            return None
        try:
            from .vision_input import decode
        except (ImportError, OSError):
            item.update(label="Image tools missing" if en else "未安装图片组件",
                        advice="Photo not decoded. Image mode needs Pillow and NumPy." if en else
                               "未读取画面。启用图片功能需要本机装有 Pillow 和 NumPy。")
            return None
        rgb = decode(data, max_pixels=budget.megapixels * 1_000_000, max_side=budget.max_side)
        height, width = rgb.shape[:2]
        label = ("Preview" if en else "预览") + f" {width} × {height}"
        advice = _signals(rgb, en)
        try:
            item["boxes"], tips = _quality(self.heads, rgb, en)
            advice.extend(tips)
        except (ImportError, OSError, RuntimeError, ValueError, TypeError, ArithmeticError, KeyError):
            advice.append("Local quality check unavailable." if en else "局部图质模型不可用，请看原图。")
        matrix = None
        supported = False
        if self.model is not None:
            # Check again after decoding. A running session already owns its model memory.
            changes = choose(self.profile, reserve=self.reserve)
            ready = (changes.allow_encoder or (self.encoder is not None and changes.profile == "lite"))
            if (not budget.allow_encoder and self.encoder is None) or not ready:
                advice.append("Encoder skipped to conserve memory." if en else "已按内存余量跳过视觉编码。")
            else:
                try:
                    matrix = self._features(rgb, changes)
                    if self.heads is not None:
                        item_type, view = self.heads.scene(matrix)
                        if item_type in CATEGORIES and item_type != "general":
                            if hints and item_type not in hints:
                                advice.append("The proposed category conflicts with your description. Please confirm the item." if en else
                                              "候选类别和文字有出入，请确认物件类别。")
                            else:
                                label = ("Possible " if en else "候选 · ") + CATEGORIES[item_type][en]
                                if view in _VIEW:
                                    label += " · " + _VIEW[view][en]
                                supported = True
                        else:
                            advice.append("Category unresolved." if en else "品类需要确认。")
                except (ImportError, OSError, ValueError, ArithmeticError, RuntimeError, TypeError, KeyError):
                    advice.append("Optional visual model unavailable." if en else "可选视觉模型未就绪，请核对本机文件与依赖。")
        if hints and len(hints) == 1 and not supported:
            advice.append(photo_advice(hints[0], en))
        if not advice:
            advice.append("Check the same detail in a wider view and in a close-up." if en else
                          "将局部特写与一张能看清位置的中景对照。")
        item.update(label=label, advice=" ".join(advice))
        return matrix

    def inspect(self, photos, question, language):
        en = language == "en"
        hints = categories(question)
        seen, result, vectors = {}, [], []
        decoded = 0
        try:
            for index, data in enumerate(photos, 1):
                row = {"index": index, "boxes": [], "label": "", "advice": ""}
                result.append(row)
                key = hashlib.sha256(data).digest()
                if key in seen:
                    original = seen[key]
                    row.update(label="Duplicate file" if en else "相同文件",
                               advice=(f"Same bytes as photo {original}. Check another angle." if en else
                                       f"和照片 {original} 的文件内容相同，可换一个角度。"))
                    continue
                seen[key] = index
                try:
                    features = self._one(data, row, hints, en)
                    if row["label"].startswith(("Preview", "预览", "Possible", "候选")):
                        decoded += 1
                    if features is not None:
                        vectors.append((index, features[3].copy()))
                except (ValueError, OSError, MemoryError, TypeError):
                    self.close()
                    row.update(label="Image not read" if en else "图片未能读取",
                               advice="Try a smaller still JPEG or PNG." if en else
                                      "请换用尺寸较小的静态 JPEG 或 PNG。")
        finally:
            self.close()
        if not decoded:
            summary = "No image content was assessed." if en else "本轮未能分析图片内容。"
        elif self.heads is None:
            summary = (f"Checked {decoded} distinct image files for preview dimensions and exposure cues. This demo has no item classifier." if en else
                       f"已查看 {decoded} 份不同文件的预览尺寸与明暗。公开演示不含商品分类权重。")
        else:
            summary = (f"Examined {decoded} distinct images. Any regions or categories are suggestions for review." if en else
                       f"已查看 {decoded} 份不同图片，标出的区域和类别仅供复核。")
        if len(vectors) > 1:
            _, i, j = max((float(x @ y), i, j) for pos, (i, x) in enumerate(vectors)
                          for j, y in vectors[pos + 1:])
            if len(vectors) > 2:
                summary += (f" Photos {i} and {j} are the closest pair by overall visual features." if en else
                            f"在已编码的照片里，图 {i} 与图 {j} 的整体视觉特征最接近。")
            summary += (" Similarity cannot establish identity." if en else "相似度不能证明是同一件实物。")
        summary += (" No authenticity verdict." if en else "不据此判定真伪。")
        return summary, result

