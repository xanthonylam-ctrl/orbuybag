# SPDX-License-Identifier: Apache-2.0
"""Offline still-image input and optional CPU features for SigLIP2 Base.

Public API: decode(image_bytes), Encoder(model_path=None, *, threads=1).
The model and its runtime are deliberately absent from the decode path.
"""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import struct
from threading import Lock
import warnings
import zlib

import numpy as np
from PIL import Image, ImageFile, ImageOps

__all__ = ["decode", "Encoder", "MODEL_SHA256"]

MODEL_SHA256 = "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad"
_MODEL_LENGTH = 371_807_752
_INPUT_LIMIT = 25_000_000
_PREVIEW_LIMIT = 512


def _bounded(n: int, upper: int, label: str) -> int:
    if type(n) is not int or not 1 <= n <= upper:
        raise ValueError(f"{label} must be an integer between 1 and {upper}")
    return n


def _pixels(w: int, h: int, budget: int) -> None:
    if min(w, h) <= 0 or w * h > budget:
        raise ValueError("image exceeds the configured pixel budget")


def _chunks(blob: bytes, png: bool):
    """Iterate length-delimited chunks without copying compressed data."""
    view = memoryview(blob)
    cursor = 8 if png else 12
    read_length = struct.Struct(">I" if png else "<I").unpack_from
    while cursor < len(blob):
        if len(blob) - cursor < 8:
            raise ValueError("truncated image container")
        name_at = cursor + (4 if png else 0)
        name = blob[name_at:name_at + 4]
        size = read_length(blob, cursor + (0 if png else 4))[0]
        begin = cursor + 8
        end = begin + size
        cursor = end + (4 if png else size % 2)
        if cursor > len(blob):
            raise ValueError("incomplete image chunk")
        if png and zlib.crc32(view[name_at:end]) != read_length(blob, end)[0]:
            raise ValueError("bad PNG checksum")
        yield name, view[begin:end]


def _identify(blob: bytes, budget: int) -> str:
    if blob.startswith(b"\xff\xd8\xff") and blob.endswith(b"\xff\xd9"):
        return "JPEG"
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        parts = _chunks(blob, True)
        header, body = next(parts, (None, b""))
        if header != b"IHDR" or len(body) != 13:
            raise ValueError("missing PNG dimensions")
        _pixels(*struct.unpack_from(">II", body), budget)
        for kind, body in parts:
            if kind in {b"acTL", b"fcTL", b"fdAT", b"IHDR"}:
                raise ValueError("expected a single still PNG")
            if kind == b"IEND":
                if not body and next(parts, None) is None:
                    return "PNG"
                break
        raise ValueError("invalid PNG ending")
    if blob.startswith(b"RIFF") and blob[8:12] == b"WEBP":
        if int.from_bytes(blob[4:8], "little") != len(blob) - 8:
            raise ValueError("invalid WebP length")
        images = 0
        for kind, piece in _chunks(blob, False):
            if kind in {b"ANMF", b"ANIM"}:
                raise ValueError("animated WebP is unsupported")
            if kind == b"VP8X":
                if len(piece) != 10 or piece[0] & 2:
                    raise ValueError("invalid or animated WebP")
                _pixels(int.from_bytes(piece[4:7], "little") + 1,
                        int.from_bytes(piece[7:10], "little") + 1, budget)
            if kind == b"VP8L":
                if len(piece) < 5 or piece[0] != 47:
                    raise ValueError("invalid lossless WebP")
                packed = int.from_bytes(piece[1:5], "little")
                _pixels(1 + (packed & 16383), 1 + ((packed >> 14) & 16383), budget)
                images += 1
            if kind == b"VP8 ":
                if len(piece) < 10 or piece[3:6] != b"\x9d\x01\x2a":
                    raise ValueError("invalid lossy WebP")
                x, y = struct.unpack_from("<HH", piece, 6)
                _pixels(x & 16383, y & 16383, budget)
                images += 1
        if images == 1:
            return "WEBP"
    raise ValueError("expected a complete single-frame JPEG, PNG or WebP")


