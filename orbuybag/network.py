"""Query encoder and three supervised heads, with standard-library inference.

A file contains only JSON metadata and signed int8 arrays. No Python objects
or embedded code are deserialized. A model binds to one ordered catalog.
"""
from __future__ import annotations

import base64
import math
from array import array
from dataclasses import dataclass
from pathlib import Path

from .catalog import digest, read_json, training_view
from .language import vectorize

FORMAT = "orbuybag.query.v1"


def labels(rows):
    return [[r["id"] for r in rows], sorted({r["category"] for r in rows}),
            sorted({r["topic"] for r in rows})]


def _matrix(encoded, height, width):
    scale = float(encoded["scale"])
    if not (0 < scale < 100):
        raise ValueError("invalid matrix scale")
    raw = base64.b64decode(encoded["data"], validate=True)
    if len(raw) != height * width:
        raise ValueError("invalid matrix size")
    return array("b", raw), scale


def _softmax(values):
    high = max(values)
    weights = [math.exp(x - high) for x in values]
    total = math.fsum(weights)
    return [w / total for w in weights]


@dataclass(frozen=True)
class Prediction:
    cases: dict[str, float]
    categories: dict[str, float]
    topics: dict[str, float]
    coverage: float


class Encoder:
    """A learned subword embedding bag, tanh bottleneck and linear outputs."""

    def __init__(self, spec, rows):
        if spec["format"] != FORMAT or spec["catalog"] != digest(training_view(rows)):
            raise ValueError("model and catalog do not match")
        self.names = labels(rows)
        self.width = w = spec["width"]
        vocab = spec["terms"]
        if type(w) is not int or not 8 <= w <= 256 or not 1 <= len(vocab) <= 100_000:
            raise ValueError("invalid encoder dimensions")
        if not all(isinstance(k, str) and 0 < len(k) <= 1200 for k in vocab):
            raise ValueError("invalid token")
        self.ids = {word: i for i, word in enumerate(vocab)}
        weights = spec["idf"]
        if (len(self.ids) != len(vocab) or len(weights) != len(vocab)
                or not all(isinstance(x, (int, float)) and 0 < x <= 32 for x in weights)):
            raise ValueError("invalid vocabulary")
        self.idf = dict(zip(vocab, weights))
        self.embedding = _matrix(spec["embedding"], len(vocab), w)
        self.output = _matrix(spec["output"], sum(map(len, self.names)), w)

    @classmethod
    def load(cls, path: Path, rows) -> Encoder:
        obj = read_json(path, 48_000_000)
        if not isinstance(obj, dict) or obj.pop("checksum", None) != digest(obj):
            raise ValueError("invalid model file")
        return cls(obj, rows)

    def predict(self, text: str) -> Prediction:
        vec = vectorize(text, self.idf)
        raw = vectorize(text)
        coverage = sum(raw[k] ** 2 for k in vec)
        if not vec:
            return Prediction({}, {}, {}, 0.)
        embed, scale = self.embedding
        w = self.width
        result = [0.] * w
        for token, strength in vec.items():
            offset = w * self.ids[token]
            factor = strength * scale
            for j in range(w):
                result[j] += embed[offset + j] * factor
        output, scale = self.output
        hidden = [math.tanh(value) * scale for value in result]
        at = 0
        heads = []
        for names in self.names:
            scores = []
            for _ in names:
                scores.append(sum(output[at + i] * val for i, val in enumerate(hidden)))
                at += w
            heads.append(dict(zip(names, _softmax(scores))))
        return Prediction(*heads, min(1., coverage))

