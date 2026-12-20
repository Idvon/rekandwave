"""JioSaavn source (SaavnAPI package, module ``JioSaavn`` — fully async).

Free 320 kbps audio, no account. Search returns formatted song dicts;
the decrypted direct media URL is fetched with the shared httpx client.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .base import Source, SourceHit, similarity, title_matches

log = logging.getLogger("rekandwave.acquire.jiosaavn")


def _parse_duration(m: str | None) -> float | None:
    """JioSaavn duration is a "M:SS" string."""
    if not m:
        return None
    try:
        mins, secs = m.split(":")
        return int(mins) * 60 + int(secs)
    except (ValueError, AttributeError):
        return None


def _pick(results: list[dict], artist: str, title: str) -> dict | None:
    """Best candidate by title+artist similarity; None if nothing plausible."""
    best, best_score = None, 0.0
    for r in results:
        t_ok = title_matches(r.get("song") or "", title)
        a_score = similarity(r.get("primary_artists"), artist)
        if not t_ok and similarity(r.get("song"), title) < 0.5:
            continue
        score = (1.0 if t_ok else similarity(r.get("song"), title)) * 0.6 + a_score * 0.4
        if score > best_score:
            best, best_score = r, score
    return best


class SaavnSource(Source):
    name = "jiosaavn"
    default_ext = ".m4a"

    def __init__(self, http):
        self._http = http  # shared httpx.AsyncClient

    async def search(self, artist: str, title: str) -> SourceHit | None:
        from JioSaavn import search as saavn_search

        try:
            results = await saavn_search(f"{artist} {title}", limit=10)
        except Exception as e:
            log.warning("jiosaavn search failed: %s", e)
            return None
        r = _pick(results or [], artist, title)
        if r is None or not r.get("media_url"):
            return None
        return SourceHit(
            source=self.name,
            artist=r.get("primary_artists") or artist,
            title=r.get("song") or title,
            album=r.get("album"),
            duration=_parse_duration(r.get("duration")),
            quality="320kbps",
            cover_url=r.get("image"),
            raw={"media_url": r["media_url"], "id": r.get("id")},
        )

    async def download(self, hit: SourceHit, dest: Path) -> Path:
        url = hit.raw["media_url"]
        async with self._http.stream("GET", url) as r:
            r.raise_for_status()
            tmp = dest.with_suffix(dest.suffix + ".part")
            with open(tmp, "wb") as f:
                async for chunk in r.aiter_bytes(1 << 16):
                    f.write(chunk)
        tmp.rename(dest)
        return dest
