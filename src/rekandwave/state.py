"""JSON state persistence under the mounted state dir (/data).

Layout:
    taste/<user>.json   per-user taste profile
    mix_history.json    recent daily mixes (drives "recently served" dedup)
    wave/               Phase 3 wave sessions
    acquire/            Phase 2 acquisition queue / logs

Writes are atomic (tmp file + rename in the same directory).
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .taste import TasteProfile


class State:
    def __init__(self, root: str):
        self.root = Path(root)
        (self.root / "taste").mkdir(parents=True, exist_ok=True)

    def _path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    def load(self, path: tuple[str, ...], default=None):
        p = self._path(*path)
        if not p.exists():
            return default
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save(self, path: tuple[str, ...], obj) -> None:
        p = self._path(*path)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=f".{p.name}.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=1)
            os.replace(tmp, p)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # --- convenience accessors ---

    def load_profile(self, user: str) -> "TasteProfile | None":
        raw = self.load(("taste", f"{user}.json"))
        return TasteProfile.from_dict(raw) if raw else None

    def save_profile(self, user: str, profile: "TasteProfile") -> None:
        self.save(("taste", f"{user}.json"), profile.to_dict())

    def load_mix_history(self) -> list[dict]:
        return self.load(("mix_history.json"), default=[]) or []

    def save_mix_history(self, mixes: list[dict], keep: int = 90) -> None:
        self.save(("mix_history.json"), mixes[-keep:])
