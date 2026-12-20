"""Shared yt-dlp helpers (YouTube and SoundCloud adapters).

yt-dlp is blocking, so every call runs in a worker thread. The yt-dlp
version is pinned in pyproject.toml; bump deliberately.
"""

from __future__ import annotations

from pathlib import Path

from .base import SourceHit


def ytdlp_search(search_prefix: str, artist: str, title: str) -> SourceHit | None:
    """Search ``<search_prefix><artist> <title>`` and return the top hit.

    ``search_prefix`` is e.g. ``"ytsearch1:"`` or ``"scsearch1:"``.
    """
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "extract_flat": True,
        "skip_unavailable_video": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"{search_prefix}{artist} {title}", download=False)
    if not info:
        return None
    entries = info.get("entries") or [info]
    entry = next((e for e in entries if e), None)
    if entry is None:
        return None
    url = entry.get("webpage_url") or entry.get("url")
    if not url:
        return None
    return SourceHit(
        source=entry.get("__extractor_key", ""),
        artist=entry.get("uploader") or artist,
        title=entry.get("title") or title,
        duration=entry.get("duration"),
        quality="bestaudio",
        cover_url=entry.get("thumbnail"),
        raw={"url": url},
    )


def ytdlp_download(hit: SourceHit, dest: Path) -> Path:
    """Download bestaudio of ``hit.raw['url']`` to ``dest``.

    yt-dlp replaces the template extension with the real container
    extension (m4a/webm/mp3), so the returned path may differ from
    ``dest`` in suffix.
    """
    import yt_dlp

    url = hit.raw["url"]
    written: list[str] = []

    def hook(d: dict) -> None:
        if d.get("status") == "downloaded" and d.get("filepath"):
            written.append(d["filepath"])

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "bestaudio[ext=m4a]/bestaudio[ext=mp3]/bestaudio",
        "outtmpl": str(dest),
        "progress_hooks": [hook],
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        ret = ydl.download([url])
    if ret != 0:
        raise RuntimeError(f"yt-dlp exited with {ret} for {url}")
    if written:
        return Path(written[-1])
    # Fallback: yt-dlp wrote <stem>.<something> next to dest.
    candidates = sorted(dest.parent.glob(dest.stem + ".*"))
    if candidates:
        return candidates[0]
    raise RuntimeError(f"yt-dlp reported success but no file was found near {dest}")
