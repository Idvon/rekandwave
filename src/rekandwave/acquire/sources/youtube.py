"""YouTube source (yt-dlp, pinned in pyproject.toml).

Searches YouTube for "<artist> <title>" and downloads bestaudio of the
top result (up to 320 kbps aac / opus, no account needed).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from . import _ytdlp
from .base import Source, SourceHit


class YouTubeSource(Source):
    name = "youtube"
    default_ext = ".m4a"

    async def search(self, artist: str, title: str) -> SourceHit | None:
        hit = await asyncio.to_thread(_ytdlp.ytdlp_search, "ytsearch1:", artist, title)
        if hit is not None:
            hit.source = self.name
        return hit

    async def download(self, hit: SourceHit, dest: Path) -> Path:
        return await asyncio.to_thread(_ytdlp.ytdlp_download, hit, dest)
