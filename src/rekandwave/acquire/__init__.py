"""Phase 2 — acquisition chain.

Downloads pending tracks (recommended but not yet in the library) through a
priority-ordered source chain and lands them in
/mnt/storage/media/music/rekandwave/ (inside the Navidrome scan root), then
triggers a Navidrome scan.

Planned chain (all free tiers, no paid subscriptions):
    1. YouTube        yt-dlp (official audio)
    2. JioSaavn       SaavnAPI (320 kbps)
    3. SoundCloud     official API (free client credentials)
    4. Hitmos         hitmos (RU aggregator)
    5. Yandex Music   yandex-music (free, 128 kbps, experimental)
    6. VK Music       vkpymusic (free, 64 kbps, experimental)
Optional, flag-gated: Bandcamp, Internet Archive, FMA/Jamendo, CN (pymusic-dl).

Not implemented yet (see openspec/changes/add-rekandwave, Phase 2).
"""

from __future__ import annotations


class AcquireNotAvailable(RuntimeError):
    pass


async def acquire_pending(user: str, pending: list[dict], settings, state) -> list[dict]:
    raise AcquireNotAvailable("acquisition is not implemented yet (Phase 2)")