def _white(image: Image.Image) -> Image.Image:
    if image.mode.startswith("I;16"):
        samples = np.asarray(image, dtype=np.uint16)
        luma = np.empty(samples.shape, np.uint8)
        # Keep temporary arithmetic bounded, even on high-bit-depth scans.
        np.floor_divide(samples, 257, out=luma, casting="unsafe")
        if "transparency" in image.info:
            luma[samples == image.info["transparency"]] = 255
        return Image.fromarray(luma).convert("RGB")
    if "A" in image.getbands() or "transparency" in image.info:
        out = Image.new("RGB", image.size, "white")
        rgba = image if image.mode == "RGBA" else image.convert("RGBA")
        out.paste(rgba, (0, 0), rgba)
        return out
    return image if image.mode == "RGB" else image.convert("RGB")


def decode(data: bytes, *, max_pixels: int = _INPUT_LIMIT,
           max_side: int = _PREVIEW_LIMIT) -> np.ndarray:
    """Return an owned, upright H×W×3 RGB uint8 array on a white background.

    Budgets can only be lowered. The pixel budget applies before decoding.
    EXIF orientation precedes aspect-preserving resizing. No file I/O.
    """
    if not isinstance(data, bytes):
        raise TypeError("expected bytes, not a path or stream")
    _bounded(max_side, _PREVIEW_LIMIT, "max_side")
    _bounded(max_pixels, _INPUT_LIMIT, "max_pixels")
    fmt = _identify(data, max_pixels)
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise ValueError("the host must use strict image decoding")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            warnings.filterwarnings("error", category=UserWarning, module=r"PIL\..*")
            with Image.open(io.BytesIO(data), formats=(fmt,)) as opened:
                _pixels(*opened.size, max_pixels)
                if (opened.format != fmt or getattr(opened, "is_animated", False)
                        or getattr(opened, "n_frames", 1) != 1):
                    raise ValueError("expected one still image")
                opened.load()
                ImageOps.exif_transpose(opened, in_place=True)
                rgb = _white(opened)
                rgb.thumbnail((max_side, max_side), resample=Image.Resampling.LANCZOS)
                return np.array(rgb, copy=True, dtype=np.uint8, order="C")
    except (OSError, Image.DecompressionBombError, UserWarning, SyntaxError, EOFError,
            OverflowError, IndexError, struct.error, zlib.error) as error:
        raise ValueError("unreadable image") from error


def _local_file(name: str | os.PathLike[str] | None) -> Path:
    if name is None:
        return Path(__file__).resolve().parent / "models" / "vision_model.onnx"
    raw = os.fspath(name)
    if not isinstance(raw, str) or not raw or "\0" in raw:
        raise ValueError("provide a local model file")
    canonical = raw.replace("\\", "/")
    if "://" in canonical or canonical.startswith("//") or canonical.lower().startswith("file:"):
        raise ValueError("remote paths and URLs are not accepted")
    return Path(raw).absolute()


def _checked_model(path: Path) -> Path:
    """A single supported graph, checked before the inference library is loaded."""
    if not path.is_file():
        raise FileNotFoundError("place the supported vision_model.onnx locally or pass model_path")
    resolved = path.resolve(strict=True)
    if str(resolved).replace("\\", "/").startswith("//"):
        raise ValueError("a local model is required")
    fingerprint = hashlib.sha256()
    with resolved.open("rb") as handle:
        if os.fstat(handle.fileno()).st_size != _MODEL_LENGTH:
            raise ValueError("unexpected model length")
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            fingerprint.update(block)
    if fingerprint.hexdigest() != MODEL_SHA256:
        raise ValueError("unexpected model SHA-256")
    return resolved


