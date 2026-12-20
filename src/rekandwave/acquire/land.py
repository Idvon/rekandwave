"""Landing: stable filenames, ID3 tagging, Navidrome scan trigger.

Files land in ``settings.landing_dir`` — a subfolder inside the Navidrome
music root, so a plain library scan picks them up.

Filenames are ``Artist - Title.<ext>``, sanitized. They are *stable* (the
same track always maps to the same name, so re-runs are idempotent) and
*collision-free* (if the plain name is already taken by another file, a
short content-independent hash of the track name is appended).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path

log = logging.getLogger("rekandwave.acquire.land")

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MAX_STEM = 150


def sanitize(name: str) -> str:
    """Make a string safe as a filename stem."""
    s = _INVALID_CHARS.sub(" ", name or "")
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:_MAX_STEM].strip() or "unknown"


def track_hash(artist: str, title: str) -> str:
    """Stable 8-hex digest identifying a track name pair."""
    key = f"{(artist or '').lower().strip()}|{(title or '').lower().strip()}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]


def landing_path(landing_dir: Path, artist: str, title: str, ext: str) -> Path:
    """Stable, collision-free destination for a track.

    Every file is named ``Artist - Title-<hash8><ext>`` where the hash is a
    short digest of the (artist, title) pair. This is:
      * stable — the same track always maps to the same name (idempotent
        re-runs; an existing file means the track was already landed);
      * collision-free — different tracks get different names even when
        their sanitized stems coincide (e.g. "AC/DC" vs "AC DC");
      * deterministic — no dependence on arrival order or directory history.
    """
    stem = f"{sanitize(artist)} - {sanitize(title)}"
    return landing_dir / f"{stem}-{track_hash(artist, title)}{ext}"


def _cover_format(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def tag_file(
    path: Path,
    *,
    title: str,
    artist: str,
    album: str | None = None,
    genre: str | None = None,
    cover_bytes: bytes | None = None,
) -> None:
    """Tag an audio file in place (ID3 for mp3, MP4/vorbis tags otherwise).

    Cover is embedded when provided and recognizable (JPEG/PNG).
    Tagging failures are logged, not raised — a landed file without tags is
    still playable.
    """
    from mutagen.flac import FLAC
    from mutagen.id3 import APIC, ID3, TALB, TCON, TIT2, TPE1
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.oggvorbis import OggVorbis

    ext = path.suffix.lower()
    cover = None
    if cover_bytes:
        fmt = _cover_format(cover_bytes)
        if fmt:
            cover = (cover_bytes, fmt)

    try:
        if ext == ".mp3":
            try:
                tag = ID3(str(path))
            except FileNotFoundError:
                tag = ID3()
            tag["TIT2"] = TIT2(encoding=3, text=title)
            tag["TPE1"] = TPE1(encoding=3, text=artist)
            if album:
                tag["TALB"] = TALB(encoding=3, text=album)
            if genre:
                tag["TCON"] = TCON(encoding=3, text=genre)
            if cover:
                data, mime = cover
                kind = 3 if mime == "image/jpeg" else 6  # JPEG / PNG
                tag["APIC"] = APIC(
                    encoding=3, mime=mime, type=kind, desc="cover", data=data
                )
            tag.save(str(path), v1=1, v2=3)
        elif ext in (".m4a", ".mp4", ".m4b", ".m4p", ".aac"):
            audio = MP4(str(path))
            tags = audio.tags or audio.makekey()
            tags["\xa9nam"] = [title]
            tags["\xa9ART"] = [artist]
            if album:
                tags["\xa9alb"] = [album]
            if genre:
                tags["\xa9gen"] = [genre]
            if cover:
                data, mime = cover
                fmt = MP4Cover.FORMAT_JPEG if mime == "image/jpeg" else MP4Cover.FORMAT_PNG
                tags["covr"] = [MP4Cover(data, imageformat=fmt)]
            audio.save()
        elif ext in (".ogg", ".opus", ".flac"):
            # Vorbis-comment style tags (Vorbis / FLAC share the API).
            audio = FLAC(str(path)) if ext == ".flac" else OggVorbis(str(path))
            audio["title"] = [title]
            audio["artist"] = [artist]
            if album:
                audio["album"] = [album]
            if genre:
                audio["genre"] = [genre]
            audio.save()
        else:
            # e.g. .webm (matroska) — mutagen has no tagger for it; the file
            # still plays, it just lacks tags. yt-dlp is steered away from
            # webm (m4a preferred) so this is rare.
            log.info("skipping tags: no mutagen tagger for %s (%s)", ext, path)
            return
    except Exception as e:
        log.warning("tagging failed for %s: %s", path.name, e)
        return


async def fetch_cover(http, url: str | None) -> bytes | None:
    """Download a cover image, or None on any failure."""
    if not url:
        return None
    try:
        r = await http.get(url, timeout=30)
        r.raise_for_status()
        data = r.content
        return data if _cover_format(data) else None
    except Exception as e:
        log.debug("cover fetch failed (%s): %s", url, e)
        return None


async def land_and_tag(
    http,
    path: Path,
    *,
    title: str,
    artist: str,
    album: str | None = None,
    genre: str | None = None,
    cover_url: str | None = None,
) -> None:
    """Fetch the cover (if any) and tag the landed file."""
    cover = await fetch_cover(http, cover_url)
    await asyncio.to_thread(
        tag_file, path,
        title=title, artist=artist, album=album, genre=genre, cover_bytes=cover,
    )


async def trigger_scan(sub, http) -> None:
    """Trigger a Navidrome library scan (Navidrome-specific endpoint)."""
    if sub is None:
        log.info("no subsonic client; skipping Navidrome scan")
        return
    await sub.start_scan(http)
    log.info("Navidrome scan triggered")
