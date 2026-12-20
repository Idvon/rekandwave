"""Minimal async Subsonic client for Navidrome.

Only the endpoints rekandwave needs. Navidrome speaks Subsonic 1.12.0 and
adds a `startScan` extension for triggering library scans.
"""

from __future__ import annotations

import httpx


class SubsonicError(RuntimeError):
    pass


class Subsonic:
    VERSION = "1.12.0"
    CLIENT = "rekandwave"

    def __init__(self, base_url: str, username: str, password: str):
        self.base = base_url.rstrip("/") + "/rest"
        self.auth = {"u": username, "p": password, "v": self.VERSION, "c": self.CLIENT}

    async def _call(self, client: httpx.AsyncClient, endpoint: str, **params) -> dict:
        url = f"{self.base}/{endpoint}.json"
        r = await client.get(url, params={**self.auth, "f": "json", **params})
        if r.status_code != 200:
            raise SubsonicError(f"{endpoint}: HTTP {r.status_code}")
        data = r.json()
        if data.get("status") != "ok":
            raise SubsonicError(f"{endpoint}: {data.get('message', 'unknown error')}")
        return data["subsonic-response"]

    # --- library & favorites ---
    # Note: Subsonic is per-authenticated-user. getStarred returns the
    # logged-in user's hearts and playlists are owned by the logged-in user.
    # There is NO Subsonic endpoint for play history — that comes from
    # ListenBrainz stats (see taste.py).

    async def get_songs(self, client: httpx.AsyncClient, count: int = 50000) -> list[dict]:
        """Whole library (id, name, artist, album, genre, duration, ...)."""
        data = await self._call(client, "getSongs", count=count)
        return data.get("songs", {}).get("song") or []

    async def get_favorites(self, client: httpx.AsyncClient) -> list[dict]:
        """The authenticated user's favorites (hearts)."""
        data = await self._call(client, "getStarred", count=5000)
        return data.get("starred", {}).get("song") or []

    # --- playlists ---

    async def get_playlists(self, client: httpx.AsyncClient) -> list[dict]:
        data = await self._call(client, "getPlaylists")
        return data.get("playlists", {}).get("playlist") or []

    async def find_playlist(self, client: httpx.AsyncClient, name: str) -> dict | None:
        for pl in await self.get_playlists(client):
            if pl.get("name") == name:
                return pl
        return None

    async def create_playlist(
        self, client: httpx.AsyncClient, name: str, public: bool = False
    ) -> str:
        data = await self._call(client, "createPlaylist", name=name, public=str(public).lower())
        return data["playlist"]["id"]

    async def update_playlist(
        self, client: httpx.AsyncClient, playlist_id: str, song_ids: list[str]
    ) -> None:
        """Replace the playlist contents with song_ids."""
        await self._call(
            client, "updatePlaylist", playlistId=playlist_id, songIds=",".join(song_ids)
        )

    async def delete_playlist(self, client: httpx.AsyncClient, playlist_id: str) -> None:
        await self._call(client, "deletePlaylist", playlistId=playlist_id)

    # --- Navidrome extension ---

    async def start_scan(self, client: httpx.AsyncClient) -> None:
        """Trigger a library scan (Navidrome-specific endpoint)."""
        await self._call(client, "startScan")
