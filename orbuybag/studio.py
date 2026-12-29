# SPDX-License-Identifier: Apache-2.0
"""orbuybag · 本机对话界面。只在显式调用时创建 Tk 窗口。

界面不猜视角，不自行生成答复，无网络、浏览器、日志、会话文件或图片导出。
Python 3.12 / Tk，图片预览可选 Pillow。导入时无窗口、线程或模型初始化。
"""
import math
import os
import queue
import re
import stat
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont

Image = ImageDraw = ImageOps = ImageTk = None


def enable_images():
    """Import the optional image stack only when the caller allows photos."""
    global Image, ImageDraw, ImageOps, ImageTk
    if Image is not None:
        return True
    try:
        from PIL import Image as raster, ImageDraw as drawing, ImageOps as ops, ImageTk as bridge
        if not hasattr(raster, "Resampling"):
            return False
    except (ImportError, OSError, AttributeError):
        return False
    Image, ImageDraw, ImageOps, ImageTk = raster, drawing, ops, bridge
    return True


MAC = sys.platform == "darwin"
SHORTCUT = "⌘ + Return" if MAC else "Ctrl + Enter"


INK = "#201F1C"
DARK = "#191918"
RAISED = "#302F2C"
SOFT = "#706C63"
TEXT = "#373632"
SUB = "#655F56"
LINE = "#E5E2DB"
MIST = "#F5F4F0"
PAPER = "#FBFAF7"
WHITE = "#FFFFFF"
GOLD = "#FFD331"
PALE = "#FFF4CA"
BRONZE = "#795506"
FOCUS = "#855F00"
WARN = "#943D23"
WARM = "#FFF0E6"
RAIL = 222
COLUMN = 840
FACE = "Microsoft YaHei UI" if sys.platform == "win32" else "sans-serif"


LATIN = "Segoe UI"


def choose_type(root, english=False):
    global FACE, LATIN
    available = {name.casefold(): name for name in tkfont.families(root)}
    fallback = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
    def first(*names):
        return next((available[n.casefold()] for n in names if n.casefold() in available), fallback)
    FACE = first("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC",
                 "Source Han Sans CN", "Noto Sans SC", "WenQuanYi Micro Hei",
                 "Microsoft YaHei", "Hiragino Sans GB", "Heiti SC", "SimHei", "Arial Unicode MS")
    LATIN = first("Segoe UI", "Helvetica Neue", "Inter", "Noto Sans", "DejaVu Sans", "Arial")
    if english:
        FACE = LATIN
    root._obb_en = english
    root._obb_zoom = 125 if root.winfo_fpixels("1i") >= 132 else 100


def f(px=15, bold=False, face=None):
    return (LATIN if face=="Segoe UI" else face or FACE, -abs(px), "bold" if bold else "normal")


def reading(master, px=16, bold=False):
    ratio = getattr(master.winfo_toplevel(), "_obb_zoom", 100)
    return f(round(px*ratio/100), bold)


def mark_image(master, size):
    """A lowercase geometric o, independent of system fonts and remote icon files."""
    image = tk.PhotoImage(master=master,width=size,height=size)
    rows = []
    outside = []
    for y in range(size):
        row = []
        for x in range(size):
            a,b = (x+.5)/size,(y+.5)/size
            d = math.hypot((a-.5)/.92,b-.525)
            ink = .124 < d < .256
            row.append(INK if ink else GOLD)
            if math.hypot(max(.23-a,a-.77,0),max(.23-b,b-.77,0))>.23:
                outside.append((x,y))
        rows.append("{"+" ".join(row)+"}")
    image.put(" ".join(rows))
    for x,y in outside:
        image.transparency_set(x,y,True)
    return image


def _text(x):
    return x.strip() if isinstance(x, str) else ""


def short(s, width, font):
    if not s or width < font.measure("…"):
        return ""
    if font.measure(s) <= width:
        return s
    a, b = 0, len(s)
    while b - a > 1:
        m = (a + b) // 2
        if font.measure(s[:m] + "…") <= width:
            a = m
        else:
            b = m
    return s[:a] + "…"


def trimmed(name):
    return " ".join(name.strip().split())[:72]


def labels(parent, text, font=None, fg=INK, **kw):
    return tk.Label(parent, text=text, font=font or f(), fg=fg, bg=kw.pop("bg", parent["bg"]),
                    anchor=kw.pop("anchor", "w"), justify=kw.pop("justify", "left"),
                    bd=0, highlightthickness=0, padx=0, pady=0, **kw)


def edge(parent, color=LINE, vertical=False):
    return tk.Frame(parent, bg=color, **({"width": 1} if vertical else {"height": 1}))


def canvas(parent, **kw):
    return tk.Canvas(parent, bd=0, highlightthickness=0, bg=kw.pop("bg", parent["bg"]), **kw)


def rect(c, box, r, color, border=None, width=1, tags=()):
    x1, y1, x2, y2 = box
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    return c.create_polygon(
        x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2,
        x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1, x1+r, y1,
        smooth=True, splinesteps=18, fill=color, outline=border or "", width=width, tags=tags)


class NativeInk:
    """Direct vector fallback, including the masthead, when the imaging extra is absent."""
    def __init__(self, widget, x=0, y=0, scale=1):
        self.c,self.x,self.y,self.s = widget,x,y,scale

    def points(self, xy):
        return tuple(self.s*v+(self.y if i%2 else self.x) for i,v in enumerate(xy))

    def line(self, xy, fill, width, **kw):
        self.c.create_line(*self.points(xy),fill=fill,width=max(1,width*self.s),
                           joinstyle="round",capstyle="round")

    def ellipse(self, xy, outline=None, width=1, fill=None):
        self.c.create_oval(*self.points(xy),fill=fill or "",outline=outline or "",
                           width=max(1,width*self.s))

    def polygon(self, xy, fill):
        self.c.create_polygon(*self.points(xy),fill=fill,outline="")

    def arc(self, xy, start, end, fill, width):
        self.c.create_arc(*self.points(xy),start=-start,extent=start-end,style="arc",
                          outline=fill,width=max(1,width*self.s))

    def rounded_rectangle(self, xy, radius, outline=None, width=1, fill=None):
        rect(self.c,self.points(xy),radius*self.s,fill or "",outline,max(1,width*self.s))


def _glyph(key, fg, px, native=None):
    z = 4
    s = px*z/24
    if native is None:
        tile = Image.new("RGBA", (px*z, px*z))
        d = ImageDraw.Draw(tile)
    else:
        d = native
    def pts(a):
        return tuple(round(u*s) for u in a)
    def line(*a, w=1.8, color=fg):
        d.line(pts(a), fill=color, width=max(1, round(w*s)), joint="curve")
    def box(*a, r=2, w=1.7):
        d.rounded_rectangle(pts(a), radius=r*s, outline=fg, width=round(w*s))
    def ring(*a, w=1.8, fill=None):
        d.ellipse(pts(a), outline=fg, width=round(w*s), fill=fill)
    def arc(*a, start=180, end=360, w=1.8):
        d.arc(pts(a), start=start, end=end, fill=fg, width=round(w*s))
    if key == "brand":
        line(3,19.8,5,7.6,19,7.6,21,19.8,3,19.8,4,14.2, w=2.05)
        arc(7.5,2,16.5,13, w=2.1)
        line(7.6,7,7.6,10, w=1.85)
        line(16.5,7,16.5,10, w=1.85)
    elif key == "chat":
        line(3,16,3,5,5,3.5,19.5,3.5,21,5,21,15.5,19.5,17,10,17,5.5,20,5.5,17,4,17,3,16)
        line(7,8.5,17,8.5, w=1.4)
        line(7,12,14,12, w=1.4)
    elif key == "care":
        line(2,17,7,3,21,6,15,21,2,17,7,14,15,16,18,9)
        line(13,3,13,12, w=1.6)
        line(9,7.5,17,7.5, w=1.6)
    elif key == "watch":
        line(7,6.5,8,2,16,2,17,6.5)
        line(7,17.5,8,22,16,22,17,17.5)
        ring(4,4,20,20)
        line(12,7,12,12,15.5,14)
    elif key == "earrings":
        for x in (7,17):
            ring(x-2.2,2.5,x+2.2,7, w=1.6)
            line(x,7,x,10,x-2.8,15,x,21,x+2.8,15,x,10, w=1.6)
    elif key == "case":
        box(4,6,20,19, r=3)
        line(9,6,9,2,15,2,15,6,w=1.7)
        for x in (8,16):
            line(x,9,x,16, w=1.4)
            ring(x-1.25,19.5,x+1.25,22,fill=fg)
    elif key == "gem":
        line(2,9,6.5,4,17.5,4,22,9,12,21,2,9,22,9)
        line(12,4,8,9,12,20,16,9,12,4, w=1.4)
    elif key == "send":
        line(12,20,12,4, w=2.4)
        line(4.2,11.8,12,4,19.8,11.8, w=2.4)
    elif key == "up":
        line(5,15.5,12,8.5,19,15.5)
    elif key == "down":
        line(5,8.5,12,15.5,19,8.5)
    elif key == "left":
        line(15.5,5,8.5,12,15.5,19)
    elif key == "right":
        line(8.5,5,15.5,12,8.5,19)
    elif key == "arrow":
        line(4,12,20,12)
        line(14,6,20,12,14,18)
    elif key == "add":
        line(4,12,20,12, w=2)
        line(12,4,12,20, w=2)
    elif key == "close":
        line(5,5,19,19, w=2)
        line(5,19,19,5, w=2)
    elif key == "stop":
        d.rounded_rectangle(pts((5,5,19,19)), radius=2*s, fill=fg)
    elif key == "photo":
        box(1.8,3.2,22.2,20.6, r=3)
        ring(6,7,10,11, w=1.6)
        line(3.2,17.8,8,13.5,11.2,16.5,16.5,10.8,21,15.5)
    elif key == "lock":
        arc(6.8,2.2,17.2,15, w=1.9)
        box(4,8.6,20,21.5, r=2.6)
        line(12,13,12,17, w=2)
    elif key == "sources":
        box(4,2.5,20,21.5)
        line(8,7.5,16,7.5, w=1.5)
        line(8,12,16,12, w=1.5)
        line(8,16.5,13,16.5, w=1.5)
    elif key == "copy":
        box(7,7,21,21)
        line(4.5,16,3.5,16,2.5,15,2.5,4,4,2.5,15,2.5,16,3.5,16,4.5)
    elif key == "fold":
        box(2.5,3.5,21.5,20.5, r=3)
        line(9,4.5,9,19.5, w=1.5)
    elif key == "fit":
        line(3,9,3,3,9,3)
        line(15,3,21,3,21,9)
        line(3,15,3,21,9,21)
        line(21,15,21,21,15,21)
    elif key == "less":
        line(4,12,20,12, w=2)
    elif key == "more":
        for x in (5,12,19):
            ring(x-1.3,10.7,x+1.3,13.3,fill=fg)
    elif key == "tick":
        line(3,12,9,18,21,5)
    if native is None:
        return tile.resize((px, px), Image.Resampling.LANCZOS)


def symbol(master, x, y, name, color=INK, px=20, anchor="center"):
    if not master.winfo_toplevel()._obb_images:
        target = NativeInk(master, x if anchor=="w" else x-px/2, y-px/2, .25)
        _glyph(name,color,px,target)
        return
    top = master.winfo_toplevel()
    if not hasattr(top, "_obb_icons"):
        top._obb_icons = {}
    cache = top._obb_icons
    key = name, color, px
    if key not in cache:
        cache[key] = ImageTk.PhotoImage(_glyph(*key), master=master)
    master.create_image(x,y,image=cache[key],anchor=anchor)


def still_life(size=214,native=None):
    """Header artwork, drawn from geometry in memory. No illustration is a photo input."""
    s = 4
    if native is None:
        img = Image.new("RGBA", (252*s, 144*s))
        d = ImageDraw.Draw(img)
    else:
        d = NativeInk(native,scale=size/(252*s))
    def v(*xy):
        return tuple(round(a*s) for a in xy)
    def poly(coords, fill, stroke=INK, w=1.55):
        d.polygon(v(*coords), fill=fill)
        d.line(v(*(coords+coords[:2])), fill=stroke, width=round(w*s), joint="curve")
    def st(*xy, fill=INK, w=1.6):
        d.line(v(*xy), fill=fill, width=round(w*s), joint="curve")
    def circle(x, y, r, fill=None, color=INK, w=1.7):
        d.ellipse(v(x-r,y-r,x+r,y+r), fill=fill, outline=color, width=round(w*s))
    def handle(x, y):
        d.arc(v(x,y,x+44,y+59), 180, 360, fill=INK, width=round(3.5*s))
        st(x+1.6,y+28,x+1.6,y+43,w=3.3)
        st(x+42.4,y+28,x+42.4,y+43,w=3.3)
    d.ellipse(v(16,118,238,132), fill="#EBE7DD")
    circle(121,68,62, "#F8EBC3", "#F8EBC3")
    # Upright watch, stepped chapter ring, separate minute/second hands.
    poly([159,16,190,16,195,52,195,95,188,123,157,123,152,95,154,45], "#C49841")
    poly([161,16,186,16,189,51,190,95,184,123,160,123,156,95,157,51], "#EBC477", w=.7)
    for i in [23,29,109,115]:
        st(161,i,185,i,w=.8)
    poly([203,66,210,66,210,76,203,76], "#C89C47", w=1.4)
    circle(173,71,34, "#E2B34C")
    circle(173,71,30, INK)
    circle(173,71,28, "#363632", "#B3985F", .8)
    for a in range(12):
        t = a*math.pi/6
        def dial(r):
            return 173+math.cos(t)*r, 71+math.sin(t)*r
        st(*dial(22 if a%3==0 else 24), *dial(26), fill="#FFE2A2", w=1.45 if a%3==0 else .75)
    st(160,63,173,71,188,58,fill=WHITE,w=2)
    st(173,71,177,90,fill=GOLD,w=.8)
    circle(173,71,2,GOLD,GOLD,.7)
    # Gusset, piping, curved handles, envelope flap and brushed bar.
    handle(67,19)
    poly([39,51,52,44,130,44,139,52,149,118,132,125,32,125], "#A9823F")
    poly([40,51,134,51,142,120,134,125,24,125,30,58], "#F1C051")
    poly([30,58,131,58,137,124,24,124], "#FFD344")
    poly([30,58,131,58,131,82,83,100,30,82], "#FFE07B")
    st(31,85,83,104,132,85, fill="#946723",w=.85)
    handle(59,26)
    for x in (61,102):
        poly([x-3,65,x+3,65,x+3,74,x-3,74],INK,w=.6)
    poly([73,91,92,91,92,101,73,101], "#FFF4CF")
    st(78,96,87,96,w=2.3)
    st(27,119,134,119,fill="#936423",w=.76)
    # Floating ring over the watch base.
    circle(205,108,17, "#FFF4D8", "#947034", 3)
    circle(205,108,13, PAPER, INK, 1.35)
    poly([195,89,200,83,211,83,216,89,205,99],WHITE)
    st(195,89,216,89,fill=INK,w=1)
    st(205,83,201,89,205,99,209,89,205,83,w=1)
    for x,y,r in ((38,22,5),(218,44,7),(227,90,3)):
        poly([x-r,y,x-1,y-1,x,y-r*1.4,x+1,y-1,x+r,y,x+1,y+1,x,y+r*1.4,x-1,y+1],INK,w=.5)
    if native is None:
        return img.resize((size,round(size*144/252)), Image.Resampling.LANCZOS)