def _available_cpus() -> int:
    if hasattr(os, "sched_getaffinity"):
        try:
            return max(1, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    return os.cpu_count() or 1


def _session(path: Path, threads: int):
    local = _checked_model(path)
    try:
        import onnxruntime as ort
    except ImportError as error:
        raise RuntimeError("CPU inference requires the optional onnxruntime package") from error
    if "CPUExecutionProvider" not in ort.get_available_providers():
        raise RuntimeError("CPUExecutionProvider is required")
    ort.disable_telemetry_events()
    config = ort.SessionOptions()
    config.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    config.intra_op_num_threads = threads
    config.inter_op_num_threads = 1
    config.enable_cpu_mem_arena = False
    config.enable_mem_pattern = False
    config.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    config.log_severity_level = 3
    for option in ("intra", "inter"):
        config.add_session_config_entry(f"session.{option}_op.allow_spinning", "0")
    providers = ["CPUExecutionProvider"]
    engine = ort.InferenceSession(str(local), sess_options=config, providers=providers)
    engine.disable_fallback()
    if engine.get_providers() != providers:
        raise RuntimeError("unexpected inference provider")
    names = [param.name for param in engine.get_inputs()]
    outputs = {param.name for param in engine.get_outputs()}
    if names != ["pixel_values"] or outputs != {"last_hidden_state", "pooler_output"}:
        raise RuntimeError("unexpected graph interface")
    return engine


def _tensor(rgb: np.ndarray) -> np.ndarray:
    if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
            or rgb.ndim != 3 or rgb.shape[-1] != 3):
        raise ValueError("RGB must be an H×W×3 uint8 array")
    _pixels(*rgb.shape[:2], _INPUT_LIMIT)
    with Image.fromarray(np.ascontiguousarray(rgb)) as image:
        for long_side in (_PREVIEW_LIMIT, 256):
            if max(image.size) > long_side:
                image.thumbnail((long_side, long_side), resample=Image.Resampling.LANCZOS)
        with image.resize((224, 224), resample=Image.Resampling.BILINEAR) as square:
            arr = np.asarray(square, dtype=np.float32)
            return np.ascontiguousarray((arr / 127.5 - 1).transpose(2, 0, 1)[None, ...])


def _unit(x: np.ndarray) -> np.ndarray:
    lengths = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.maximum(lengths, 1e-8)


def _summarize(tensor: np.ndarray, hidden: np.ndarray, pool: np.ndarray) -> np.ndarray:
    """Four normalized descriptors in a fixed order, without category-specific rules."""
    if hidden.shape != (1, 196, 768) or pool.shape != (1, 768):
        raise ValueError("unexpected feature shape")
    if any(x.dtype != np.float32 or not np.isfinite(x).all() for x in (hidden, pool)):
        raise ValueError("invalid feature values")

    # Model patches form a 14×14 grid. Compare each patch with the perimeter,
    # combining embedding novelty, RGB contrast and within-patch texture.
    perimeter = np.ones((14, 14), dtype=bool)
    perimeter[1:-1, 1:-1] = False
    rim = perimeter.reshape(-1)
    patches = _unit(hidden[0])
    reference = _unit(patches[rim].mean(axis=0))
    novelty = 1.0 - patches @ reference
    pixels = np.ascontiguousarray(np.moveaxis(tensor[0], 0, -1))
    tiles = pixels.reshape(14, 16, 14, 16, 3).swapaxes(1, 2).reshape(196, 256, 3)
    means = tiles.mean(axis=1)
    contrast = np.linalg.norm(means - np.median(means[rim], axis=0), axis=1)
    texture = np.minimum(1.0, tiles.std(axis=1).mean(axis=1) * 5.0)
    scores = novelty + contrast * 0.15 + texture * 0.25
    scores[rim] = 0
    weights = np.maximum(0.0, scores) ** 1.5
    subject = _unit(weights @ patches)
    rows = np.stack((hidden[0].mean(axis=0), subject, subject - reference * 0.4, pool[0]))
    # The intermediate half-precision rounding is part of the representation.
    result = _unit(rows).astype("<f2").astype(np.float32, order="C")
    if not np.isfinite(result).all() or np.any(np.linalg.norm(result, axis=1) < 0.998):
        raise ValueError("degenerate feature rows")
    return result


class Encoder:
    """A lazy CPU encoder. Reuse one instance across photos to avoid reloads."""

    def __init__(self, model_path: str | os.PathLike[str] | None = None, *, threads: int = 1):
        self._path = _local_file(model_path)
        self._threads = min(_bounded(threads, 4, "threads"), _available_cpus())
        self._guard = Lock()
        self._engine = None

    @property
    def threads(self) -> int:
        """Maximum number of threads requested for an ORT operator."""
        return self._threads

    @property
    def loaded(self) -> bool:
        return self._engine is not None

    def encode(self, rgb: np.ndarray) -> np.ndarray:
        """Return four C-contiguous float32 vectors, shape (4, 768)."""
        with self._guard:
            tensor = _tensor(rgb)
            if self._engine is None:
                self._engine = _session(self._path, self._threads)
            tokens, pooled = self._engine.run(
                ["last_hidden_state", "pooler_output"], {"pixel_values": tensor}
            )
            return _summarize(tensor, tokens, pooled)

    def close(self) -> None:
        """Release the CPU session. A subsequent encode loads it again."""
        with self._guard:
            self._engine = None

    def __enter__(self) -> Encoder:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
