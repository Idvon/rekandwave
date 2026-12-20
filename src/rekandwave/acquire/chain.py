"""Source-chain runner: ordered, skip-on-failure, match verification.

The acquirer walks the sources in order. For each source:
  1. ``search(artist, title)`` — any exception is contained and recorded;
  2. the hit is verified against the requested track (title/artist
     similarity, duration within tolerance when a reference duration is
     known); ambiguous or mismatching hits are skipped, never landed;
  3. ``download(hit, dest)`` — on failure the chain continues.

The first source that downloads a verified match wins.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from .land import landing_path
from .sources.base import Source, SourceHit, similarity, title_matches

log = logging.getLogger("rekandwave.acquire.chain")

# per-source attempt statuses
OK = "ok"
ERROR = "error"
NO_MATCH = "no_match"
MISMATCH = "mismatch"
DOWNLOAD_ERROR = "download_error"


@dataclass
class Attempt:
    source: str
    status: str
    error: str | None = None
    quality: str | None = None
    path: str | None = None


@dataclass
class AcquireOutcome:
    ok: bool
    source: str | None = None
    quality: str | None = None
    path: Path | None = None
    album: str | None = None
    genre: str | None = None
    cover_url: str | None = None
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "acquired" if self.ok else "failed"


def verify_match(
    hit: SourceHit,
    artist: str,
    title: str,
    ref_duration: float | None = None,
    *,
    title_threshold: float = 0.6,
    artist_threshold: float = 0.5,
    duration_tol_ratio: float = 0.15,
    duration_tol_seconds: float = 8.0,
) -> bool:
    """True when the hit plausibly is the requested track.

    Title and artist must be similar enough (guards against the search
    returning a different song with a close name). When a reference
    duration is known (track exists in some catalog) and the hit carries
    one too, the two must be within tolerance.
    """
    if not title_matches(hit.title, title):
        return False
    if similarity(hit.artist, artist) < artist_threshold:
        return False
    if ref_duration and hit.duration:
        tol = max(duration_tol_seconds, ref_duration * duration_tol_ratio)
        if abs(hit.duration - ref_duration) > tol:
            return False
    return True


class AcquisitionChain:
    """Ordered list of sources walked until one delivers a verified file."""

    def __init__(self, sources: list[Source], settings=None):
        self.sources = list(sources)
        self.settings = settings

    async def acquire(
        self,
        artist: str,
        title: str,
        dest_dir: Path,
        ref_duration: float | None = None,
    ) -> AcquireOutcome:
        s = self.settings
        title_threshold = getattr(s, "match_title_threshold", 0.6)
        artist_threshold = getattr(s, "match_artist_threshold", 0.5)
        dur_ratio = getattr(s, "duration_tolerance_ratio", 0.15)
        dur_seconds = getattr(s, "duration_tolerance_seconds", 8.0)

        outcome = AcquireOutcome(ok=False)
        for src in self.sources:
            # 1) search (contained)
            try:
                hit = await src.search(artist, title)
            except Exception as e:
                log.warning("source %s search failed: %s", src.name, e)
                outcome.attempts.append(Attempt(src.name, ERROR, error=str(e)))
                continue
            if hit is None:
                log.info("source %s: no match for %s - %s", src.name, artist, title)
                outcome.attempts.append(Attempt(src.name, NO_MATCH))
                continue

            # 2) verify (skip ambiguous rather than land a wrong file)
            if not verify_match(
                hit, artist, title, ref_duration,
                title_threshold=title_threshold,
                artist_threshold=artist_threshold,
                duration_tol_ratio=dur_ratio,
                duration_tol_seconds=dur_seconds,
            ):
                log.info(
                    "source %s: mismatch (got '%s' - '%s')",
                    src.name, hit.artist, hit.title,
                )
                outcome.attempts.append(Attempt(src.name, MISMATCH))
                continue

            # 3) download to a stable, collision-free landing path
            dest = landing_path(dest_dir, artist, title, src.default_ext)
            if dest.exists():
                # Already landed (idempotent re-run): skip the download.
                outcome.ok = True
                outcome.source = src.name
                outcome.quality = hit.quality
                outcome.path = dest
                outcome.album = hit.album
                outcome.genre = hit.genre
                outcome.cover_url = hit.cover_url
                outcome.attempts.append(
                    Attempt(src.name, OK, quality=hit.quality, path=str(dest))
                )
                log.info("already landed: %s", dest)
                return outcome
            try:
                path = await src.download(hit, dest)
            except Exception as e:
                log.warning("source %s download failed: %s", src.name, e)
                outcome.attempts.append(Attempt(src.name, DOWNLOAD_ERROR, error=str(e)))
                continue

            outcome.ok = True
            outcome.source = src.name
            outcome.quality = hit.quality
            outcome.path = path
            outcome.album = hit.album
            outcome.genre = hit.genre
            outcome.cover_url = hit.cover_url
            outcome.attempts.append(
                Attempt(src.name, OK, quality=hit.quality, path=str(path))
            )
            log.info(
                "acquired %s - %s via %s (%s) -> %s",
                artist, title, src.name, hit.quality, path,
            )
            return outcome

        log.info("all sources exhausted for %s - %s", artist, title)
        return outcome
