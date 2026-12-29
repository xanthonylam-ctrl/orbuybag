"""Text-first assistant API. Each instance owns its catalog, not your chat."""
from __future__ import annotations

from pathlib import Path
from threading import RLock

from .answer import respond
from .catalog import EXAMPLE, digest, load_catalog
from .context import resolve
from .machine import choose
from .network import Encoder
from .retrieval import Index

MAX_IMAGE = 10 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024


class Assistant:
    """Create an offline assistant from a local dataset and optional model.

    When the example catalog is used, a small fresh model is learned from the
    fictional examples in memory. Nothing is downloaded or written to disk.
    Pass learn_demo=False for a retrieval-only baseline.
    """

    def __init__(self, catalog=None, model=None, *, profile="auto", learn_demo=True,
                 vision_model=None, vision_heads=None, reserve=(384, 512), lang="zh"):
        if lang not in ("en", "zh"):
            raise ValueError("lang must be zh or en")
        self.lang = lang
        self.reserve = reserve
        self.profile = profile
        self.vision_model = vision_model
        self.vision_heads = vision_heads
        self.budget = choose(profile, reserve=reserve)
        source = Path(catalog) if catalog else EXAMPLE
        rows = load_catalog(source)
        self.demo = all(r["id"].startswith("demo-") for r in rows)
        if any(r["id"].startswith("demo-") != self.demo for r in rows):
            raise ValueError("do not mix fictional cases with reference material")
        self.revision = digest(rows)[:20]
        encoder = None
        if model is not None:
            encoder = Encoder.load(Path(model), rows)
        elif learn_demo and source.resolve() == EXAMPLE.resolve() and self.demo:
            from .learn import train
            encoder = Encoder(train(rows, width=24, epochs=12), rows)
        self.index = Index(rows, encoder)
        self._vision = None
        self._lock = RLock()

    def ask(self, question="", photos=None, history=None):
        """Answer a turn, using up to eight prior question/answer/state records.

        Photos must be the bytes from this turn. The returned state holds case
        identifiers and a catalog revision, never image bytes or a transcript.
        """
        if not isinstance(question, str) or len(question) > 4096:
            raise ValueError("expected up to 4096 characters")
        photos = () if photos is None else photos
        history = () if history is None else history
        if not isinstance(photos, (list, tuple)) or len(photos) > 6:
            raise ValueError("expected up to six photos")
        if not isinstance(history, (list, tuple)):
            raise ValueError("history must be a sequence")
        if any(not isinstance(p, bytes) or not p or len(p) > MAX_IMAGE for p in photos):
            raise ValueError("photos must be nonempty bytes, no more than 10 MiB each")
        if sum(map(len, photos)) > MAX_TOTAL:
            raise ValueError("photo input exceeds 32 MiB")
        question = question.strip()
        if not question and not photos:
            question = "help" if self.lang == "en" else "你好"
        with self._lock:
            turn = resolve(self.index, question, history[-8:], self.revision)
            result = respond(self.index, question, turn, self.revision, self.demo, photos)
            if photos:
                from .vision import Pipeline
                if self._vision is None:
                    self._vision = Pipeline(profile=self.profile, reserve=self.reserve,
                                            model=self.vision_model, heads=self.vision_heads)
                language = turn.lang if question else self.lang
                summary, items = self._vision.inspect(photos, question, language)
                result["images"] = items
                result["answer"] = "\n\n".join(p for p in (summary, result["answer"]) if p)
                result["state"]["lang"] = language
            return result

    def close(self):
        with self._lock:
            if self._vision is not None:
                self._vision.close()
                self._vision = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

