"""Entry points for the offline demo, desktop app and terminal."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from importlib.util import find_spec
from pathlib import Path

from . import __version__, create
from .language import english
from .machine import PROFILES, capacity, choose


def installed(name):
    try:
        return find_spec(name) is not None
    except (ValueError, ImportError):
        return False


def print_reply(result):
    print(result["answer"])
    for image in result["images"]:
        print(f"\n[{image['index']}] {image['label']}\n{image['advice']}")
    for source in result["sources"]:
        print(f"\n{source['title']}\n{source['url']}")
    if result["suggestions"]:
        print()
        for suggestion in result["suggestions"][:2]:
            print("  › " + suggestion)


def photo(path):
    """Check the local file first, including on hosts without Tk."""
    import os
    import stat

    raw = os.fspath(path)
    if raw.startswith(("//", "\\\\")) or "://" in raw:
        raise ValueError("choose a file on a local drive")
    if os.name == "nt":
        import ctypes
        import re

        if (path.drive and not re.fullmatch("[A-Za-z]:", path.drive)) or ":" in raw[len(path.drive):]:
            raise ValueError("choose a local path")
    path = Path(os.path.abspath(raw))
    if os.name == "nt":
        kind = ctypes.WinDLL("kernel32.dll", winmode=0x800).GetDriveTypeW
        if kind(ctypes.c_wchar_p(path.anchor)) not in {2, 3, 5, 6}:
            raise ValueError("choose a local drive")
    for part in [*reversed(path.parents), path]:
        entry = part.lstat()
        if stat.S_ISLNK(entry.st_mode) or getattr(entry, "st_file_attributes", 0) & 0x441400:
            raise ValueError("choose a local file without links or cloud placeholders")
    if not stat.S_ISREG(entry.st_mode) or not 0 < entry.st_size <= 10 * 1024 * 1024:
        raise ValueError("choose a regular file of 1 byte to 10 MiB")
    with path.open("rb") as stream:
        data = stream.read(10 * 1024 * 1024 + 1)
    if not 0 < len(data) <= 10 * 1024 * 1024:
        raise ValueError("each image must be between 1 byte and 10 MiB")
    return data


def terminal(assistant):
    en = assistant.lang == "en"
    print("orbuybag", __version__, "·", "offline" if en else "离线")
    history = []
    print_reply(assistant.ask("hello" if en else "你好"))
    print("/new  ·  /exit")
    while True:
        try:
            q = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if q in ("/exit", "/quit", "退出"):
            return
        if q in ("/new", "重来"):
            history.clear()
            print("New chat." if en else "已开始新对话。")
            continue
        if not q:
            continue
        try:
            response = assistant.ask(q, [], history)
        except ValueError as err:
            print(str(err), file=sys.stderr)
            continue
        print_reply(response)
        history = (history + [dict(question=q, answer=response["answer"], state=response["state"])])[-8:]


def desktop(assistant):
    from .studio import run
    en = assistant.lang == "en"
    status = (("Offline demo" if en else "离线演示") if assistant.demo else
              ("Local library" if en else "本机知识"))
    run(assistant.ask, demo=assistant.demo, lang=assistant.lang, status=status,
        photos=assistant.budget.profile != "text" and installed("PIL") and installed("numpy"),
        max_pixels=max(4, assistant.budget.megapixels) * 1_000_000)


def main(argv=None, *, defaults=None):
    parser = argparse.ArgumentParser(prog="orbuybag", description="A local assistant for luxury goods.")
    parser.add_argument("--version", action="version", version=__version__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--ask", help="ask one question, then exit")
    group.add_argument("--chat", action="store_true", help="chat in this terminal")
    group.add_argument("--gui", action="store_true", help="open the desktop app")
    group.add_argument("--doctor", action="store_true", help="report the local resource budget")
    group.add_argument("--demo", action="store_true", help="run a short offline example")
    parser.add_argument("--profile", default="auto", choices=("auto", *PROFILES))
    parser.add_argument("--lang", choices=("zh", "en"), default="zh", help="interface language")
    parser.add_argument("--image", type=Path, action="append", default=[], help="optional local still photo")
    parser.add_argument("--json", action="store_true", help="machine-readable response to --ask or --demo")
    parser.add_argument("--catalog", type=Path, help="local JSON case library")
    parser.add_argument("--model", type=Path, help="matching local query model from orbuybag.learn")
    parser.add_argument("--vision-model", type=Path, help="optional local image encoder")
    parser.add_argument("--lexical", action="store_true", help="skip the trained text model")
    parser.set_defaults(**(defaults or {}))
    args = parser.parse_args(argv)
    if args.image and (args.chat or args.gui or args.demo or args.doctor):
        parser.error("use --image alone or with --ask")
    if len(args.image) > 6:
        parser.error("up to six images per turn")
    reserve = getattr(args, "reserve", (384, 512))
    if args.doctor:
        machine = capacity()
        budget = choose(args.profile, machine, reserve=reserve)
        deps = {name: installed(name) for name in ("tkinter", "numpy", "PIL", "onnxruntime")}
        report = dict(budget.describe(), capacity=asdict(machine), modules_found=deps,
                      reserve_mib=list(reserve), profile_requested=args.profile,
                      photos_enabled=budget.profile != "text" and deps["numpy"] and deps["PIL"])
        print(json.dumps(report))
        return 0
    try:
        with create(catalog=args.catalog, model=None if args.lexical else args.model,
                    profile=args.profile, learn_demo=not args.lexical, reserve=reserve,
                    vision_model=args.vision_model, lang=args.lang,
                    vision_heads=getattr(args, "vision_heads", None)) as assistant:
            if args.chat:
                terminal(assistant)
            elif args.gui or not (args.demo or args.ask is not None or args.image or args.json):
                try:
                    desktop(assistant)
                except ImportError:
                    print("Tk desktop unavailable. Use --chat.", file=sys.stderr)
                    if not sys.stdin.isatty():
                        return 2
                    terminal(assistant)
                except Exception as error:
                    if error.__class__.__name__ != "TclError":
                        raise
                    print("No Tk display. Use --chat or --ask.", file=sys.stderr)
                    if not sys.stdin.isatty():
                        return 2
                    terminal(assistant)
            else:
                q = args.ask or ""
                if args.demo:
                    first = next(iter(assistant.index.rows.values()))
                    if assistant.demo:
                        first = assistant.index.rows.get("demo-bag", first)
                    q = next((s for s in first["queries"] if english(s) == (args.lang == "en")),
                             first["queries"][0])
                    if not args.json:
                        print("> " + q)
                pics = []
                for path in args.image:
                    pics.append(photo(path))
                    if sum(map(len, pics)) > 32 * 1024 * 1024:
                        raise ValueError("photos exceed the 32 MiB turn limit")
                result = assistant.ask(q, pics)
                if args.json:
                    print(json.dumps(result, ensure_ascii=True))
                else:
                    print_reply(result)
    except (OSError, KeyError, TypeError, ValueError) as err:
        parser.error(str(err))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

