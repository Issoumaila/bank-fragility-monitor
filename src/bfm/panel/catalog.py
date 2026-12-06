"""MDRM catalog: which Call Report items feed which variable."""

import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import yaml

MDRM_RE = re.compile(r"^[A-Z]{4}[A-Z0-9]{4}$")


@dataclass(frozen=True)
class Variable:
    name: str
    candidates: tuple[str, ...]
    combine: str = "first"
    modules: tuple[str, ...] = ()
    note: str = ""
    verified: bool = False


def load_catalog(path: str | Path | None = None) -> dict[str, Variable]:
    """Load and validate the catalog (the packaged one by default)."""
    if path is None:
        text = resources.files("bfm.panel").joinpath("mdrm_catalog.yaml").read_text("utf-8")
    else:
        text = Path(path).read_text("utf-8")
    raw = yaml.safe_load(text)["variables"]

    catalog = {}
    for name, spec in raw.items():
        candidates = tuple(spec["candidates"])
        bad = [c for c in candidates if not MDRM_RE.match(c)]
        if not candidates or bad:
            raise ValueError(f"{name}: invalid MDRM codes {bad or candidates}")
        combine = spec.get("combine", "first")
        if combine not in {"first", "sum"}:
            raise ValueError(f"{name}: combine must be 'first' or 'sum', got {combine!r}")
        catalog[name] = Variable(
            name=name,
            candidates=candidates,
            combine=combine,
            modules=tuple(spec.get("modules", [])),
            note=spec.get("note", ""),
            verified=bool(spec.get("verified", False)),
        )
    return catalog
