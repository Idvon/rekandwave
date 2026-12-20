"""Yandex Music source (yandex-music 3.x, free tier, experimental).

Access + refresh tokens come from the environment (populated by the
deployment's Clan vars). On an unauthorized API call the access token is
refreshed once via the OAuth refresh grant, so the user never
re-authenticates as long as the refresh token is alive.

Quality is capped at 128 kbps for free accounts.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .base import Source, SourceHit, similarity, title_matches

log = logging.getLogger("rekandwave.acquire.yandex")

# Public OAuth creds of the official Yandex Music Android app; the same
# constants the yandex-music library embeds for its device flow. The
# refresh grant requires a client, and this is the one the library uses.
_OAUTH_TOKEN_URL = "https://oauth.yandex.ru/token"
_CLIENT_ID = "23cabbbdc6cd418abb4b39c32c41195d"
_CLIENT_SECRET = "53bc75238f0c4d08a118e51fe9203300"  # noqa: S105

FREE_BITRATE_KBPS = 128


class YandexSource(Source):
    name = "yandex"
    default_ext = ".mp3"

    def __init__(self, access_token: str, refresh_token: str, http):
        from yandex_music import ClientAsync

        self._http = http
        self._refresh_token = refresh_token
        self._client = ClientAsync(token=access_token)

    # --- token handling ---

    async def _refresh_access_token(self) -> bool:
        if not self._refresh_token:
            return False
        try:
            r = await self._http.post(
                _OAUTH_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh_token,
                    "client_id": _CLIENT_ID,
                    "client_secret": _CLIENT_SECRET,
                },
            )
            r.raise_for_status()
            body = r.json()
        except Exception as e:
            log.warning("yandex token refresh failed: %s", e)
            return False
        token = body.get("access_token")
        if not token:
            log.warning("yandex token refresh returned no access_token")
            return False
        from yandex_music import ClientAsync

        self._client = ClientAsync(token=token)
        log.info("yandex access token refreshed")
        return True

    async def _call(self, factory, refresh: bool = True):
        from yandex_music.exceptions import UnauthorizedError

        try:
            return await factory()
        except UnauthorizedError:
            if not refresh or not await self._refresh_access_token():
                raise
            return await factory()

    # --- Source interface ---

    async def search(self, artist: str, title: str) -> SourceHit | None:
        from yandex_music.exceptions import YandexMusicError

        try:
            res = await self._call(lambda: self._client.search(f"{artist} {title}", type_="track"))
        except YandexMusicError as e:
            log.warning("yandex search failed: %s", e)
            return None
        tracks = (res.tracks.results if res and res.tracks else None) or []
        best, best_score = None, 0.0
        for t in tracks:
            if not t.available:
                continue
            a_name = ", ".join(a.name for a in (t.artists or []) if a.name)
            t_ok = title_matches(t.title or "", title)
            if not t_ok and similarity(t.title, title) < 0.5:
                continue
            score = (1.0 if t_ok else similarity(t.title, title)) * 0.6 + similarity(a_name, artist) * 0.4
            if score > best_score:
                best, best_score = t, score
        if best is None:
            return None
        album = best.albums[0].title if best.albums else None
        return SourceHit(
            source=self.name,
            artist=", ".join(a.name for a in (best.artists or []) if a.name) or artist,
            title=best.title or title,
            album=album,
            duration=(best.duration_ms or 0) / 1000 or None,
            quality=f"{FREE_BITRATE_KBPS}kbps",
            cover_url=best.cover_uri,
            raw={"track": best},
        )

    async def download(self, hit: SourceHit, dest: Path) -> Path:
        from yandex_music.exceptions import UnauthorizedError

        track = hit.raw["track"]

        async def _dl() -> None:
            await track.download_async(str(dest), codec="mp3", bitrate_in_kbps=FREE_BITRATE_KBPS)

        try:
            await _dl()
        except UnauthorizedError:
            if not await self._refresh_access_token():
                raise
            track.client = self._client  # rebind to the refreshed client
            await _dl()
        return dest