# All I/O concerning user photos starts with an explicit file-selection action.
MAX_FILES = 6
ONE_FILE = 10 * 1024 * 1024
ONE_TURN = 32 * 1024 * 1024
MAX_PIXELS = 25_000_000
# Soft budget for retained encoded data, including conservative thumbnail storage.
PHOTO_POOL = 80 * 1024 * 1024
FORMATS = ("JPEG", "PNG", "WEBP")
COPY = {
    "select": ("添加照片 · ≤{limit}", "Add photos · ≤{limit}"),
    "photos_filter": ("商品照片", "Product photos"),
    "types": ("照片 (JPG, PNG, WebP)", "Photos (JPG, PNG, WebP)"),
    "select_title": ("选择本机照片 · 最多 6 张 · 单张上限 {limit}", "Choose up to 6 local photos · {limit} max each"),
    "pixel_units": ("{n}万像素", "{mp} MP"),
    "pixel_count": ("{count:,} 像素", "{count:,} pixels"),
    "bad_limit": ("请将单张像素上限设为 1 至 25000000 之间的整数。", "Set max_pixels to an integer from 1 to 25,000,000."),
    "picker_error": ("未能打开选择器，请重新选择本机照片。", "Could not open the file picker. Please try again."),
    "local_file": ("请从本机选择照片文件。", "Choose a photo on this device."),
    "formats": ("请选择 JPG、PNG 或 WebP 照片。", "Choose a JPG, PNG or WebP photo."),
    "not_local": ("只支持本机照片，不读取网络地址。", "Network locations are not supported. Use a local file."),
    "on_disk": ("请将照片放在本机磁盘后再选择。", "Save the photo to a local drive first."),
    "local_direct": ("请直接选择本机文件。", "Select a local file directly."),
    "local_only": ("请选择已保存在本机的照片原件。", "Choose a local file, not a shortcut or cloud placeholder."),
    "regular": ("请选择本机的普通照片文件。", "Choose a regular photo file on this device."),
    "pixels": ("分辨率过高，请选不超过 {limit} 的照片。", "Resolution too high. Choose a photo up to {limit}."),
    "still": ("动画暂不支持，请选择静态照片。", "Choose a still image. Animations are not supported."),
    "too_many": ("每轮最多选 6 张。这次未添加，请减少所选张数。", "Select up to 6 photos per turn. No new photos were added."),
    "per_file": ("单张不能超过 10 MiB。", "Each photo must be 10 MiB or smaller."),
    "per_turn": ("每轮照片合计不能超过 32 MiB。", "Photos must total 32 MiB or less per turn."),
    "memory": ("本窗口暂存的照片较多，请先清除不再需要的对话。", "Photo storage is full. Clear a chat you no longer need."),
    "changed": ("文件有变化，请重新选择。", "The file changed. Select it again."),
    "problem": ("本次第 {n} 张未能读取。{reason} 这次所选未添加。", "Photo {n}: {reason} No new photos were added."),
    "bad_file": ("本次第 {n} 张无法打开，请检查文件。此次所选未添加。", "Photo {n} could not be opened. No new photos were added."),
    "photo_chat": ("照片提问", "Photo question"),
    "photo_title": ("照片提问 · {n} 张", "Photo question · {n}"),
    "new": ("新对话", "New chat"),
    "failed_ask": ("这次未能得到答复。问题和照片已保留，可修改后再试。", "No reply this time. Your draft and photos are still here. Edit or retry."),
    "failed_text": ("这次没有收到答复。问题已保留，可修改后再试。", "No reply this time. You can edit your draft and try again."),
    "failed_photo": ("照片未能添加。请检查后重新选择。", "Could not add photos. Check the files and try again."),
    "back": ("返回对话", "Back to chat"),
    "fit": ("适应", "Fit"),
    "hide": ("隐藏标记", "Hide marks"),
    "show": ("显示标记", "Show marks"),
    "number": ("照片 {n:02d}", "Photo {n:02d}"),
    "jump": ("点序号定位到照片", "Select a number to locate it"),
    "region": ("查看标记位置", "Show marked area"),
    "advice": ("核对建议", "What to check"),
    "preview_note": ("发送前可放大预览，核对内容和隐私。", "Zoom in and check for private details before sending."),
    "no_note": ("这张照片没有单独的标注。", "No notes for this photo."),
    "zoom": ("滚轮缩放，放大后拖动查看。", "Scroll to zoom. Drag to pan."),
    "smaller": ("旧图仅保留缩略图。要核对细节，请重新选原图。", "Only the thumbnail remains. Add the original again to inspect details."),
    "no_host": ("请先接入本机回答函数。", "Connect a local answer function before opening the workspace."),
    "latest": ("到最新", "Latest"),
    "size": ("阅读字号  {n}%", "Text size  {n}%"),
    "action_error": ("操作未完成。请检查当前输入，或回到原对话重试。", "Could not finish that action. Check the draft and try again."),
    "sessions": ("本次对话", "This session"),
    "local": ("仅本机处理", "On this device"),
    "no_save": ("关窗后不保留本次会话", "Chats clear on close"),
    "clear": ("清除对话", "Clear chat"),
    "no": ("取消", "Cancel"),
    "yes": ("确认清除", "Clear chat"),
    "confirm": ("清除本段对话和已选照片？", "Clear this chat and its photos?"),
    "confirm_text": ("清除本段对话？", "Clear this chat?"),
    "draft": ("输入问题，或添加照片…", "Ask a question or add photos…"),
    "text_only": ("文字模式", "Text only"),
    "send": ("发送", "Send"),
    "key_send": ("  发送", " to send"),
    "notice": ("内测回答仅供参考，不作真伪判定", "For guidance only. No authenticity verdict."),
    "paste": ("粘贴文本", "Paste text"),
    "all": ("全选", "Select all"),
    "locked": ("正在处理，可停止后修改…", "Stop to edit your draft…"),
    "short_draft": ("输入问题或添加照片…", "Ask or add photos…"),
    "text_draft": ("输入问题…", "Ask a question…"),
    "photo_draft": ("可以直接发送照片，或补充问题…", "Send the photos or add a question…"),
    "selected": ("已选 {n}/6 · ≤{limit}", "{n}/6 photos · ≤{limit}"),
    "stop": ("停止", "Stop"),
    "stopping": ("等待本机处理结束", "Finishing locally"),
    "another": ("另一段对话处理中", "Another chat is busy"),
    "loading": ("正在读取照片", "Loading photos"),
    "working": ("正在整理答复", "Preparing a reply"),
    "current_only": ("仅发送本轮照片", "Only these photos"),
    "no_verdict": (" · 不作真伪判定", " · No authenticity verdict"),
    "compact_notice": ("仅本机处理 · 不作真伪判定", "Local only · No authenticity verdict"),
    "wide_notice": ("仅本机处理，关闭后不保留对话 · 不作真伪判定", "Local only · Chats clear on close · No authenticity verdict"),
    "header": ("奢侈品对话", "Luxury goods"),
    "clear_short": ("清除", "Clear"),
    "new_short": ("新建", "New"),
    "pending": ("处理中 · ", "Busy · "),
    "retry": ("待处理 · ", "Review · "),
    "preview_error": ("暂时无法打开这张预览。", "Could not open this preview."),
    "home": ("从哪件单品聊起？", "What catches your eye?"),
    "intro": ("可以聊款式、工艺、保养与选购，也可以附图追问。", "Explore styles, craftsmanship and care. Add photos for context."),
    "brief": ("聊款式、工艺或保养，也可以附图追问。", "Ask about a piece or add photos."),
    "brief_text": ("可以聊款式、工艺、保养和选购。", "Explore styles, craft and care."),
    "intro_text": ("了解款式、比较工艺，或聊聊保养与选购。", "Explore styles, compare craftsmanship or ask about care."),
    "demo_home": ("选个虚构案例试试", "Try a fictional case"),
    "demo_intro": ("选一个问题，按需改写，再发送给本机演示。", "Choose a practice question. Edit it before sending if you like."),
    "demo_brief": ("点选问题，改好再发送。", "Pick a question. Edit it, then send."),
    "demo_note": ("虚构案例练习 · 不作真伪判定", "Fictional cases · No authenticity verdict"),
    "demo_short": ("虚构练习", "Fictional demo"),
    "earlier": ("查看更早的对话", "Earlier messages"),
    "working_line": ("正在整理答复…", "Preparing a reply…"),
    "copy_reply": ("复制答复", "Copy reply"),
    "suggest": ("可以接着问", "Follow-up questions"),
    "turn_photos": ("本轮照片", "Photos in this turn"),
    "mark_count": ("看标记 {n}", "Marks ({n})"),
    "view": ("查看", "View"),
    "no_marks": ("未附单图标注", "No notes"),
    "less": ("收起依据  {n}", "Hide sources ({n})"),
    "more": ("查看依据  {n}", "Sources ({n})"),
    "copy_source": ("复制来源", "Copy source"),
    "copy_error": ("复制未完成。请选中文字，按 {keys} 手动复制。", "Could not copy. Select the text and press {keys}."),
    "copied": ("已复制", "Copied"),
    "no_images": ("当前为纯文字模式，照片预览不可用。", "Text-only mode. Photo previews are unavailable."),
    "open_error": ("未能打开照片选择器。请检查本机文件后再试。", "Could not open the file picker. Check your local files and try again."),
    "pick_limit": ("每轮最多选 6 张。已保留原来的照片，请减少本次选择。", "Up to 6 photos per turn. Earlier selections are unchanged."),
    "cannot_start": ("当前无法开始处理。请稍后重试，问题和照片仍在。", "Could not start. Your draft is still here. Try again shortly."),
    "cancelled": ("已停止接收本次答复。处理结束后可以重发。", "Reply stopped. Send again when local processing finishes."),
    "cancel_photo": ("已取消本次选图。", "Selection cancelled."),
    "status_demo": ("离线演示", "Offline demo"),
    "status_library": ("本机知识", "Local library"),
    "preview": ("内测", "Preview"),
}

# Prompts only. Demo answers belong to the caller and never live in the interface.
PROMPTS = {
    (False, "zh"): (
        ("brand", "款式区别", "两款提包的开合设计有什么区别？"),
        ("gem", "珠宝细节", "怎么分辨珍珠的光泽和反光？"),
        ("care", "日常保养", "漆皮包沾了颜色怎么办？"),
    ),
    (False, "en"): (
        ("brand", "Design", "How do the closures on these two totes differ?"),
        ("gem", "Jewellery", "How can I tell pearl lustre from glare?"),
        ("care", "Care", "What should I do about dye transfer on a patent leather bag?"),
    ),
    (True, "zh"): (
        ("brand", "软皮包底角", "两只双褶提包是同款，怎么只有左边那只瘪了一角？"),
        ("earrings", "流苏耳夹", "这对流苏耳夹右边看着短一点，应该从哪里开始量？"),
        ("case", "箱轮触地", "新拿到的四轮旅行箱放在瓷砖上轻晃，怎么检查？"),
    ),
    (True, "en"): (
        ("brand", "Tote corners", "How do I compare the corners of two soft leather totes?"),
        ("earrings", "Tassel earrings", "How can I compare the drops on these tassel earrings?"),
        ("case", "Suitcase wheels", "How can I check a hard-shell suitcase that rocks on a tiled floor?"),
    ),
}


class Words:
    """An immutable-in-use locale for one workspace, including its worker requests."""
    def __init__(self, lang="zh", demo=False, status=""):
        self.en = str(lang).lower().split("-",1)[0].split("_",1)[0] == "en"
        self.lang = "en" if self.en else "zh"
        self.demo = bool(demo)
        self.starters = PROMPTS[self.demo, self.lang]
        label = " ".join(status.split()) if isinstance(status, str) else ""
        for key in ("status_demo", "status_library", "preview"):
            if label.casefold() in (s.casefold() for s in COPY[key]):
                label = self(key)
                break
        if self.en and re.search(r"[\u3400-\u9fff]", label):
            label = ""
        self.status = label[:48] or self("status_demo" if self.demo else "preview")

    def __call__(self, key, **values):
        return COPY[key][int(self.en)].format(**values)

    def start_copy(self, compact, images):
        if self.demo:
            return self("demo_home"), self("demo_brief" if compact else "demo_intro")
        detail = "brief" if compact else "intro"
        return self("home"), self(detail if images else detail+"_text")


