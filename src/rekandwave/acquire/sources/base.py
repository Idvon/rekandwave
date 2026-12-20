"""Adapter interface for audio sources.

Every source in the acquisition chain implements:

    search(artist, title) -> SourceHit | None   best candidate or None
    download(hit, dest) -> Path                 write the audio, return real path

The chain runner (see ``chain.py``) walks the sources in order, skips
failures, and verifies each hit against the requested track before
accepting it. Adapters are independent: a broken library must not take
down the rest of the chain (lazy imports + broad error containment).
"""

from __future__ import annotations

import abc
import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

# Extensions the chain runner may request per source; adapters may return a
# different (actual) extension from download().
DEFAULT_EXT = ".mp3"


@dataclass
class SourceHit:
    """A candidate track found by a source."""

    source: str                      # source name, e.g. "youtube"
    artist: str
    title: str
    album: str | None = None
    genre: str | None = None
    duration: float | None = None    # seconds
    quality: str | None = None       # e.g. "320kbps", "128kbps", "bestaudio"
    cover_url: str | None = None
    raw: Any = field(default=None, repr=False)  # source-specific payload for download()


class Source(abc.ABC):
    """One audio source in the acquisition chain."""

    name: ClassVar[str] = "source"
    default_ext: ClassVar[str] = DEFAULT_EXT

    @abc.abstractmethod
    async def search(self, artist: str, title: str) -> SourceHit | None:
        """Find the best match for artist/title. Return None when nothing usable."""

    @abc.abstractmethod
    async def download(self, hit: SourceHit, dest: Path) -> Path:
        """Download ``hit`` to ``dest`` (a target file path) and return the
        actual path written (the extension may differ from ``dest``)."""

    async def close(self) -> None:
        """Release resources. Default: nothing to do."""


# --- shared text matching (also used by the chain runner) ---

_PUNCT_RE = re.compile(r"[^0-9a-zа-яё]+")


def norm(s: str | None) -> str:
    """Lowercase, punctuation-free, whitespace-collapsed form of a name."""
    return " ".join(_PUNCT_RE.sub(" ", (s or "").lower()).split())


def similarity(a: str | None, b: str | None) -> float:
    """0..1 fuzzy similarity of two names (normalized)."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def title_matches(hit_title: str, wanted_title: str) -> bool:
    """True when a candidate title plausibly is the wanted title.

    Handles the common "Artist - Title" / "Title (Official Video)" shapes:
    exact normalized match, containment, or high fuzzy ratio.
    """
    nt, nw = norm(hit_title), norm(wanted_title)
    if not nt or not nw:
        return False
    if nt == nw or nw in nt:
        return True
    return similarity(hit_title, wanted_title) >= 0.6
