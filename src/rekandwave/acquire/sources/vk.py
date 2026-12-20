"""VK Music source (vkpymusic, free tier, experimental).

Token comes from the environment (one-shot ``tools/vk-token.py``). The
fixed VK mobile-app user agent/client id are the public constants shipped
in vkpymusic (``VkMobileClient``). HLS (AES-128) streams are decrypted by
the library's pyav downloader; plain URLs are fetched directly.

Quality is capped at 64 kbps for free accounts.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from .base import Source, SourceHit, similarity, title_matches

log = logging.getLogger("rekandwave.acquire.vk")

FREE_QUALITY = "64kbps"


class VkSource(Source):
    name = "vk"
    default_ext = ".mp3"

    def __init__(self, token: str, http):
        from vkpymusic import Service, VkMobileClient

        self._http = http
        self._token = token
        self._service = Service(VkMobileClient.user_agent, token)

    async def search(self, artist: str, title: str) -> SourceHit | None:
        try:
            songs = await self._service.search_songs_by_text_async(f"{artist} {title}", count=10)
        except Exception as e:
            log.warning("vk search failed: %s", e)
            return None
        best, best_score = None, 0.0
        for s in songs or []:
            t_ok = title_matches(s.title or "", title)
            if not t_ok and similarity(s.title, title) < 0.5:
                continue
            score = (1.0 if t_ok else similarity(s.title, title)) * 0.6 + similarity(s.artist, artist) * 0.4
            if score > best_score:
                best, best_score = s, score
        if best is None:
            return None
        return SourceHit(
            source=self.name,
            artist=best.artist or artist,
            title=best.title or title,
            duration=float(best.duration) if best.duration else None,
            quality=FREE_QUALITY,
            raw={"song": best},
        )

    async def download(self, hit: SourceHit, dest: Path) -> Path:
        from vkpymusic.utils import download_m3u8_as_mp3_pyav

        song = hit.raw["song"]
        url = song.url
        if not url:
            raise RuntimeError("vk song has no download url")
        if "index.m3u8" in url:
            # HLS + AES-128; the library decrypts and muxes to mp3.
            await asyncio.to_thread(download_m3u8_as_mp3_pyav, url, str(dest))
        else:
            r = await self._http.get(url)
            r.raise_for_status()
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(r.content)
            tmp.rename(dest)
        return dest
