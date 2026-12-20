"""Phase 2 — acquisition chain.

Downloads pending tracks (selected in the daily mix but not yet in the
library) through a priority-ordered source chain and lands them in the
landing folder (a subfolder inside the Navidrome scan root), tags them,
and triggers a Navidrome scan.

Planned chain (all free tiers, no paid subscriptions):
    1. YouTube        yt-dlp (official audio)
    2. JioSaavn       SaavnAPI (320 kbps)
    3. SoundCloud     yt-dlp (scsearch1:)
    4. Yandex Music   yandex-music (free, 128 kbps, experimental)
    5. VK Music       vkpymusic (free, 64 kbps, experimental)
(Hitmos was in the original design; the PyPI package of that name is an
unrelated AI terminal assistant — see openspec change notes.)

Isolation: acquisition runs in its own task; a source failure (or the
whole acquisition) never breaks the recommendation core.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from .chain import AcquisitionChain
from .land import land_and_tag, trigger_scan
from .sources import build_sources

log = logging.getLogger("rekandwave.acquire")

RESULTS_KEEP = 500


def _track_fields(item) -> tuple[str, str]:
    """(artist, title) from a pending entry (dict or mix.Track)."""
    if isinstance(item, dict):
        return item.get("artist") or "", item.get("title") or ""
    return getattr(item, "artist", "") or "", getattr(item, "title", "") or ""


async def acquire_pending(
    user: str,
    pending: list,
    settings,
    state,
    sub=None,
    http=None,
) -> list[dict]:
    """Acquire the pending (not-in-library) tracks of a mix.

    ``pending`` entries are dicts or ``mix.Track`` objects with at least
    ``artist`` and ``title``. Returns one result dict per track:
    ``{artist, title, status, source, quality, path, error, attempts, ts}``.
    Results are also recorded in state under ``acquire/results.json``.
    A Navidrome scan is triggered when at least one file landed.
    """
    pending = [p for p in pending if _track_fields(p)[0] and _track_fields(p)[1]]
    if not pending:
        return []

    own_http = False
    if http is None:
        import httpx

        http = httpx.AsyncClient(timeout=60, follow_redirects=True)
        own_http = True

    landed_any = False
    results: list[dict] = []
    try:
        chain = AcquisitionChain(build_sources(settings, http), settings)
        landing_dir = Path(settings.landing_dir)
        landing_dir.mkdir(parents=True, exist_ok=True)

        for i, item in enumerate(pending):
            artist, title = _track_fields(item)
            result = {
                "ts": int(time.time()),
                "artist": artist,
                "title": title,
                "status": "failed",
                "source": None,
                "quality": None,
                "path": None,
                "error": None,
                "attempts": [],
            }
            try:
                outcome = await chain.acquire(artist, title, landing_dir)
            except Exception as e:  # chain-level containment
                log.exception("acquire %s - %s crashed: %s", artist, title, e)
                result["error"] = f"chain error: {e}"
                results.append(result)
                continue

            for a in outcome.attempts:
                result["attempts"].append(
                    {
                        "source": a.source,
                        "status": a.status,
                        **({"error": a.error} if a.error else {}),
                    }
                )
            if outcome.ok and outcome.path is not None:
                # Tag (title/artist/album/genre/cover where available).
                await land_and_tag(
                    http,
                    outcome.path,
                    title=title,
                    artist=artist,
                    album=outcome.album,
                    genre=outcome.genre,
                    cover_url=outcome.cover_url,
                )
                result.update(
                    status=outcome.status,
                    source=outcome.source,
                    quality=outcome.quality,
                    path=str(outcome.path),
                )
                landed_any = True
            else:
                result["error"] = "all sources failed"
            results.append(result)

            if i < len(pending) - 1 and settings.acquire_delay_seconds > 0:
                await asyncio.sleep(settings.acquire_delay_seconds)
    finally:
        if own_http:
            await http.aclose()

    # Record per-track results (source, quality, status).
    history = state.load(("acquire", "results.json"), default=[]) or []
    history.extend(results)
    state.save(("acquire", "results.json"), history[-RESULTS_KEEP:])

    if landed_any:
        try:
            await trigger_scan(sub, http)
        except Exception as e:
            log.warning("Navidrome scan trigger failed: %s", e)

    log.info(
        "acquisition for %s done: %d/%d acquired",
        user,
        sum(1 for r in results if r["status"] == "acquired"),
        len(results),
    )
    return results
