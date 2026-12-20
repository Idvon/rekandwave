"""SoundCloud source (via yt-dlp ``scsearch1:``).

The design allows "official API (free client credentials) or yt-dlp";
yt-dlp is used here — no credentials to manage, same pinned dependency
as the YouTube adapter.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from . import _ytdlp
from .base import Source, SourceHit


class SoundCloudSource(Source):
    name = "soundcloud"
    default_ext = ".m4a"

    async def search(self, artist: str, title: str) -> SourceHit | None:
        hit = await asyncio.to_thread(_ytdlp.ytdlp_search, "scsearch1:", artist, title)
        if hit is not None:
            hit.source = self.name
        return hit

    async def download(self, hit: SourceHit, dest: Path) -> Path:
        return await asyncio.to_thread(_ytdlp.ytdlp_download, hit, dest)