DEFAULT_WORDS = Words()
STARTERS = DEFAULT_WORDS.starters


class PhotoIssue(Exception):
    """Only internally supplied, non-identifying text is shown to the user."""


def _pixel_limit(value, words):
    if type(value) is not int or not 1 <= value <= MAX_PIXELS:
        raise ValueError(words("bad_limit"))
    return value


def _limit_label(value, words):
    if value % 1_000_000:
        return words("pixel_count", count=value)
    return words("pixel_units", n=value // 10_000, mp=value // 1_000_000)


def choose_files(owner, words=DEFAULT_WORDS, max_pixels=MAX_PIXELS):
    """Native Windows picker. No history pin, filename log, link resolution or cwd change."""
    title = words("select_title", limit=_limit_label(max_pixels, words))
    if sys.platform != "win32":
        from tkinter.filedialog import askopenfilenames
        return tuple(askopenfilenames(parent=owner, title=title, filetypes=[
            (words("photos_filter"), "*.jpg *.jpeg *.png *.webp *.JPG *.JPEG *.PNG *.WEBP")]))
    import ctypes as ct
    from ctypes import wintypes as wt
    class OFN(ct.Structure):
        _fields_ = [
            ("lStructSize", wt.DWORD), ("hwndOwner", wt.HWND), ("hInstance", wt.HINSTANCE),
            ("lpstrFilter", wt.LPCWSTR), ("lpstrCustomFilter", wt.LPWSTR),
            ("nMaxCustFilter", wt.DWORD), ("nFilterIndex", wt.DWORD),
            ("lpstrFile", wt.LPWSTR), ("nMaxFile", wt.DWORD),
            ("lpstrFileTitle", wt.LPWSTR), ("nMaxFileTitle", wt.DWORD),
            ("lpstrInitialDir", wt.LPCWSTR), ("lpstrTitle", wt.LPCWSTR),
            ("Flags", wt.DWORD), ("nFileOffset", wt.WORD), ("nFileExtension", wt.WORD),
            ("lpstrDefExt", wt.LPCWSTR), ("lCustData", ct.c_ssize_t),
            ("lpfnHook", ct.c_void_p), ("lpTemplateName", wt.LPCWSTR),
            ("pvReserved", ct.c_void_p), ("dwReserved", wt.DWORD), ("FlagsEx", wt.DWORD)]
    dll = ct.WinDLL("comdlg32.dll", use_last_error=True, winmode=0x800)
    pick = dll.GetOpenFileNameW
    pick.argtypes, pick.restype = [ct.POINTER(OFN)], wt.BOOL
    data = ct.create_unicode_buffer(65536)
    args = OFN()
    args.lStructSize = ct.sizeof(args)
    args.hwndOwner = owner.winfo_id()
    args.lpstrFilter = words("types")+"\0*.jpg;*.jpeg;*.png;*.webp\0\0"
    args.nFilterIndex = 1
    args.lpstrTitle = title
    args.lpstrFile = ct.cast(data, wt.LPWSTR)
    args.nMaxFile = len(data)
    # Explorer, multi-select, file/path must exist, no cwd change, no shortcuts, no recent.
    args.Flags = 0x80000 | 0x200 | 0x1000 | 0x800 | 0x8 | 0x100000 | 0x2000000 | 0x4
    if not pick(ct.byref(args)):
        if dll.CommDlgExtendedError():
            raise PhotoIssue(words("picker_error"))
        return ()
    chunks = data[:].split("\0\0", 1)[0].split("\0")
    return tuple(os.path.join(chunks[0], s) for s in chunks[1:]) if len(chunks) > 1 else tuple(chunks)


def _local_info(path, words=DEFAULT_WORDS):
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        raise PhotoIssue(words("local_file"))
    if not path.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        raise PhotoIssue(words("formats"))
    if sys.platform == "win32":
        import ctypes as ct
        drive, tail = os.path.splitdrive(path)
        if not re.fullmatch("[a-zA-Z]:", drive) or ":" in tail:
            raise PhotoIssue(words("not_local"))
        kernel = ct.WinDLL("kernel32.dll", winmode=0x800)
        target = drive + "\\"
        if kernel.GetDriveTypeW(ct.c_wchar_p(target)) not in {2, 3, 5, 6}:
            raise PhotoIssue(words("on_disk"))
        for part in tail.replace("/", "\\").strip("\\").split("\\"):
            if not part or part in (".", ".."):
                raise PhotoIssue(words("local_direct"))
            target = os.path.join(target, part)
            info = os.lstat(target)
            # Offline files, reparse points, cloud placeholders (recall flags).
            if getattr(info, "st_file_attributes", 0) & (0x1000 | 0x400 | 0x40000 | 0x400000):
                raise PhotoIssue(words("local_only"))
    else:
        if path.startswith("//") or os.path.realpath(path) != path:
            raise PhotoIssue(words("local_direct"))
        info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        raise PhotoIssue(words("regular"))
    return info


def _header_size(data):
    """Read the encoded canvas before any decoder is created, including WebP."""
    def read(start, length, endian="big"):
        if start + length > len(data):
            raise ValueError
        return int.from_bytes(data[start:start + length], endian)

    if data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        return read(16, 4), read(20, 4)
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":
            return read(24, 3, "little") + 1, read(27, 3, "little") + 1
        if chunk == b"VP8L" and data[20:21] == b"\x2f":
            bits = read(21, 4, "little")
            return (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
        if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
            return read(26, 2, "little") & 0x3fff, read(28, 2, "little") & 0x3fff
    if data.startswith(b"\xff\xd8"):
        pos = 2
        # Skip whole segments, including any thumbnails embedded in EXIF.
        while pos < len(data) and data[pos] == 0xff:
            while pos < len(data) and data[pos] == 0xff:
                pos += 1
            marker = read(pos, 1)
            pos += 1
            if marker in (0, 0xd9, 0xda):
                break
            if marker == 1 or 0xd0 <= marker <= 0xd7:
                continue
            size = read(pos, 2)
            if size < 2 or pos + size > len(data):
                break
            if 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc):
                if size < 8:
                    break
                return read(pos + 5, 2), read(pos + 3, 2)
            pos += size
    raise ValueError


def _photo_size(data, max_pixels, words):
    width, height = _header_size(data)
    if not width or not height:
        raise ValueError
    if width * height > _pixel_limit(max_pixels, words):
        raise PhotoIssue(words("pixels", limit=_limit_label(max_pixels, words)))
    return width, height


class Photo:
    """Only the current draft keeps the original byte string. Previews carry no EXIF."""
    def __init__(self, data, words=DEFAULT_WORDS, max_pixels=MAX_PIXELS):
        import io
        size = _photo_size(data, max_pixels, words)
        # Only local previews are scaled. The host receives the original bytes.
        edge, thumb = ((896, 64) if max_pixels <= 4_000_000 else
                       (1152, 96) if max_pixels <= 12_000_000 else (1440, 128))
        self.payload = data
        with Image.open(io.BytesIO(data), formats=FORMATS) as im:
            if im.size != size:
                raise ValueError
            if getattr(im, "n_frames", 1) != 1:
                raise PhotoIssue(words("still"))
            if im.format == "JPEG":
                im.draft("RGB", (edge, edge))
            im.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            im.load()
            im = ImageOps.exif_transpose(im)
            if "A" in im.getbands() or "transparency" in im.info:
                rgba = im.convert("RGBA")
                view = Image.new("RGB", im.size, WHITE)
                view.paste(rgba, mask=rgba.getchannel("A"))
            else:
                view = im.convert("RGB")
        view.info.clear()
        scale = min(1.0, thumb / max(view.size))
        thumb_size = tuple(max(1, round(side * scale)) for side in view.size)
        self.thumb = view.resize(thumb_size, Image.Resampling.LANCZOS)
        with io.BytesIO() as out:
            view.save(out, format="JPEG", quality=91, subsampling=0)
            self.preview = out.getvalue()

    def cost(self):
        return len(self.preview)+len(self.payload or b"")+self.thumb.width*self.thumb.height*4+1024

    def open(self):
        if not self.preview:
            return self.thumb.copy()
        import io
        with Image.open(io.BytesIO(self.preview), formats=("JPEG",)) as im:
            return im.convert("RGB")


def read_picks(paths, used_count=0, used_bytes=0, stop=None, room=PHOTO_POOL, words=DEFAULT_WORDS,
               max_pixels=MAX_PIXELS):
    if len(paths) + used_count > MAX_FILES:
        raise PhotoIssue(words("too_many"))
    picked = []
    for i, path in enumerate(paths, 1):
        if stop is not None and stop.is_set():
            return []
        try:
            info = _local_info(path, words)
            if info.st_size > ONE_FILE:
                raise PhotoIssue(words("per_file"))
            if used_bytes + info.st_size > ONE_TURN:
                raise PhotoIssue(words("per_turn"))
            if info.st_size>room:
                raise PhotoIssue(words("memory"))
            with open(path, "rb") as fp:
                data = fp.read(min(ONE_FILE, ONE_TURN - used_bytes) + 1)
            if len(data) != info.st_size:
                raise PhotoIssue(words("changed"))
            picked.append(Photo(data, words, max_pixels))
            room -= picked[-1].cost()
            if room<0:
                raise PhotoIssue(words("memory"))
            used_bytes += len(data)
        except PhotoIssue as exc:
            raise PhotoIssue(words("problem",n=i,reason=str(exc))) from None
        except Exception:
            raise PhotoIssue(words("bad_file",n=i)) from None
    return picked


def box_coords(data):
    if not isinstance(data, (tuple, list)) or len(data) != 4:
        return None
    if not all(type(n) in (int, float) and 0 <= n <= 1 and math.isfinite(n) for n in data):
        return None
    if data[0] >= data[2] or data[1] >= data[3]:
        return None
    return tuple(float(x) for x in data)


def _rows(items):
    return items if isinstance(items, (list, tuple)) else ()


def result_of(response, count):
    if not isinstance(response, dict) or not _text(response.get("answer")):
        raise ValueError("Missing response text")
    reply = {
        "answer": response["answer"], "sources": [], "images": {}, "suggestions": [],
        "state": response["state"] if isinstance(response.get("state"), dict) else {}}
    for record in _rows(response.get("sources")):
        if not isinstance(record, dict):
            continue
        title, url = _text(record.get("title")), _text(record.get("url"))
        if (title or url) and (title, url) not in reply["sources"]:
            reply["sources"].append((title, url))
    for phrase in _rows(response.get("suggestions")):
        phrase = _text(phrase)
        if phrase and phrase not in reply["suggestions"]:
            reply["suggestions"].append(phrase)
    for item in _rows(response.get("images")):
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        if type(index) is not int or not 1 <= index <= count:
            continue
        row = reply["images"].setdefault(index, {"label": "", "advice": "", "boxes": []})
        for key in ("label", "advice"):
            content = _text(item.get(key))
            if content and content not in row[key].split("\n"):
                row[key] = "\n".join(filter(None, [row[key], content]))
        for box in _rows(item.get("boxes")):
            if not isinstance(box, dict):
                continue
            coords = box_coords(box.get("xyxy"))
            if coords is not None:
                pair = (coords, _text(box.get("label")))
                if pair not in row["boxes"]:
                    row["boxes"].append(pair)
    return reply


class Session:
    def __init__(self, words=DEFAULT_WORDS):
        self.words = words
        self.turns = []
        self.draft = ""
        self.photos = []
        self.alert = ""
        self.offset = None
        self.expanded = 8

    def title(self):
        if self.turns:
            item = self.turns[0]
            return trimmed(item["question"]) or self.words('photo_title', n=len(item['photos']))
        return trimmed(self.draft) or (self.words("photo_chat") if self.photos else self.words("new"))

    def photo_cost(self):
        return sum(p.cost() for p in self.photos)+sum(p.cost() for t in self.turns for p in t["photos"])

    def history(self):
        return [{k: turn[k] for k in ("question", "answer", "state")}
                for turn in self.turns[-8:]]


def _perform(out, stop, kind, func, args):
    # Never hold Tk objects or call Tcl from the worker, even on cancellation.
    try:
        if stop.is_set():
            return
        count = len(args[1]) if kind == "ask" else 0
        value = func(*args)
        if kind == "ask":
            value = result_of(value, count)
        message = ("ok", value)
    except PhotoIssue as exc:
        message = ("issue", str(exc)) if kind == "load" else ("err", None)
    except Exception:
        message = ("err", None)
    if not stop.is_set():
        out.put_nowait(message)


class Job:
    def __init__(self, owner, kind, ask=None, paths=(), room=PHOTO_POOL, max_pixels=MAX_PIXELS):
        self.owner = owner
        self.kind = kind
        self.stop = threading.Event()
        self.out = queue.SimpleQueue()
        if kind == "ask":
            self.question = owner.draft.strip()
            self.photos = list(owner.photos)
            target = ask
            args = (self.question, [photo.payload for photo in self.photos], owner.history())
        else:
            target = read_picks
            args = (paths, len(owner.photos), sum(len(pic.payload) for pic in owner.photos), self.stop, room, owner.words, max_pixels)
        self.thread = threading.Thread(target=_perform, args=(self.out, self.stop, kind, target, args),
                                       name="orbuybag-serial", daemon=True)

    def active(self, session):
        return self.owner is session and not self.stop.is_set()

    def finish(self):
        if self.stop.is_set():
            return "cancelled"
        who = self.owner
        status, value = self.out.get_nowait() if not self.out.empty() else ("err", None)
        if status != "ok":
            if status=="issue":
                who.alert = value
            elif self.kind=="ask":
                who.alert = who.words("failed_ask" if who.photos else "failed_text")
            else:
                who.alert = who.words("failed_photo")
            return "error"
        if self.kind == "ask":
            for photo in self.photos:
                photo.payload = None
            who.turns.append(dict(value, question=self.question, photos=self.photos, opened=False))
            if len(who.turns)>8:
                who.turns[-9].pop("state", None)
            who.photos = []
            who.draft = ""
        else:
            who.photos.extend(value)
        who.alert = ""
        return self.kind


class Action(tk.Canvas):
    COLORS = {
        "gold": (GOLD, "#FFCA0B", "#EDBA00", INK, None),
        "black": (INK, "#39372F", "#49463E", WHITE, None),
        "plain": (None, "#EFEDE6", "#E4E0D7", INK, None),
        "outline": (WHITE, "#FAF8F1", "#F1ECD9", INK, "#DAD7CF"),
        "soft": ("#F5F3EC", "#EEEAE0", "#EAE5D9", TEXT, None),
        "rail": (DARK, "#2B2B29", "#393833", "#D4D2CB", None),
        "chosen": (RAISED, "#403F3B", "#494740", WHITE, None),
        "warning": (WARM, "#FFE0D3", "#FFD9C9", WARN, None),
        "ghost": (None, "#F5F2E8", "#F1ECDD", SUB, None),
        "highlight": (PALE, "#FFEBA4", "#FFE899", INK, "#E1C974"),
    }

    def __init__(self, parent, title, command, glyph=None, tone="plain", w=None, h=40,
                 px=14, icon_size=18, bold=False, align="center", bg=None, radius=10):
        self.caption = title
        self.command = command
        self.glyph = glyph
        self.tone = tone
        self.radius = radius
        self.enabled = True
        self.align = align
        self.icon_size = icon_size
        self._enter = self._pressed = self._focus = False
        self.label_font = tkfont.Font(root=parent, font=f(px, bold))
        natural = (self.label_font.measure(title) + 24 + (icon_size+7 if glyph else 0)) if title else h
        super().__init__(parent, width=w or natural, height=h, bd=0, highlightthickness=0,
                         bg=bg or parent["bg"], takefocus=1, cursor="hand2")
        self.bind("<Configure>", self.repaint)
        self.bind("<Enter>", lambda e: self.decide(hover=True))
        self.bind("<Leave>", lambda e: self.decide(hover=False))
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self.bind("<FocusIn>", lambda e: self.decide(focus=True))
        self.bind("<FocusOut>", lambda e: self.decide(focus=False))
        self.bind("<space>", self.invoke)
        self.bind("<Return>", self.invoke)
        self.bind("<KP_Enter>", self.invoke)

    def destroy(self):
        if getattr(self,"back_after",None):
            self.after_cancel(self.back_after)
            self.back_after=None
        self.command=None
        super().destroy()

    def decide(self, hover=None, focus=None):
        if hover is not None:
            self._enter = hover
        if focus is not None:
            self._focus = focus
        self.repaint()

    def _down(self, event):
        if self.enabled:
            self.focus_set()
            self._pressed = True
            self.repaint()

    def _up(self, event):
        call = self._pressed
        self._pressed = False
        self.repaint()
        if call and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            return self.invoke()

    def invoke(self, event=None):
        if self.enabled:
            self.command()
        return "break"

    def set(self, **changes):
        for key, value in changes.items():
            setattr(self, key, value)
        self.configure(takefocus=int(self.enabled), cursor="hand2" if self.enabled else "arrow")
        self.repaint()

    def repaint(self, event=None):
        if not self.winfo_exists():
            return
        w, h = self.winfo_width(), self.winfo_height()
        self.delete("all")
        if min(w, h) < 8:
            return
        bg, hover, down, fg, line = self.COLORS[self.tone]
        if self.enabled:
            bg = down if self._pressed and self._enter else hover if self._enter else bg
        else:
            bg, fg, line = ("#EFEEE9", "#76736B", None) if self.tone not in ("rail","chosen") else (DARK, SOFT, None)
        if self._focus and self.enabled:
            line = GOLD if self["bg"] in (DARK, RAISED) else FOCUS
        rect(self, (1.5, 1.5, w-1.5, h-1.5), self.radius, bg or self["bg"], line,
             2 if self._focus else 1)
        gap = self.icon_size+7 if self.glyph else 0
        text = short(self.caption, w-18-gap, self.label_font) if self.caption else ""
        span = self.label_font.measure(text) + (gap if text else (self.icon_size if gap else 0))
        left = 13 if self.align == "left" else round((w-span)/2)
        y = h//2 + (1 if self._pressed and self.enabled else 0)
        if self.glyph:
            tint = GOLD if self.tone == "chosen" else fg
            symbol(self,left,y,self.glyph,tint,self.icon_size,anchor="w")
        if text:
            self.create_text(left+gap,y,anchor="w",font=self.label_font,fill=fg,text=text)


class Starter(Action):
    def __init__(self, parent, entry, command, compact=False):
        self.entry, self.compact = entry, compact
        super().__init__(parent, entry[2], command, w=100, h=60 if compact else 135, px=15)

    def repaint(self, event=None):
        if not self.winfo_exists():
            return
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if min(w,h) < 12:
            return
        glyph, category, question = self.entry
        fg = FOCUS if self._focus else "#C0A353" if self._enter else LINE
        rect(self, (2,2,w-2,h-2), 16, PALE if self._pressed else "#FFFDF4" if self._enter else WHITE,
             fg, 2 if self._focus else 1)
        y = h//2 if self.compact else 31
        symbol(self,26,y,glyph,BRONZE,20)
        symbol(self,w-25,y,"arrow",INK if self._enter else SOFT,17)
        if self.compact:
            node = self.create_text(46, y+1, anchor="w", text=question, width=w-85, fill=INK,
                                    font=reading(self,14 if w < 378 else 15, True))
            a,b,c,d=self.bbox(node)
            req = max(60,d-b+18)
            if int(self["height"]) != req:
                self.configure(height=req)
        else:
            self.create_text(44, y+1, anchor="w", text=category, fill=SUB, font=f(14))
            node = self.create_text(18,61,anchor="nw",text=question,width=w-35,fill=INK,
                                    font=reading(self,16,True))
            req = max(135,self.bbox(node)[3]+15)
            if int(self["height"]) != req:
                self.configure(height=req)


class PaperText(tk.Text):
    """Read-only, selectable answer. Natural display lines; the outer pane owns scrolling."""
    def __init__(self, parent, value, bg=None, fg=TEXT, size=16, gap=6):
        super().__init__(parent, borderwidth=0, highlightthickness=0, bg=bg or parent["bg"],
                         fg=fg, font=reading(parent,size), wrap="word" if parent.winfo_toplevel()._obb_en else "char", padx=0, pady=0, width=1, height=1,
                         spacing2=gap, spacing3=gap, takefocus=0, cursor="xterm", exportselection=False,
                         selectforeground=INK, selectbackground=GOLD, inactiveselectbackground=PALE)
        self.insert("1.0", value)
        self.configure(state="disabled")
        self._inner = gap
        self._last = 0
        self.bind("<Configure>", self._size)
        self.bind("<MouseWheel>", self._pass_wheel)
        self.bind("<Control-a>", self.select_all)
        self.bind("<Control-A>", self.select_all)

    def select_all(self, event):
        self.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _pass_wheel(self, event):
        return "break" if route_wheel(self, event.delta) else None

    def _size(self, event):
        if event.width < 12 or event.width == self._last:
            return
        self._last = event.width
        rows = self.count("1.0", "end-1c", "displaylines")
        self.configure(height=1+(rows[0] if rows else 0))
        self.yview_moveto(0)


def route_wheel(widget, delta):
    while widget is not None:
        if isinstance(widget, Scroller):
            widget.wheel(delta)
            return True
        widget = widget.master
    return False


class Scroller(tk.Frame):
    def __init__(self, parent, bg=PAPER):
        super().__init__(parent, bg=bg, bd=0, highlightthickness=0)
        self.viewport = canvas(self, width=1, height=1, yscrollincrement=1, takefocus=0)
        self.viewport.pack(fill="both", expand=True)
        self.content = tk.Frame(self.viewport, bg=bg, padx=0, pady=0, bd=0)
        self.item = self.viewport.create_window((0,0), anchor="nw", window=self.content, width=1)
        self.viewport.bind("<Configure>", self.resize)
        self.content.bind("<Configure>", self.reheight)
        self.rail = canvas(self, width=11, height=1, takefocus=0, cursor="hand2")
        self.rail.place(relx=1.0, rely=0.0, relheight=1.0, anchor="ne")
        self.rail.bind("<ButtonPress-1>", self.start_drag)
        self.rail.bind("<B1-Motion>", self.drag)
        self.rail.bind("<Configure>", lambda e:self.draw(*self.viewport.yview()))
        self.viewport.configure(yscrollcommand=self.draw)
        self.change = None
        self.top = self.end = self.delta = 0
        self.total = 1

    def resize(self, e):
        self.viewport.itemconfigure(self.item, width=max(1, e.width))
        self.reheight()

    def reheight(self, e=None):
        self.total = max(1, self.content.winfo_reqheight(), self.viewport.winfo_height())
        self.viewport.configure(scrollregion=(0,0,max(1,self.viewport.winfo_width()),self.total))

    def draw(self, low=0, high=1):
        a,b = float(low), float(high)
        self.rail.delete("all")
        height = self.rail.winfo_height()
        if b-a < .999 and height > 20:
            span = min(height, max(32, round(height*(b-a))))
            self.top = round((height-span)*a/max(.00001, 1-b+a))
            self.end = self.top+span
            tint = "#56554F" if self["bg"] == DARK else "#C5C2B9"
            rect(self.rail, (2,self.top,8,self.end),3,tint)
        else:
            self.top,self.end = 0,height
        if self.change:
            self.change(a,b)

    def start_drag(self, e):
        self.delta = (e.y - self.top if self.top <= e.y <= self.end else (self.end-self.top)/2)
        self.drag(e)

    def drag(self, e):
        span = self.rail.winfo_height()-(self.end-self.top)
        if span > 0:
            self.to_px((e.y-self.delta)*(self.total-self.viewport.winfo_height())/span)

    def wheel(self, delta):
        jump = (-1 if delta>0 else 1)*max(28,min(330,abs(delta))) if delta else 0
        self.viewport.yview_scroll(round(jump*.72), "units")

    def offset(self):
        return max(0,round(self.viewport.canvasy(0)))

    def to_px(self, y):
        self.viewport.yview_moveto(max(0, y)/max(1, self.total))

    def end_of_feed(self):
        self.viewport.yview_moveto(1)

    def reveal(self, widget):
        gap = widget.winfo_rooty()-self.winfo_rooty()
        if gap < 0:
            self.to_px(self.offset()+gap-10)
        elif gap+widget.winfo_height() > self.winfo_height():
            self.to_px(self.offset()+gap+widget.winfo_height()-self.winfo_height()+10)


def children_off(parent):
    for part in parent.winfo_children():
        part.destroy()


class Thumbnail(Action):
    def __init__(self,parent,source,n,action,size):
        super().__init__(parent,"",action,w=size+8,h=size+8,radius=10)
        self.number = n
        tile = ImageOps.pad(source.thumb,(size,size),color=MIST,method=Image.Resampling.LANCZOS)
        self.preview = ImageTk.PhotoImage(tile, master=parent)

    def repaint(self,event=None):
        super().repaint(event)
        if self.winfo_exists() and self.winfo_width()>8:
            self.create_image(4,4,anchor="nw",image=self.preview)
            rect(self,(5,5,24,23),4,INK)
            self.create_text(14.5,14,text=str(self.number),font=f(12,True),fill=WHITE)


def put_thumb(parent,source,n,action,size=52):
    return Thumbnail(parent,source,n,action,size)


def place_image(size, area, zoom, focus):
    """Map an EXIF-corrected preview into the viewing pane. Zoom is relative to fit."""
    iw,ih = size
    w,h = max(1,area[0]),max(1,area[1])
    scale = min(w/iw, h/ih, 2.0)*zoom
    dw,dh = max(1,round(iw*scale)),max(1,round(ih*scale))
    def origin(space, span, where):
        return round((space-span)/2) if span <= space else min(0,max(space-span,round(space/2-span*where)))
    return origin(w,dw,focus[0]),origin(h,dh,focus[1]),dw,dh


def project(box, placement):
    x,y,dw,dh = placement
    a,b,c,d = box
    return x+a*dw,y+b*dh,x+c*dw,y+d*dh


class Viewer(tk.Frame):
    def __init__(self, parent, desk, photos, notes, start):
        super().__init__(parent, bg=WHITE)
        self.desk = desk
        self.words = desk.words
        self.photos = list(photos)
        self.notes = notes
        self.index = start
        self.selected = None
        self.pos = None
        self.narrow = None
        self.drag_point = None
        self.surface = None
        self.image = None
        self.controls = []
        self.columnconfigure(0,weight=1)
        self.rowconfigure(1,weight=1)
        head = tk.Frame(self,bg=WHITE)
        head.grid(row=0,column=0,sticky="ew",padx=12,pady=9)
        self.back = Action(head, self.words("back"), desk.leave_view, "left", bold=True)
        self.back.pack(side="left")
        self.forward = Action(head,"",lambda:self.choose(self.index+1),"right",tone="outline")
        self.forward.pack(side="right")
        self.counter = labels(head,"",f(15,True),anchor="center",width=9)
        self.counter.pack(side="right")
        self.prev = Action(head,"",lambda:self.choose(self.index-1),"left",tone="outline")
        self.prev.pack(side="right")
        self.body = tk.Frame(self,bg=WHITE)
        self.body.grid(row=1,column=0,sticky="nsew")
        self.left = tk.Frame(self.body,bg=DARK)
        self.shelf = tk.Frame(self.left,bg=DARK)
        self.shelf.pack(side="bottom",fill="x",padx=10,pady=8)
        self.area = canvas(self.left,width=1,height=1, takefocus=1, cursor="crosshair")
        self.area.pack(side="top",fill="both",expand=True)
        self.area.bind("<Configure>", self.draw)
        self.area.bind("<ButtonPress-1>", self.press)
        self.area.bind("<ButtonRelease-1>", lambda e:self.release())
        self.area.bind("<B1-Motion>", self.pan)
        self.area.bind("<MouseWheel>", self.wheel)
        self.area.bind("<Key-plus>",lambda e:self.zoom_by(1.4))
        self.area.bind("<Key-equal>",lambda e:self.zoom_by(1.4))
        self.area.bind("<Key-minus>",lambda e:self.zoom_by(1/1.4))
        self.area.bind("<Key-0>",lambda e:self.fit())
        self.area.bind("<FocusIn>",self.draw)
        self.area.bind("<FocusOut>",self.draw)
        self.minus = Action(self.shelf,"",lambda:self.zoom_by(1/1.4),"less","rail")
        self.minus.pack(side="left")
        self.factor = labels(self.shelf,"",f(14),fg=WHITE,width=6,anchor="center")
        self.factor.pack(side="left")
        self.plus = Action(self.shelf,"",lambda:self.zoom_by(1.4),"add","rail")
        self.plus.pack(side="left")
        Action(self.shelf,self.words("fit"),self.fit,"fit","rail").pack(side="left",padx=4)
        self.toggle = Action(self.shelf,self.words("hide"),self.toggle_marks,tone="chosen",w=115)
        self.toggle.pack(side="right")
        self.side = Scroller(self.body,bg=WHITE)
        self.bar = tk.Frame(self,bg=WHITE)
        self.bar.grid(row=2,column=0,pady=(7,10))
        for i,photo in enumerate(self.photos):
            wrap = tk.Frame(self.bar,bg=WHITE)
            wrap.pack(side="left",padx=2)
            thumb = put_thumb(wrap,photo,i+1,lambda j=i:self.choose(j),44)
            thumb.pack()
            mark = tk.Frame(wrap,height=3,bg=WHITE)
            mark.pack(fill="x",padx=4)
            self.controls.append((thumb,mark))
        self.body.bind("<Configure>",self.relayout)
        self.choose(start)
        self.back.focus_set()

    def relayout(self, event):
        narrow = event.width < 820
        if narrow == self.narrow:
            return
        self.narrow = narrow
        self.left.grid_forget()
        self.side.grid_forget()
        self.body.columnconfigure(0,weight=1)
        self.body.columnconfigure(1,minsize=0 if narrow else 292,weight=0)
        self.body.rowconfigure(0,weight=1)
        self.body.rowconfigure(1,weight=0,minsize=157 if narrow else 0)
        self.left.grid(row=0,column=0,sticky="nsew")
        self.side.grid(row=int(narrow),column=int(not narrow),sticky="nsew")
        self.show_notes()

    def choose(self, index):
        if not 0 <= index < len(self.photos):
            return
        self.index = index
        self.image = self.photos[index].open()
        self.counter.configure(text=f"{index+1} / {len(self.photos)}")
        self.prev.set(enabled=index > 0)
        self.forward.set(enabled=index < len(self.photos)-1)
        self.row = (self.notes or {}).get(index+1, {})
        self.boxes = self.row.get("boxes", [])
        self.visible = bool(self.boxes)
        if self.visible:
            self.toggle.pack(side="right")
            self.toggle.set(caption=self.words("hide"))
        else:
            self.toggle.pack_forget()
        for i,(thumb,mark) in enumerate(self.controls):
            mark.configure(bg=GOLD if i==index else WHITE)
            thumb.set(tone="highlight" if i==index else "plain")
        self.fit()
        self.show_notes()

    def fit(self):
        self.zoom = 1.0
        self.center = (.5,.5)
        self.selected = None
        self.draw()
        self.highlight()

    def toggle_marks(self):
        self.visible = not self.visible
        self.toggle.set(caption=self.words("hide") if self.visible else self.words("show"))
        self.draw()

    def show_notes(self):
        children_off(self.side.content)
        panel = tk.Frame(self.side.content,bg=WHITE)
        panel.pack(fill="x",padx=19,pady=14 if self.narrow else 23)
        labels(panel, self.words("number",n=self.index+1), f(16,True)).pack(anchor="w")
        if not self.photos[self.index].preview:
            PaperText(panel,self.words("smaller"),fg=BRONZE,size=14).pack(fill="x",pady=(7,0))
        if self.row.get("label"):
            PaperText(panel,self.row["label"],size=15).pack(fill="x",pady=(8,0))
        self.jumpers = []
        if self.boxes:
            labels(panel, self.words("jump"), f(13), fg=SUB).pack(anchor="w",pady=(14,6))
            for j,(_position, label) in enumerate(self.boxes):
                row = tk.Frame(panel,bg=WHITE)
                row.pack(fill="x",pady=3)
                btn = Action(row,f"{j+1:02d}",lambda n=j:self.jump(n),tone="outline",w=42,h=38,bold=True)
                btn.pack(side="left",anchor="n",padx=(0,10))
                self.jumpers.append(btn)
                PaperText(row,label or self.words("region"),size=14,gap=4).pack(fill="x",expand=True,pady=(7,0))
        if self.row.get("advice"):
            labels(panel,self.words("advice"),f(14,True),fg=BRONZE).pack(anchor="w",pady=(15,6))
            PaperText(panel, self.row["advice"],size=15).pack(fill="x")
        if not self.boxes and not self.row.get("label") and not self.row.get("advice"):
            detail = self.words("preview_note") if self.notes is None else self.words("no_note")
            PaperText(panel,detail,fg=SUB,size=14).pack(fill="x",pady=(9,0))
        PaperText(panel,self.words("zoom"),fg=SUB,size=13).pack(fill="x",pady=(10,0))
        self.highlight()
        self.side.to_px(0)

    def highlight(self):
        for j,btn in enumerate(getattr(self,"jumpers",())):
            btn.set(tone="gold" if self.selected==j else "outline")

    def jump(self, j):
        a,b,c,d = self.boxes[j][0]
        self.selected = j
        self.center = ((a+c)/2,(b+d)/2)
        self.zoom = max(1.0,min(5.0, .68/max(c-a,d-b)))
        self.visible = True
        self.toggle.set(caption=self.words("hide"))
        self.highlight()
        self.draw()

    def wheel(self, event):
        self.zoom_by(1.24 if event.delta>0 else 1/1.24,(event.x,event.y))
        return "break"

    def zoom_by(self, by, anchor=None):
        if not self.pos:
            return
        x,y,w,h = self.pos
        sw, sh = self.area.winfo_width(), self.area.winfo_height()
        cx,cy = anchor or (sw/2,sh/2)
        old = self.zoom
        self.zoom = max(1.0,min(5.0,self.zoom*by))
        r = self.zoom/old
        self.center = ((cx-x)/w+(sw/2-cx)/(w*r),(cy-y)/h+(sh/2-cy)/(h*r))
        self.draw()

    def press(self, event):
        self.area.focus_set()
        if not self.pos:
            return
        x,y,w,h = self.pos
        if self.visible:
            for i in reversed(range(len(self.boxes))):
                ax,ay,bx,by = project(self.boxes[i][0],self.pos)
                if ax<=event.x<=ax+24 and ay<=event.y<=ay+24:
                    self.jump(i)
                    self.side.reveal(self.jumpers[i])
                    return
        self.drag_point = event.x, event.y, x, y, w, h

    def release(self):
        self.drag_point = None

    def pan(self,event):
        if self.drag_point:
            ox,oy,x,y,w,h = self.drag_point
            self.center = ((self.area.winfo_width()/2-x+ox-event.x)/w,
                           (self.area.winfo_height()/2-y+oy-event.y)/h)
            self.draw()

    def draw(self, event=None):
        area = self.area
        w,h = area.winfo_width(),area.winfo_height()
        if w<8 or h<8 or self.image is None:
            return
        self.pos = place_image(self.image.size,(w,h),self.zoom,self.center)
        x,y,dw,dh = self.pos
        iw,ih = self.image.size
        left,top,right,bottom = max(x,0),max(y,0),min(w,x+dw),min(h,y+dh)
        crop = (max(0,(left-x)*iw/dw),max(0,(top-y)*ih/dh),
                min(iw,(right-x)*iw/dw),min(ih,(bottom-y)*ih/dh))
        temp = self.image.resize((right-left,bottom-top),Image.Resampling.BILINEAR,box=crop)
        self.surface = ImageTk.PhotoImage(temp,master=area)
        area.delete("all")
        area.create_image(left,top,anchor="nw",image=self.surface)
        if self.visible:
            order = [i for i in range(len(self.boxes)) if i!=self.selected]
            if self.selected is not None:
                order.append(self.selected)
            for i in order:
                a,b,c,d = project(self.boxes[i][0],self.pos)
                color = GOLD if self.selected in (i,None) else "#FAFAF7"
                area.create_rectangle(a,b,c,d,outline=INK,width=4)
                area.create_rectangle(a,b,c,d,outline=color,width=2)
                rect(area,(a,b,a+23,b+22),4,color,INK)
                area.create_text(a+11.5,b+11,text=str(i+1),font=f(13,True),fill=INK)
        self.factor.configure(text=f"{round(self.zoom*100)}%")
        self.plus.set(enabled=self.zoom<4.99)
        self.minus.set(enabled=self.zoom>1.01)
        self.area.configure(cursor="fleur" if self.zoom>1 else "arrow")
        if self.focus_get() == area:
            area.create_rectangle(1,1,w-2,h-2,outline=GOLD,width=2)


class Studio:
    """UI class for a single private Tk root. Use run(ask) for ordinary startup."""
    def __init__(self, root, ask, *, demo=False, lang="zh", status="", photos=True, max_pixels=MAX_PIXELS):
        self.words = Words(lang, demo, status)
        if not callable(ask):
            raise TypeError(self.words("no_host"))
        self.max_pixels = _pixel_limit(max_pixels, self.words) if photos else None
        self.photo_limit = _limit_label(self.max_pixels, self.words) if photos else ""
        self.root = root
        choose_type(root, self.words.en)
        self.images_enabled = bool(photos) and enable_images()
        root._obb_images = self.images_enabled
        self._serial = 0
        self.ask = ask
        self.closed = False
        self.job = None
        self.view = None
        self.confirming = False
        self.drawer = False
        self.rail_wanted = True
        self.narrow = False
        self.rail_shown = False
        self.width = 0
        self.panel_w = 0
        self.generation = 0
        self.sessions = [Session(self.words)]
        self.current = self.sessions[0]
        self.home_art = None
        self.resize_tag = self.poll_tag = self.refresh_tag = None
        self.home_key = None
        self.last_body = None
        self.setting = False
        self.active_notice = ""
        root.title("orbuybag")
        self.logo = mark_image(root,36)
        self.mini_logo = mark_image(root,28)
        try:
            root.iconphoto(False,self.logo,mark_image(root,16))
        except tk.TclError:
            pass
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.report_callback_exception = self._fault
        self.main = tk.Frame(root,bg=PAPER)
        self.main.pack(fill="both",expand=True)
        self.main.columnconfigure(1,weight=1)
        self.main.rowconfigure(0,weight=1)
        self.rail = tk.Frame(self.main, bg=DARK, width=RAIL)
        self.rail.grid_propagate(False)
        self.rail.grid_columnconfigure(0,weight=1)
        self.rail.grid_rowconfigure(3,weight=1)
        self.space = tk.Frame(self.main,bg=PAPER)
        self.space.grid(row=0,column=1,sticky="nsew")
        self.space.grid_rowconfigure(2,weight=1)
        self.space.grid_columnconfigure(0,weight=1)
        self._sidebar()
        self._header()
        self._composer()
        self.feed = Scroller(self.space)
        self.feed.grid(row=2,column=0,sticky="nsew")
        self.page = tk.Frame(self.feed.content,bg=PAPER)
        self.page.pack(fill="x",padx=26)
        self.latest = Action(self.feed,self.words("latest"),self.to_end,"down","outline",h=35,px=13)
        self.feed.change = self.moved
        self.main.bind("<Configure>",self.size_changed)
        self.feed.viewport.bind("<Configure>",self.feed_changed,add="+")
        root.bind("<MouseWheel>",self.wheel,add="+")
        root.bind("<Escape>",self.escape,add="+")
        for key,command in (("<Control-n>",self.new_chat),("<Control-o>",self.pick),
                            ("<Control-l>",self.focus_input)):
            if command!=self.pick or self.images_enabled:
                root.bind(key,lambda e,fn=command:self.key_action(fn))
        root.bind("<Left>",lambda e:self.change_photo(-1))
        root.bind("<Right>",lambda e:self.change_photo(1))
        root.bind("<Prior>",lambda e:self.page_step(-1))
        root.bind("<Next>",lambda e:self.page_step(1))
        root.bind("<FocusIn>",self.reveal_focus,add="+")
        root.bind("<Button-1>",self.outer_click,add="+")
        for mod in (("Control","Command") if MAC else ("Control",)):
            for key, step in (("plus",1),("equal",1),("minus",-1),("0",0)):
                root.bind(f"<{mod}-{key}>",lambda e,n=step:self.change_size(n))
        if MAC:
            root.bind("<Command-n>",lambda e:self.key_action(self.new_chat))
            if self.images_enabled:
                root.bind("<Command-o>",lambda e:self.key_action(self.pick))
            root.bind("<Command-l>",lambda e:self.key_action(self.focus_input))
        if root.tk.call("tk","windowingsystem")=="x11":
            root.bind("<Button-4>",lambda e:self.linux_wheel(e,120))
            root.bind("<Button-5>",lambda e:self.linux_wheel(e,-120))
        self.relayout(max(440,root.winfo_width()))
        self.restore_draft()
        self.show_current("top")
        self.focus_input()

    def linux_wheel(self,event,amount):
        if self.view and event.widget is self.view.area:
            self.view.zoom_by(1.24 if amount>0 else 1/1.24,(event.x,event.y))
            return "break"
        if event.widget is not self.entry and route_wheel(event.widget,amount):
            return "break"

    def cycle_size(self):
        self.change_size(1 if self.root._obb_zoom<150 else 0)

    def change_size(self,step):
        if self.closed or self.view:
            return "break"
        value = min(150,max(100,self.root._obb_zoom+25*step)) if step else 100
        if value!=self.root._obb_zoom:
            self.remember()
            self.root._obb_zoom = value
            self.size_button.set(caption=self.words("size",n=value))
            self.entry.configure(font=reading(self.root))
            self.hint.configure(font=reading(self.root))
            self.fit_entry()
            self.show_current("remember")
        return "break"

    def _fault(self, exc_type, value, trace):
        # An event handler must not expose backend errors, filenames or tracebacks.
        if self.closed:
            return
        try:
            self.notify(self.words("action_error"))
        except (tk.TclError,AttributeError):
            pass

    def _sidebar(self):
        wordmark = canvas(self.rail,width=RAIL,height=81)
        wordmark.grid(row=0,column=0,sticky="ew")
        wordmark.create_image(37,41,image=self.logo)
        wordmark.create_text(67,39,anchor="w",font=f(23,True,"Segoe UI"),text="orbuybag",fill=WHITE)
        self.exit_menu = Action(self.rail,self.words("back"),self.toggle_rail,"close","rail")
        self.create_chat = Action(self.rail,self.words("new"),self.new_chat,"add","gold",h=45,bold=True,px=15)
        self.create_chat.grid(row=1,column=0,sticky="ew",padx=15)
        labels(self.rail,self.words("sessions"),f(13),fg="#B8B6AF").grid(row=2,column=0,sticky="w",padx=25,pady=(26,9))
        self.history_pane = Scroller(self.rail,bg=DARK)
        self.history_pane.grid(row=3,column=0,sticky="nsew")
        bottom = tk.Frame(self.rail,bg=DARK)
        bottom.grid(row=4,column=0,sticky="ew",padx=16,pady=(12,17))
        self.size_button = Action(bottom,self.words("size",n=self.root._obb_zoom),self.cycle_size,
                                  tone="chosen",h=38,align="left",w=1)
        self.size_button.pack(fill="x")
        edge(bottom,"#393934").pack(fill="x",pady=(0,13))
        line = tk.Frame(bottom,bg=DARK)
        line.pack(fill="x",padx=6)
        lock = canvas(line,width=19,height=19)
        lock.pack(side="left",padx=(0,7))
        symbol(lock,9,9,"lock","#CDC9BD",16)
        labels(line,self.words("local"),f(14,True),fg="#F5F3E9").pack(side="left")
        labels(bottom,self.words("no_save"),f(13),fg="#BCBAB2",wraplength=172).pack(anchor="w",padx=6,pady=(6,0))

    def _header(self):
        self.header = tk.Frame(self.space,bg=PAPER,height=67)
        self.header.grid(row=0,column=0,sticky="ew",padx=13,pady=11)
        self.menu = Action(self.header,"",self.toggle_rail,"fold",icon_size=21)
        self.menu.pack(side="left")
        self.headline = labels(self.header,"orbuybag",f(18,True,"Segoe UI"))
        self.headline.pack(side="left",padx=(9,10))
        self.chip = tk.Frame(self.header,bg=PALE)
        self.chip.pack(side="left")
        self.badge_font = tkfont.Font(root=self.root,font=f(13,True))
        self.badge = labels(self.chip,self.words.status,self.badge_font,fg=BRONZE)
        self.badge.pack(padx=8,pady=4)
        self.new_small = Action(self.header,self.words("new"),self.new_chat,"add","gold",px=14,bold=True,h=39)
        self.clear_current = Action(self.header,self.words("clear"),self.confirm_delete,tone="ghost",px=13)
        self.clear_current.pack(side="right")
        self.confirm_bar = tk.Frame(self.space,bg=PALE)
        self.confirm_bar.grid(row=1,column=0,sticky="ew")
        self.confirm_bar.grid_remove()
        self.no_delete = Action(self.confirm_bar,self.words("no"),self.cancel_delete,tone="plain",h=38)
        self.no_delete.pack(side="right",padx=7,pady=4)
        self.yes_delete = Action(self.confirm_bar,self.words("yes"),self.forget,tone="black",h=38)
        self.yes_delete.pack(side="right",pady=4)
        question = self.words("confirm" if self.images_enabled else "confirm_text")
        self.delete_detail = labels(self.confirm_bar,question,f(14,True),wraplength=315)
        self.delete_detail.pack(side="left",padx=14,pady=4)

    def _composer(self):
        self.base = tk.Frame(self.space,bg=PAPER)
        self.base.grid(row=3,column=0,sticky="ew",padx=26)
        self.notice = tk.Frame(self.base,bg=WARM)
        self.notice_text = labels(self.notice,"",f(14),fg=WARN)
        self.notice_text.pack(side="left",fill="x",expand=True,padx=(12,3),pady=7)
        Action(self.notice,"",self.dismiss,"close",tone="plain",h=35,icon_size=15).pack(side="right")
        self.compose = canvas(self.base,width=1,height=130)
        self.compose.pack(fill="x")
        self.inside = tk.Frame(self.compose,bg=WHITE)
        self.composer_item = self.compose.create_window((14,12),window=self.inside,anchor="nw",width=1)
        self.compose.bind("<Configure>", self.redraw_input)
        self.inside.bind("<Configure>",self.input_height)
        self.clips = tk.Frame(self.inside,bg=WHITE)
        self.clips.pack(fill="x")
        self.edit = tk.Frame(self.inside,bg=WHITE)
        self.edit.pack(fill="x",padx=4,pady=(1,5))
        self.entry = tk.Text(self.edit, width=1,height=2,wrap="word" if self.words.en else "char",font=reading(self.root),fg=INK,bg=WHITE,
                             insertbackground=INK,insertwidth=2,selectbackground=GOLD,selectforeground=INK,
                             exportselection=False,spacing2=4,spacing3=4,bd=0,highlightthickness=0,padx=0,pady=0,
                             undo=True,maxundo=40,autoseparators=True)
        self.entry.pack(fill="x")
        self.hint = labels(self.edit,self.words("draft" if self.images_enabled else "text_draft"),reading(self.root),fg="#78756D",cursor="xterm")
        self.hint.bind("<Button-1>",lambda e:self.focus_input())
        self.entry.bind("<<Modified>>",self.changed)
        self.entry.bind("<Configure>",lambda e:self.fit_entry())
        self.entry.bind("<FocusIn>",self.redraw_input)
        self.entry.bind("<FocusOut>",self.redraw_input)
        self.entry.bind("<Control-Return>",lambda e:self.key_action(self.send))
        self.entry.bind("<Control-KP_Enter>",lambda e:self.key_action(self.send))
        self.entry.bind("<Control-a>",self.select_question)
        self.entry.bind("<Control-A>",self.select_question)
        self.entry.bind("<Tab>",lambda e:self.step_tab(e.widget,1))
        self.entry.bind("<Shift-Tab>",lambda e:self.step_tab(e.widget,-1))
        self.entry.bind("<Button-3>",self.context_menu)
        self.entry.bind("<MouseWheel>",self.edit_wheel)
        self.hint.bind("<Button-3>",self.context_menu)
        if MAC:
            self.entry.bind("<Command-Return>",lambda e:self.key_action(self.send))
            self.entry.bind("<Command-a>",self.select_question)
            self.entry.bind("<Button-2>",self.context_menu)
        self.tools = tk.Frame(self.inside,bg=WHITE)
        self.tools.pack(fill="x")
        self.pick_btn = None
        if self.images_enabled:
            self.pick_btn = Action(self.tools,self.words("select",limit=self.photo_limit),self.pick,"photo","soft",px=14,h=41,icon_size=20)
            self.pick_btn.pack(side="left")
        else:
            labels(self.tools,self.words("text_only"),f(13,True),fg=BRONZE).pack(side="left")
        self.send_btn = Action(self.tools,self.words("send"),self.send,"send","gold",h=43,w=93,px=15,bold=True)
        self.send_btn.pack(side="right")
        self.send_btn.bind("<Control-Return>",lambda e:self.key_action(self.send))
        self.keys = labels(self.tools,SHORTCUT+self.words("key_send"),f(13),fg=SUB)
        self.keys.pack(side="right",padx=16)
        self.foot = labels(self.base,self.words("notice"),f(13),fg=SUB,anchor="center")
        self.foot.pack(fill="x",pady=(8,14))

    def redraw_input(self,event=None):
        width,height = self.compose.winfo_width(),self.compose.winfo_height()
        if width<36 or height<36:
            return
        self.compose.itemconfigure(self.composer_item,width=width-28)
        self.compose.delete("panel")
        focus = self.root.focus_get()==self.entry
        rect(self.compose,(2,2,width-2,height-2),19, WHITE, FOCUS if focus else "#CCC8BE",
             width=2 if focus else 1,tags=("panel",))
        self.compose.tag_lower("panel")

    def input_height(self,e=None):
        want = self.inside.winfo_reqheight()+24
        if want>30 and want!=int(self.compose["height"]):
            self.compose.configure(height=want)

    def fit_entry(self):
        rows = self.entry.count("1.0","end-1c","displaylines")
        count = 1+(rows[0] if rows else 0)
        tight = self.main.winfo_height()<635
        height = min((2 if self.root._obb_zoom>100 else 3) if tight else 5,max(1 if tight else 2,count))
        if int(self.entry["height"])!=height:
            self.entry.configure(height=height)

    def changed(self,e=None):
        if not self.entry.edit_modified():
            return
        self.entry.edit_modified(False)
        if self.setting or self.locked():
            return
        self.current.draft = self.entry.get("1.0","end-1c")
        self.fit_entry()
        if self.current.alert and not self.job:
            self.current.alert = ""
        self.reflect()

    def context_menu(self,e):
        if self.locked() or self.drawer or self.view:
            return "break"
        menu = tk.Menu(self.root,tearoff=False,fg=INK,bg=WHITE,font=f(14),
                       activebackground=GOLD,activeforeground=INK,bd=0,relief="flat")
        menu.add_command(label=self.words("paste"),command=lambda:self.entry.event_generate("<<Paste>>"))
        menu.add_command(label=self.words("all"),command=self.select_question)
        try:
            self.entry.focus_set()
            menu.tk_popup(e.x_root,e.y_root)
        finally:
            menu.grab_release()
            menu.destroy()
        return "break"

    def select_question(self,event=None):
        self.entry.tag_add("sel","1.0","end-1c")
        self.entry.mark_set("insert","end-1c")
        return "break"

    def step_tab(self,widget,direction):
        target = widget.tk_focusNext() if direction>0 else widget.tk_focusPrev()
        if target:
            target.focus_set()
        return "break"

    def focus_input(self):
        if self.view or self.drawer or self.closed:
            return
        if self.locked():
            self.send_btn.focus_set()
        else:
            self.entry.focus_set()

    def locked(self):
        return bool(self.job and self.job.kind=="ask" and self.job.active(self.current))

    def write_entry(self,text,reset=True):
        self.setting = True
        try:
            self.entry.configure(state="normal")
            self.entry.delete("1.0","end")
            if text:
                self.entry.insert("1.0",text)
            if reset:
                self.entry.edit_reset()
            self.entry.edit_modified(False)
            self.entry.mark_set("insert","end-1c")
            self.entry.see("end")
            self.fit_entry()
        finally:
            self.setting = False

    def restore_draft(self):
        self.write_entry("" if self.locked() else self.current.draft)
        self.tray()
        self.reflect()

    def tray(self):
        children_off(self.clips)
        self.clips.pack_forget()
        if self.locked() or not self.current.photos:
            return
        self.clips.pack(fill="x",before=self.edit)
        size = 42 if self.panel_w<510 else 51
        for index,photo in enumerate(self.current.photos):
            wrap = tk.Frame(self.clips,bg=WHITE,height=size+14,width=size+12)
            wrap.pack(side="left",pady=(0,6),padx=1)
            t = put_thumb(wrap,photo,index+1,
                          lambda k=index:self.open_view(self.current.photos,None,k),size)
            t.place(x=0,y=6)
            remove = Action(wrap,"",lambda k=index:self.remove_pick(k),"close","black",
                            h=25,w=25,icon_size=13,radius=12)
            remove.place(relx=1,y=0,anchor="ne")
            remove.set(enabled=self.job is None or not self.job.active(self.current))

    def reflect(self):
        working = bool(self.job and self.job.active(self.current))
        locked = self.locked()
        self.entry.configure(state="disabled" if locked else "normal")
        if locked or not self.current.draft:
            self.hint.configure(text=self.words("locked") if locked else
                                self.words("short_draft") if self.images_enabled and self.panel_w<550 and self.root._obb_zoom>100 else
                                self.words("text_draft") if not self.images_enabled else
                                self.words("photo_draft") if self.current.photos else
                                self.words("draft"))
            self.hint.place(x=0,y=0)
        else:
            self.hint.place_forget()
        if self.pick_btn:
            label = self.words("selected" if self.current.photos and not locked else "select",
                               n=len(self.current.photos), limit=self.photo_limit)
            self.pick_btn.set(caption=label,enabled=self.job is None and len(self.current.photos)<MAX_FILES)
        valid = bool(self.current.draft.strip() or self.current.photos)
        if working:
            self.send_btn.set(caption=self.words("stop"),glyph="stop",tone="black",command=self.cancel,enabled=True)
        else:
            self.send_btn.set(caption=self.words("send"),glyph="send",tone="gold",command=self.send,enabled=not self.job and valid)
        if self.job and self.job.stop.is_set():
            key = self.words("stopping")
        elif self.job and not working:
            key = self.words("another")
        elif working:
            key = self.words("loading") if self.job.kind=="load" else self.words("working")
        elif self.current.photos:
            key = self.words("current_only")
        else:
            key = SHORTCUT+self.words("key_send")
        self.keys.configure(text=key)
        tight = self.panel_w<540 or self.main.winfo_height()<565
        if tight:
            self.keys.pack_forget()
        else:
            self.keys.pack(side="right",padx=16)
        if self.words.demo:
            notice = self.words("demo_note")
            if tight and (self.job or self.current.photos):
                notice = self.words("demo_short")+" · "+key
        elif tight:
            notice = key+self.words("no_verdict") if self.job or self.current.photos else self.words("compact_notice")
        else:
            notice = self.words("notice" if self.rail_shown else "wide_notice")
        self.foot.configure(text=notice,wraplength=max(260,self.panel_w-10))
        self.active_notice = self.current.alert
        if self.active_notice:
            self.notice_text.configure(text=self.active_notice,wraplength=max(210,self.panel_w-70))
            self.notice.pack(before=self.compose,fill="x",pady=(0,5))
        else:
            self.notice.pack_forget()

    def notify(self,text):
        self.current.alert=text
        self.reflect()

    def dismiss(self):
        self.notify("")
        self.focus_input()


    def size_changed(self,event):
        if event.widget is not self.main or self.closed:
            return
        if self.resize_tag:
            self.root.after_cancel(self.resize_tag)
        self.resize_tag = self.root.after(35,self.later_resize)

    def later_resize(self):
        self.resize_tag = None
        self.relayout(self.main.winfo_width())

    def relayout(self,width):
        old_shown = self.rail_shown
        self.width = width
        self.narrow = width < 975
        if not self.narrow:
            self.drawer = False
        self.rail_shown = self.rail_wanted and not self.narrow
        if self.drawer:
            self.space.grid_remove()
            self.rail.grid(row=0,column=0,columnspan=2,sticky="nsew")
            self.exit_menu.place(relx=1,x=-14,y=21,anchor="ne")
            self.create_chat.focus_set()
            return
        self.exit_menu.place_forget()
        self.space.grid()
        if self.rail_shown:
            self.rail.grid(row=0,column=0,columnspan=1,sticky="nsew")
            self.new_small.pack_forget()
        else:
            self.rail.grid_remove()
            self.new_small.pack(side="right",padx=(0,6))
        self.headline.configure(text=self.words("header") if self.rail_shown else "orbuybag",
                                font=f(17,True) if self.rail_shown else f(19,True,"Segoe UI"))
        area = width-(RAIL if self.rail_shown else 0)
        # Reserve real button widths first. Even in a compact window the mode stays visible.
        compact_tools = area < 570
        for btn, key, icon_width in (
                (self.new_small, "new_short" if compact_tools else "new", 25),
                (self.clear_current, "clear_short" if compact_tools else "clear", 0)):
            label = self.words(key)
            btn.set(caption=label)
            btn.configure(width=btn.label_font.measure(label)+24+icon_width)
        reserved = (26+40+19+self.headline.winfo_reqwidth()+int(self.clear_current["width"])+16+
                    (int(self.new_small["width"])+6 if not self.rail_shown else 0))
        self.badge.configure(text=short(self.words.status,max(50,area-reserved-6),self.badge_font))
        prompt_limit = area-int(self.no_delete["width"])-int(self.yes_delete["width"])-52
        self.delete_detail.configure(wraplength=max(154,min(440,prompt_limit)))
        margin = max(16 if area<590 else 32,(area-COLUMN)//2)
        before = self.panel_w
        self.panel_w = area-2*margin
        self.page.pack_configure(padx=margin)
        self.base.grid_configure(padx=margin)
        self.fit_entry()
        self.reflect()
        if (before<510)!=(self.panel_w<510):
            self.tray()
        if old_shown!=self.rail_shown:
            self.sidebar_list()
        if self.home_key is not None:
            self.home()

    def toggle_rail(self):
        if self.view:
            return
        if self.narrow:
            self.drawer = not self.drawer
        else:
            self.rail_wanted = not self.rail_wanted
        self.relayout(self.width)
        if not self.drawer:
            self.focus_input()

    def outer_click(self,e):
        if self.confirming and str(e.widget).startswith(str(self.entry)):
            self.cancel_delete()

    def feed_changed(self,e):
        if self.home_key is not None and not self.drawer and not self.closed:
            self.home()

    def sidebar_list(self):
        children_off(self.history_pane.content)
        for session in self.sessions:
            active = bool(self.job and self.job.active(session))
            title = session.title()
            if active:
                title = self.words("pending")+title
            elif session is not self.current and session.alert:
                title = self.words("retry")+title
            item = Action(self.history_pane.content,title,lambda selected=session:self.switch(selected),
                          "chat","chosen" if session is self.current else "rail",w=1,h=43,
                          align="left",px=14,icon_size=17)
            item.pack(fill="x",padx=(13,15),pady=2)

    def remember(self):
        if not self.locked():
            self.current.draft = self.entry.get("1.0","end-1c")
        if not self.drawer:
            self.current.offset = self.feed.offset() if self.feed.viewport.yview()[1] < .985 else None

    def switch(self,session):
        if self.view or self.closed or session not in self.sessions:
            return
        self.remember()
        self.cancel_delete()
        self.current = session
        if self.drawer:
            self.drawer = False
            self.relayout(self.width)
        self.restore_draft()
        self.show_current("remember")
        self.focus_input()

    def new_chat(self):
        if self.closed or self.view:
            return
        self.remember()
        if not self.current.draft and not self.current.photos and not self.current.turns and not (
                self.job and self.job.active(self.current)):
            self.current.alert = ""
            self.switch(self.current)
            return
        new = Session(self.words)
        self.sessions.insert(0,new)
        self.switch(new)
        self.history_pane.to_px(0)

    def confirm_delete(self):
        if self.view:
            return
        self.confirming = True
        self.confirm_bar.grid()
        self.no_delete.focus_set()

    def cancel_delete(self):
        self.confirming = False
        self.confirm_bar.grid_remove()

    def forget(self):
        if not self.confirming or self.view:
            return
        old = self.current
        if self.job and self.job.active(old):
            self.job.stop.set()
        self.sessions.remove(old)
        old.draft = ""
        old.photos = []
        old.turns.clear()
        self.cancel_delete()
        if not self.sessions:
            self.sessions.append(Session(self.words))
        self.current = self.sessions[0]
        self.restore_draft()
        self.show_current("remember")
        self.focus_input()

    def key_action(self,fn):
        if not self.view and not self.drawer:
            fn()
        return "break"

    def reveal_focus(self,e):
        if not isinstance(e.widget,Action):
            return
        parent = e.widget.master
        while parent is not None:
            if isinstance(parent,Scroller):
                parent.reveal(e.widget)
                return
            parent=parent.master

    def change_photo(self,step):
        if self.view:
            self.view.choose(self.view.index+step)
            return "break"

    def escape(self,event=None):
        if self.view:
            self.leave_view()
        elif self.drawer:
            self.toggle_rail()
        elif self.confirming:
            self.cancel_delete()
            self.focus_input()
        elif self.current.alert:
            self.dismiss()
        else:
            self.focus_input()
        return "break"

    def wheel(self,e):
        if self.closed or e.widget is self.entry:
            return
        if route_wheel(e.widget,e.delta):
            return "break"

    def edit_wheel(self,e):
        if self.entry.yview()==(0.0,1.0):
            self.feed.wheel(e.delta)
            return "break"

    def page_step(self,sign):
        if self.view:
            pane=self.view.side
        elif self.drawer:
            pane=self.history_pane
        else:
            pane=self.feed
        if self.root.focus_get()==self.entry and self.entry.yview()!=(0.0,1.0):
            return
        pane.viewport.yview_scroll(sign,"pages")
        return "break"

    def open_view(self,photos,notes,index):
        if not self.images_enabled or self.view or not photos or not 0 <= index < len(photos) or self.closed:
            return
        self.cancel_delete()
        self.main.pack_forget()
        try:
            self.view = Viewer(self.root,self,photos,notes,index)
            self.view.pack(fill="both",expand=True)
            self.view.back.focus_set()
        except Exception:
            for child in self.root.winfo_children():
                if isinstance(child, Viewer):
                    child.destroy()
            self.view = None
            self.main.pack(fill="both",expand=True)
            self.notify(self.words("preview_error"))

    def leave_view(self):
        if self.view:
            view,self.view = self.view,None
            view.destroy()
            self.main.pack(fill="both",expand=True)
            self.focus_input()

    def moved(self,a,b):
        if self.closed:
            return
        if b < .965 and self.home_key is None:
            self.latest.place(relx=.5,rely=1,y=-9,anchor="s")
        else:
            self.latest.place_forget()

    def to_end(self):
        self.feed.end_of_feed()
        self.focus_input()

    def home(self):
        w = self.panel_w
        view_h = self.feed.viewport.winfo_height()
        compact = w<640
        show_art = w>=642 and view_h >= 353
        key = (compact, show_art, w<443, view_h//14)
        if self.home_key==key:
            return
        self.home_key = key
        children_off(self.page)
        height = (337 if compact else 309 if show_art else 261) + (47 if self.root._obb_zoom > 100 else 0)
        top = max(11,round((view_h-height)*.43))
        hero = tk.Frame(self.page,bg=PAPER)
        hero.pack(fill="x",pady=(top,20 if not compact else 14))
        if show_art:
            pw=218 if w>738 else 178
            if self.images_enabled:
                if not self.home_art or self.home_art.width()!=pw:
                    self.home_art = ImageTk.PhotoImage(still_life(pw),master=self.root)
                labels(hero,"",image=self.home_art).pack(side="right",padx=(0,4))
            else:
                art = canvas(hero,width=pw,height=round(pw*144/252))
                art.pack(side="right",padx=(0,4))
                still_life(pw,art)
        words = tk.Frame(hero,bg=PAPER)
        words.pack(side="left",fill="x",expand=True)
        title,line = self.words.start_copy(compact,self.images_enabled)
        title_w = max(270,w-(pw+16 if show_art else 8))
        title_font = f(25 if compact else 32,True)
        labels(words,title,title_font,wraplength=title_w).pack(anchor="w",pady=(4,8))
        labels(words,line,reading(words,15 if compact else 16),fg=SUB,
               wraplength=max(275,w-(230 if show_art else 8))).pack(anchor="w",pady=(0,4))
        choices = tk.Frame(self.page,bg=PAPER)
        choices.pack(fill="x",pady=(1,18))
        self.starters = []
        for i,entry in enumerate(self.words.starters):
            btn = Starter(choices,entry,lambda q=entry[2]:self.example(q),compact)
            if compact:
                btn.pack(fill="x",pady=3)
            else:
                choices.grid_columnconfigure(i,weight=1,uniform="example")
                btn.grid(row=0,column=i,sticky="nsew",padx=(0 if i==0 else 6,0 if i==2 else 6))
            self.starters.append(btn)

    def example(self,text):
        if self.locked() or self.view:
            return
        self.cancel_delete()
        old = self.entry.get("1.0","end-1c")
        if old.strip() and old.strip()!=text:
            text = old.rstrip()+"\n"+text
        self.current.draft = text
        self.current.alert = ""
        self.write_entry(text,reset=False)
        self.reflect()
        self.focus_input()


    def show_current(self,placement="remember"):
        self.sidebar_list()
        self.generation += 1
        self.home_key = None
        self.last_body = None
        self.follow_btn = []
        self.source_btn = []
        self.past_button = None
        self.pending_text = None
        self.copy_buttons = []
        children_off(self.page)
        turns = self.current.turns
        if not turns and not self.locked():
            self.home()
        else:
            count = len(turns)
            if count>self.current.expanded:
                self.past_button = Action(self.page,self.words("earlier"),self.show_more,"up","outline")
                self.past_button.pack(pady=(9,14))
            for i,turn in enumerate(turns[-self.current.expanded:]):
                line = tk.Frame(self.page,bg=PAPER)
                line.pack(fill="x")
                if not i:
                    self.first_visible = line
                self.question_view(line,turn,turn["images"])
                self.response_view(line,turn,turn is turns[-1] and not self.locked())
            if self.locked():
                self.question_view(self.page,{"question":self.job.question,"photos":self.job.photos},None)
                self.pending_text = labels(self.page,self.words("working_line"),f(15,True),fg=BRONZE)
                self.pending_text.pack(anchor="w",pady=(12,35))
        if self.refresh_tag:
            self.root.after_cancel(self.refresh_tag)
        version = self.generation
        def scroll_when_ready():
            self.refresh_tag = None
            if self.closed or version!=self.generation or self.drawer:
                return
            self.feed.reheight()
            if placement=="top" or self.home_key is not None:
                self.feed.to_px(0)
            elif placement=="answer" and self.last_body is not None:
                area = self.feed.viewport.winfo_height()
                start = self.last_body.winfo_rooty()-self.feed.viewport.winfo_rooty()+self.feed.offset()
                self.feed.to_px(max(0,min(start-9,self.feed.total-area)))
            elif placement=="remember" and self.current.offset is not None:
                self.feed.to_px(self.current.offset)
            elif placement=="earlier":
                self.feed.to_px(max(0,self.feed.total-self.old_total+self.old_y))
            else:
                self.feed.end_of_feed()
        self.refresh_tag = self.root.after(30,scroll_when_ready)

    def show_more(self):
        self.old_total,self.old_y = self.feed.total,self.feed.offset()
        self.current.expanded += 8
        self.show_current("earlier")

    def question_view(self,outer,item,notes):
        question = item["question"]
        photos = item["photos"]
        row = tk.Frame(outer,bg=PAPER)
        row.pack(fill="x",pady=(16,8))
        font = tkfont.Font(root=row,font=reading(row))
        need = max([font.measure(line[:90])+4 for line in question[:800].splitlines()]+[40])
        if len(question)>800:
            need = COLUMN
        if photos:
            need = max(need,len(photos)*52)
        backing = canvas(row, width=1, height=56)
        backing.pack(fill="x")
        content = tk.Frame(backing,bg=PALE)
        frame_id = backing.create_window((0,9), anchor="ne", window=content,width=220)
        if photos:
            strip = tk.Frame(content,bg=PALE)
            strip.pack(anchor="e",pady=(0,5 if question else 0))
            for j,photo in enumerate(photos):
                thumb = put_thumb(strip,photo,j+1,lambda k=j:self.open_view(photos,notes,k),40)
                thumb.pack(side="left",padx=1)
        if question:
            PaperText(content,question,fg=INK,size=16,gap=4).pack(fill="x",pady=(2,0))
        def paint(e=None):
            w,h=backing.winfo_width(),backing.winfo_height()
            if w<60:
                return
            text_width = min(max(need,44),max(314,round(w*.79)-32),w-32)
            backing.coords(frame_id,w-16,10)
            backing.itemconfigure(frame_id,width=text_width)
            backing.delete("back")
            rect(backing,(w-text_width-31,1,w-1,h-1),15,PALE,tags=("back",))
            backing.tag_lower("back")
        def fit(evt):
            h=content.winfo_reqheight()+19
            if int(backing["height"])!=h:
                backing.configure(height=h)
        content.bind("<Configure>",fit)
        backing.bind("<Configure>",paint)

    def response_view(self,outer,item,last):
        card = tk.Frame(outer,bg=PAPER)
        card.pack(fill="x",pady=(5,18))
        self.last_body = card
        head = tk.Frame(card,bg=PAPER)
        head.pack(fill="x",pady=(0,8))
        mark = canvas(head,width=30,height=30)
        mark.pack(side="left")
        mark.create_image(15,15,image=self.mini_logo)
        labels(head,"orbuybag",f(17,True,"Segoe UI")).pack(side="left",padx=9)
        self.copy_action(head,self.words("copy_reply"),item["answer"]).pack(side="right")
        PaperText(card,item["answer"]).pack(fill="x",pady=(0,6))
        if item["photos"]:
            self.evidence_view(card,item)
        if item["sources"]:
            self.source_view(card,item)
        if last and item["suggestions"]:
            follow = tk.Frame(card,bg=PAPER)
            follow.pack(fill="x",pady=(12,3))
            labels(follow,self.words("suggest"),f(13,True),fg=SUB).pack(anchor="w",pady=(0,6))
            for phrase in item["suggestions"]:
                btn = Prompt(follow,phrase,lambda s=phrase:self.example(s))
                btn.pack(fill="x",pady=2)
                self.follow_btn.append(btn)
        edge(card).pack(fill="x",pady=(16,1))

    def evidence_view(self,parent,item):
        photos, notes = item["photos"],item["images"]
        holder = tk.Frame(parent,bg=WHITE,highlightbackground=LINE,highlightthickness=1)
        holder.pack(fill="x",pady=(8,11))
        panel = tk.Frame(holder,bg=WHITE)
        panel.pack(fill="x",padx=13,pady=(8,11))
        labels(panel,self.words("turn_photos"),f(13,True),fg=SUB).pack(anchor="w",pady=(2,7))
        for j,photo in enumerate(photos):
            source = notes.get(j+1,{})
            if j:
                edge(panel).pack(fill="x",pady=7)
            row = tk.Frame(panel,bg=WHITE)
            row.pack(fill="x")
            show = lambda k=j:self.open_view(photos,notes,k)
            put_thumb(row,photo,j+1,show,49).pack(side="left",anchor="n",padx=(0,10))
            count = len(source.get("boxes",[]))
            detail = self.words("mark_count",n=count) if count else self.words("view")
            Action(row,detail,show,tone="soft",px=13,h=37).pack(side="right",anchor="n",pady=8)
            desc = tk.Frame(row,bg=WHITE)
            desc.pack(side="left",fill="x",expand=True,padx=(0,7),pady=(4,0))
            title = self.words("number",n=j+1)
            if source.get("label"):
                title += "  ·  "+source["label"]
            PaperText(desc,title,size=15,fg=INK,gap=4).pack(fill="x")
            if source.get("advice"):
                PaperText(desc,source["advice"],size=14,fg=SUB,gap=4).pack(fill="x")
            elif not source.get("label") and not count:
                labels(desc,self.words("no_marks"),f(13),fg=SUB).pack(anchor="w")

    def source_view(self,parent,item):
        top = tk.Frame(parent,bg=PAPER)
        top.pack(fill="x",pady=(4,2))
        detail = tk.Frame(parent,bg=WHITE,highlightthickness=1,highlightbackground=LINE)
        count = len(item["sources"])
        def show():
            opened = item["opened"]
            btn.set(caption=self.words("less",n=count) if opened else self.words("more",n=count),
                    glyph="up" if opened else "sources")
            if not opened:
                detail.pack_forget()
                return
            if not detail.winfo_children():
                box = tk.Frame(detail,bg=WHITE)
                box.pack(fill="x",padx=14,pady=10)
                for n,(title,url) in enumerate(item["sources"],1):
                    if n>1:
                        edge(box).pack(fill="x",pady=8)
                    band = tk.Frame(box,bg=WHITE)
                    band.pack(fill="x")
                    labels(band,f"{n:02d}",f(14,True),fg=BRONZE).pack(side="left",padx=(0,9))
                    self.copy_action(band,self.words("copy_source"),"\n".join(filter(None,[title,url]))).pack(side="right")
                    if title:
                        PaperText(band,title,size=15,fg=INK,gap=4).pack(fill="x",expand=True,pady=(6,0))
                    if url:
                        PaperText(box,url,size=14,fg=SUB,gap=4).pack(fill="x",pady=(4,0))
            detail.pack(after=top,fill="x",pady=(3,4))
        def toggle():
            item["opened"] = not item["opened"]
            show()
        btn = Action(top,"",toggle,"sources","outline",h=38,w=176 if self.words.en else 142,px=14)
        btn.pack(side="left")
        self.source_btn.append(btn)
        show()

    def copy_action(self,parent,label,content):
        def copy():
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(content)
            except tk.TclError:
                self.notify(self.words("copy_error",keys="⌘+C" if MAC else "Ctrl+C"))
                return
            button.set(caption=self.words("copied"),glyph="tick")
            if getattr(button,"back_after",None):
                button.after_cancel(button.back_after)
            def reset():
                button.back_after=None
                button.set(caption=label,glyph="copy")
            button.back_after=button.after(1600,reset)
        button = Action(parent,label,copy,"copy","ghost",h=36,px=13,icon_size=16)
        self.copy_buttons.append(button)
        return button

    def pick(self):
        if not self.images_enabled:
            return
        if self.job or self.closed or self.view or self.drawer or len(self.current.photos)>=MAX_FILES:
            return
        self.cancel_delete()
        try:
            paths = choose_files(self.root,self.words,self.max_pixels)
        except Exception:
            self.notify(self.words("open_error"))
            return
        if paths and not self.closed:
            self.attach(paths)
        self.focus_input()

    def attach(self,paths):
        if not self.images_enabled or self.job or self.closed or self.view or self.drawer or not paths:
            return
        if len(paths)+len(self.current.photos)>MAX_FILES:
            self.notify(self.words("pick_limit"))
            return
        remaining = PHOTO_POOL-sum(s.photo_cost() for s in self.sessions)
        self._start(Job(self.current,"load",paths=tuple(paths),room=remaining,max_pixels=self.max_pixels))

    def remove_pick(self,index):
        if self.view or self.closed or (self.job and self.job.active(self.current)):
            return
        if 0<=index<len(self.current.photos):
            self.current.photos.pop(index)
        self.tray()
        self.dismiss()

    def send(self):
        if self.job or self.closed or self.view or self.drawer:
            return
        self.remember()
        if not self.current.draft.strip() and not self.current.photos:
            self.focus_input()
            return
        self.cancel_delete()
        self._start(Job(self.current,"ask", self.ask))

    def _start(self,job):
        self.current.alert = ""
        self.job = job
        try:
            self.job.thread.start()
        except RuntimeError:
            self.job = None
            self.notify(self.words("cannot_start" if self.images_enabled else "failed_text"))
            return
        self.poll_tag = self.root.after(50,self.poll)
        if job.kind=="ask":
            self.restore_draft()
            self.show_current("end")
            self.send_btn.focus_set()
        else:
            self.tray()
            self.reflect()

    def cancel(self):
        if self.job and self.job.active(self.current):
            self.job.stop.set()
            self.current.alert = (self.words("cancelled")
                                  if self.job.kind=="ask" else self.words("cancel_photo"))
            self.restore_draft()
            self.show_current("remember")
            self.focus_input()

    def trim_previews(self, finished):
        # Keep detailed previews for the newest photo turns across this window.
        # Older turns retain an upright thumbnail. Drafts are never evicted.
        if not finished["photos"]:
            return
        self._serial += 1
        finished["preview_order"] = self._serial
        threshold = self._serial - 8
        if threshold <= 0:
            return
        for session in self.sessions:
            for item in session.turns:
                if item.get("preview_order")==threshold:
                    for photo in item["photos"]:
                        photo.preview = b""
                    return

    def poll(self):
        self.poll_tag=None
        if self.closed or self.job is None:
            return
        if self.job.thread.is_alive():
            self.poll_tag = self.root.after(60,self.poll)
            return
        job,self.job = self.job,None
        owner = job.owner
        status = job.finish()
        if status=="cancelled" and owner in self.sessions and owner.alert==owner.words("cancelled"):
            owner.alert = ""
        if status=="ask":
            self.trim_previews(owner.turns[-1])
        if self.current is owner and status!="cancelled":
            if job.kind=="ask":
                self.restore_draft()
                self.show_current("answer" if status=="ask" else "remember")
                self.focus_input()
            else:
                self.tray()
                self.reflect()
        else:
            self.sidebar_list()
            self.tray()
            self.reflect()
        if owner is not self.current and status=="ask":
            owner.offset = None

    def close(self):
        if self.closed:
            return
        self.closed = True
        for name in ("poll_tag","resize_tag","refresh_tag"):
            ident = getattr(self,name,None)
            if ident:
                self.root.after_cancel(ident)
        if self.job:
            self.job.stop.set()
        for session in self.sessions:
            session.turns.clear()
            session.photos = []
            session.draft = ""
        self.sessions.clear()
        if hasattr(self.root,"_obb_icons"):
            self.root._obb_icons.clear()
        self.root.destroy()


class Prompt(Action):
    """A follow-up is inserted into the draft only. No one-click background call."""
    def __init__(self,parent,text,command):
        super().__init__(parent,text,command,w=1,h=44)
    def repaint(self,event=None):
        if not self.winfo_exists():
            return
        self.delete("all")
        w=self.winfo_width()
        if w<80:
            return
        node = self.create_text(14,12,text=self.caption,anchor="nw",fill=INK,font=reading(self,15),width=w-59)
        h=max(44,self.bbox(node)[3]+11)
        if int(self["height"])!=h:
            self.configure(height=h)
        bg = PALE if self._pressed else MIST if self._enter else WHITE
        r = rect(self,(2,2,w-2,h-2),12,bg,FOCUS if self._focus else LINE,2 if self._focus else 1)
        self.tag_lower(r)
        symbol(self,w-23,h/2,"arrow",SUB,17)


class LocalRoot(tk.Tk):
    def readprofile(self,*args,**kwargs):
        # No per-user Tcl/Python profile files needed.
        return None


def run(ask, *, demo=False, lang="zh", status="", photos=True, max_pixels=MAX_PIXELS):
    """Open a local chat window. The synchronous ask callback supplies all answers.

    demo selects fictional starter prompts and visible disclosure. It does not pick
    the backend. lang controls interface labels. photos=False bypasses image import,
    file selection and preview creation, even if Pillow is present.
    max_pixels is the host's per-photo cap for all formats (4, 12 or 25 MP by tier).
    The original dimensions are checked before decoding or preview downsampling.
    """
    if not callable(ask):
        raise TypeError(Words(lang)("no_host"))
    if photos:
        _pixel_limit(max_pixels, Words(lang))
    root = LocalRoot(className="orbuybag")
    root.withdraw()
    width = min(1280,max(440,root.winfo_screenwidth()-64))
    height = min(800,max(460,root.winfo_screenheight()-96))
    root.minsize(440,460)
    root.geometry(f"{width}x{height}")
    try:
        app = Studio(root,ask,demo=demo,lang=lang,status=status,photos=photos,max_pixels=max_pixels)
        root.deiconify()
        root.after_idle(app.focus_input)
        root.mainloop()
    finally:
        try:
            if root.winfo_exists():
                root.destroy()
        except tk.TclError:
            pass
