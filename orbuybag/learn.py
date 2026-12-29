"""Train an original, compact query classifier entirely offline.

python -m orbuybag.learn --output my-queries.obm

Uses only the Python standard library. A training run sees question text, names,
aliases, titles and labels. It never requests a web page or reads chat history.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import random
from array import array
from collections import Counter
from pathlib import Path

from .catalog import EXAMPLE, digest, load_catalog, training_view
from .language import compact, tokens, vectorize
from .network import FORMAT, Encoder, _softmax, labels


def examples(rows):
    """Skip ambiguous exact aliases rather than learning a random answer."""
    by_key = {}
    for i, item in enumerate(rows):
        for text in [*item["queries"], *item["aliases"], item["title"], item["entity"]]:
            key = compact(text)
            if not key:
                continue
            existing = by_key.setdefault(key, (i, text))
            if existing is not None and existing[0] != i:
                by_key[key] = None
    return [entry for entry in by_key.values() if entry is not None]


def _encode(rows):
    samples = examples(rows)
    counts = Counter()
    for _, sentence in samples:
        counts.update(tokens(sentence).keys())
    # Keep rare accents, model codes and minority-language features when small.
    vocab = sorted(counts, key=lambda x: (-counts[x], x))[:48_000]
    if not vocab:
        raise ValueError("no trainable language features")
    mapping = {term: i for i, term in enumerate(vocab)}
    idf = {word: round(1 + .4 * math.log((len(samples) + 1) / (1 + counts[word])), 6)
           for word in vocab}
    names = labels(rows)
    encoded = []
    covered = set()
    for case_id, sentence in samples:
        x = [(mapping[k], v) for k, v in vectorize(sentence, idf).items()]
        if not x:
            continue
        row = rows[case_id]
        y = (case_id, names[1].index(row["category"]), names[2].index(row["topic"]))
        encoded.append((x, y))
        covered.add(case_id)
    if len(covered) != len(rows):
        raise ValueError("give each case at least one distinctive query")
    return vocab, list(idf.values()), encoded, names


def _quantize(matrix):
    peak = max(abs(v) for row in matrix for v in row)
    scale = max(peak / 127, 1e-9)
    data = array("b", (round(v / scale) for row in matrix for v in row))
    return {"scale": scale, "data": base64.b64encode(data).decode("ascii")}


def _step(x, y, embedding, heads, width, rate):
    hidden = [0.] * width
    dim = range(width)
    for ix, weight in x:
        e = embedding[ix]
        for j in dim:
            hidden[j] += e[j] * weight
    h = [math.tanh(z) for z in hidden]
    grad = [0.] * width
    loss = 0.
    for mat, gold, coeff in zip(heads, y, (1., .22, .16)):
        if len(mat) == 1:
            continue
        scores = [sum(row[j] * h[j] for j in dim) for row in mat]
        probs = _softmax(scores)
        loss -= coeff * math.log(max(1e-20, probs[gold]))
        probs[gold] -= 1.
        for row, err in zip(mat, probs):
            delta = rate * coeff * err
            for j in dim:
                grad[j] += delta * row[j]
                row[j] -= delta * h[j]
    back = [g * (1 - val * val) for g, val in zip(grad, h)]
    for ix, weight in x:
        e = embedding[ix]
        for j in dim:
            e[j] -= weight * back[j]
    return loss


def train(rows, *, width=32, epochs=18, seed=271, progress=None):
    """Return a data-only int8 model. Training is deterministic for a given Python build."""
    if not (8 <= width <= 128 and 1 <= epochs <= 200):
        raise ValueError("invalid width or epoch count")
    if not 2 <= len(rows) <= 512:
        raise ValueError("the reference trainer supports 2 to 512 cases")
    rows = training_view(rows)
    rng = random.Random(seed)
    terms, idf, data, names = _encode(rows)

    def matrix(n, sigma):
        return [[rng.uniform(-sigma, sigma) for _ in range(width)] for _ in range(n)]

    embed = matrix(len(terms), .15)
    heads = [matrix(len(group), .28) for group in names]
    for epoch in range(epochs):
        rng.shuffle(data)
        total = 0.
        rate = (.35 if width <= 48 else .26) * (1 - .76 * epoch / epochs)
        for x, y in data:
            if len(x) >= 4 and epoch + 2 < epochs:
                # Drop some subwords so that alternate phrasing still matters.
                used = [(ix, val) for ix, val in x if rng.random() > .14] or x
            else:
                used = x
            total += _step(used, y, embed, heads, width, rate)
        if progress:
            progress(epoch + 1, len(data), total / len(data))
    out = {
        "format": FORMAT, "catalog": digest(rows), "width": width,
        "terms": terms, "idf": idf, "embedding": _quantize(embed),
        "output": _quantize([row for group in heads for row in group]),
        "training": {"examples": len(data), "epochs": epochs, "seed": seed},
    }
    out["checksum"] = digest(out)
    return out


def save(model, destination):
    payload = json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n"
    # Never overwrite a user's existing model.
    with Path(destination).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=EXAMPLE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=18)
    parser.add_argument("--width", type=int, default=32)
    options = parser.parse_args(argv)
    if options.output.exists():
        parser.error("output exists, choose a new filename")
    rows = load_catalog(options.catalog)
    spec = train(rows, epochs=options.epochs, width=options.width)
    Encoder(spec, rows)
    save(spec, options.output)
    Encoder.load(options.output, rows)
    print(f"Saved a local model for {len(rows)} cases, {spec['training']['examples']} examples.")


if __name__ == "__main__":
    main()

