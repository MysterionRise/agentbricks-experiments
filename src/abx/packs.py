"""Content packs: one fictional universe each, the engine shared.

A pack is a folder under ``packs/`` with a ``pack.toml``. It names its corpus,
seed and (for newer packs) ontology, Genie spec and agent, and it can set
default ``Settings`` values such as the schema. ``halcyon`` is the frozen legacy
Knowledge Assistant baseline; ``novaclean`` is the main demo.

Inside a wheel task the package lives in site-packages, so the packs folder is
passed explicitly (``--packs-dir`` or ``ABX_PACKS_DIR``); from a checkout it
defaults to ``<repo>/packs``.
"""

from __future__ import annotations

import hashlib
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACK = "halcyon"


class PackError(ValueError):
    """A pack is missing or its pack.toml is malformed."""


@dataclass(frozen=True)
class Pack:
    """A loaded ``pack.toml`` with paths resolved against the pack folder."""

    name: str
    root: Path
    title: str = ""
    frozen: bool = False
    seed_sha8: str | None = None
    kinds: tuple[str, ...] = ()
    targets: tuple[str, ...] = ()
    corpus_rel: str = "corpus"
    seed_rel: str = "evals/seed.jsonl"
    settings: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def corpus_dir(self) -> Path:
        """Markdown documents the knowledge source ingests."""
        return self.root / self.corpus_rel

    @property
    def seed_path(self) -> Path:
        """Held-out evaluation seed."""
        return self.root / self.seed_rel

    def path(self, rel: str) -> Path:
        """Any other file in the pack, relative to its root."""
        return self.root / rel

    def seed_file_sha8(self) -> str:
        """First 8 hex characters of the seed file's sha256."""
        return hashlib.sha256(self.seed_path.read_bytes()).hexdigest()[:8]


def default_packs_dir() -> Path:
    """``ABX_PACKS_DIR`` if set, else ``<repo>/packs``."""
    env = os.environ.get("ABX_PACKS_DIR")
    return Path(env) if env else REPO_ROOT / "packs"


def list_packs(packs_dir: Path | None = None) -> list[str]:
    """Names of every folder with a pack.toml, sorted."""
    root = packs_dir or default_packs_dir()
    return sorted(p.parent.name for p in root.glob("*/pack.toml"))


def load_pack(name: str, packs_dir: Path | None = None) -> Pack:
    """Load ``<packs_dir>/<name>/pack.toml``."""
    root = (packs_dir or default_packs_dir()) / name
    toml_path = root / "pack.toml"
    if not toml_path.is_file():
        msg = f"pack {name!r} not found: {toml_path} does not exist"
        raise PackError(msg)
    data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    meta = data.get("pack", {})
    if meta.get("name", name) != name:
        msg = f"{toml_path}: [pack].name {meta.get('name')!r} does not match folder {name!r}"
        raise PackError(msg)
    return Pack(
        name=name,
        root=root,
        title=str(meta.get("title", "")),
        frozen=bool(meta.get("frozen", False)),
        seed_sha8=meta.get("seed_sha8"),
        kinds=tuple(meta.get("kinds", ())),
        targets=tuple(meta.get("targets", ())),
        corpus_rel=str(meta.get("corpus", "corpus")),
        seed_rel=str(meta.get("seed", "evals/seed.jsonl")),
        settings=dict(data.get("settings", {})),
        extra={k: v for k, v in data.items() if k not in {"pack", "settings"}},
    )
