"""Select a local budget before decoding or loading an optional encoder.

The estimate is a routing hint, not a reservation. It uses current headroom,
accounts for common Linux container limits and never inspects user files.
"""
from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

MIB = 1 << 20
PROFILES = ("text", "lite", "standard", "performance")


@dataclass(frozen=True)
class Capacity:
    free_mib: int | None
    commit_mib: int | None
    cpus: int


@dataclass(frozen=True)
class Budget:
    profile: str
    megapixels: int
    max_side: int
    threads: int
    allow_encoder: bool
    reason: str

    def describe(self):
        return asdict(self)


def _windows():
    class Status(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32), ("load", ctypes.c_uint32),
            ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
            ("commit", ctypes.c_uint64), ("commit_free", ctypes.c_uint64),
            ("virtual", ctypes.c_uint64), ("virtual_free", ctypes.c_uint64),
            ("extended", ctypes.c_uint64),
        ]
    status = Status()
    status.size = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return status.available // MIB, min(status.commit_free, status.virtual_free) // MIB


def _number(path):
    try:
        value = path.read_text("ascii").strip()
        return int(value) if value.isdecimal() else None
    except (OSError, ValueError):
        return None


def _levels(root, relative):
    """Walk visible ancestors, including the container root."""
    clean = relative.strip("/")
    parts = clean.split("/") if clean else []
    if len(parts) > 48 or any(p in {"", ".", ".."} or "\\" in p for p in parts):
        return (root,)
    return tuple(root.joinpath(*parts[:i]) for i in range(len(parts), -1, -1))


def _limits(avail, cpus, root, memberships):
    groups = {(root, "v2"), (root / "memory", "memory"), (root / "cpu", "cpu")}
    for line in memberships.splitlines():
        fields = line.split(":", 2)
        if len(fields) != 3 or not fields[2].startswith("/"):
            continue
        for kind in fields[1].split(","):
            if kind not in {"", "cpu", "memory"}:
                continue
            base = root / kind if kind else root
            groups.update((p, kind or "v2") for p in _levels(base, fields[2]))
    for group, kind in groups:
        if kind != "cpu":
            names = (("memory.max", "memory.current") if kind == "v2" else
                     ("memory.limit_in_bytes", "memory.usage_in_bytes"))
            limit, used = (_number(group / name) for name in names)
            if limit is not None and used is not None:
                headroom = max(0, limit - used) // MIB
                avail = headroom if avail is None else min(avail, headroom)
        if kind == "v2":
            try:
                first, second = (group / "cpu.max").read_text("ascii").split()
                quota, period = int(first), int(second)
            except (OSError, ValueError):
                continue
        elif kind == "cpu":
            quota, period = (_number(group / name) for name in ("cpu.cfs_quota_us", "cpu.cfs_period_us"))
        else:
            continue
        if quota and period and min(quota, period) > 0:
            cpus = min(cpus, max(1, quota // period))
    return avail, cpus


def _linux(cpus):
    avail = None
    with open("/proc/meminfo", encoding="ascii") as info:
        for line in info:
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) // 1024
                break
    try:
        membership = Path("/proc/self/cgroup").read_text("utf-8")
    except (OSError, UnicodeError):
        membership = ""
    return _limits(avail, cpus, Path("/sys/fs/cgroup"), membership)


def _darwin():
    # Optional on macOS. Without a measurement the selector stays in lite mode.
    try:
        import psutil
        return max(0, int(psutil.virtual_memory().available) // MIB)
    except (ImportError, OSError, AttributeError, RuntimeError, ValueError):
        return None


def capacity() -> Capacity:
    cpus = max(1, os.cpu_count() or 1)
    try:
        if hasattr(os, "sched_getaffinity"):
            cpus = max(1, min(cpus, len(os.sched_getaffinity(0))))
    except OSError:
        pass
    free = commit = None
    try:
        if sys.platform == "win32":
            free, commit = _windows()
        elif sys.platform.startswith("linux"):
            free, cpus = _linux(cpus)
        elif sys.platform == "darwin":
            free = _darwin()
        elif hasattr(os, "sysconf") and "SC_AVPHYS_PAGES" in os.sysconf_names:
            pages, size = os.sysconf("SC_AVPHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
            if pages >= 0 and size > 0:
                free = pages * size // MIB
    except (OSError, AttributeError, IndexError, ValueError):
        pass
    return Capacity(free, commit, cpus)


def choose(requested="auto", hardware=None, *, reserve=(384, 512)) -> Budget:
    """A requested profile is a ceiling. Never force loading under pressure."""
    if requested not in ("auto", *PROFILES):
        raise ValueError("unknown resource profile")
    hw = hardware or capacity()
    known = [m - r for m, r in zip((hw.free_mib, hw.commit_mib), reserve) if m is not None]
    remaining = min(known) if known else None
    if remaining is None:
        possible, reason = 1, "unknown-headroom"
    elif remaining < 200:
        possible, reason = 0, "limited-headroom"
    elif remaining < 1120 or sys.maxsize <= 2 ** 32:
        possible, reason = 1, "conserve-memory"
    elif remaining < 3000 or hw.cpus < 6:
        possible, reason = 2, "single-image"
    else:
        possible, reason = 3, "parallel-encoder"
    ceiling = 3 if requested == "auto" else PROFILES.index(requested)
    mode = min(possible, ceiling)
    cpu = max(1, hw.cpus)
    params = [
        (0, 0, 1, False),
        (4, 256, 1, False),
        (12, 512, 1, True),
        (25, 512, min(4, cpu // 2), True),
    ][mode]
    return Budget(PROFILES[mode], *params, "requested" if mode < possible else reason)

