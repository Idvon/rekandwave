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
        # Navidrome serves the Subsonic API at /rest/<method>.view (the .json
        # suffix 404s). The response format comes from the f=json param and
        # every call requires the v (API version) param, both already in self.auth.
        url = f"{self.base}/{endpoint}.view"
        r = await client.get(url, params={**self.auth, "f": "json", **params})
        if r.status_code != 200:
            raise SubsonicError(f"{endpoint}: HTTP {r.status_code}")
        resp = r.json().get("subsonic-response", {})
        if resp.get("status") != "ok":
            err = resp.get("error") or {}
            msg = err.get("message") or resp.get("message") or "unknown error"
            raise SubsonicError(f"{endpoint}: {msg}")
        return resp

    # --- library & favorites ---
    # Note: Subsonic is per-authenticated-user. getStarred returns the
    # logged-in user's hearts and playlists are owned by the logged-in user.
    # There is NO Subsonic endpoint for play history — that comes from
    # ListenBrainz stats (see taste.py).

    async def get_songs(self, client: httpx.AsyncClient, count: int = 50000) -> list[dict]:
        """Enumerate the library via the artist index.

        Navidrome 0.64.0: getMusicDirectory is broken (always error 70) and
        getAlbumList2 only implements type=random, so walk
        getIndexes -> getArtist -> getAlbum instead.

        Returns flat song dicts keyed by ``title`` (not ``name``); taste.py
        reads the track title as ``title`` with a ``name`` fallback.
        """
        songs: list[dict] = []
        data = await self._call(client, "getIndexes")
        artist_ids: list[str] = []
        for idx in (data.get("indexes") or {}).get("index") or []:
            for a in idx.get("artist") or []:
                artist_ids.append(a["id"])
        for aid in artist_ids:
            data = await self._call(client, "getArtist", id=aid)
            artist = data.get("artist") or {}
            for album in artist.get("album") or []:
                galm = await self._call(client, "getAlbum", id=album["id"])
                for s in (galm.get("album") or {}).get("song") or []:
                    songs.append({
                        "id": s.get("id"),
                        "artist": s.get("artist"),
                        "title": s.get("title"),
                        "album": s.get("album"),
                        "genre": s.get("genre"),
                        "duration": s.get("duration"),
                    })
        return songs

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
