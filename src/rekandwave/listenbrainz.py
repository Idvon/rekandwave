"""ListenBrainz API client (CF recommendations, Labs similarity, metadata,
top recordings, recommendation feedback).

Verified against the live API (2026-12):
  * CF:        GET  /1/cf/recommendation/user/<user>/recording
               -> 204 when nothing generated yet; 200 with
               {"payload": {"mbids": [{"recording_mbid", "score"}], ...}}
  * metadata:  GET  /1/metadata/recording/?recording_mbids=a,b&inc="artist tag release"
               -> {mbid: {"recording": {name, length}, "artist": {name, artists}, ...}}
  * lookup:    GET  /1/metadata/lookup/?artist_name=&recording_name=   (user token)
               -> {artist_credit_name, artist_mbids, recording_mbid, ...} or {}
  * labs:      POST /similar-artists/json  /similar-recordings/json
               body is a JSON ARRAY of inputs; algorithm names are dynamic —
               discovered from the 400 validation error (see _discover).
  * top:       GET  /1/stats/user/<user>/recordings?range=all_time
  * feedback:  POST /1/recommendation/feedback/submit  (user token)
               body is EXACTLY {"recording_mbid", "rating"} — no extra keys.
"""

from __future__ import annotations

import asyncio
import html
import re
import time

import httpx

API_BASE = "https://api.listenbrainz.org/1"
LABS_BASE = "https://labs.api.listenbrainz.org"
MB_BASE = "https://musicbrainz.org/ws/2"


class _RateLimiter:
    """Simple minimum-interval limiter (LB: 1 r/s unauthenticated)."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delta = now - self._last
            if delta < self.min_interval:
                await asyncio.sleep(self.min_interval - delta)
            self._last = time.monotonic()


class ListenBrainzError(RuntimeError):
    pass


class ListenBrainz:
    def __init__(
        self,
        username: str,
        token: str = "",
        user_agent: str = "rekandwave/0.1",
        client: httpx.AsyncClient | None = None,
        min_interval: float = 0.6,
    ):
        self.username = username
        self.token = token
        self.client = client
        self.headers = {"User-Agent": user_agent}
        if token:
            self.headers["Authorization"] = f"Token {token}"
        self._limiter = _RateLimiter(min_interval)
        self._mb_limiter = _RateLimiter(1.1)  # MusicBrainz: 1 r/s
        self._algos: dict[str, list[str]] = {}

    async def _get(self, url: str, **kw) -> httpx.Response:
        await self._limiter.wait()
        return await self.client.get(url, headers=self.headers, **kw)

    # --- collaborative filtering ---

    async def cf_recommendations(self, count: int = 100) -> list[dict] | None:
        """CF recording recommendations for the LB user.

        Returns [{"recording_mbid", "score"}] or None when recommendations
        have not been generated for the user yet (HTTP 204).
        """
        url = f"{API_BASE}/cf/recommendation/user/{self.username}/recording"
        r = await self._get(url, params={"count": count})
        if r.status_code == 204:
            return None
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return (r.json().get("payload") or {}).get("mbids") or []

    # --- metadata / resolution ---

    async def metadata_by_mbid(self, mbids: list[str]) -> dict[str, dict]:
        """Batch MBID -> metadata. Returns {mbid: {recording/artist/release}}."""
        out: dict[str, dict] = {}
        for i in range(0, len(mbids), 50):
            batch = mbids[i : i + 50]
            r = await self._get(
                f"{API_BASE}/metadata/recording/",
                params={"recording_mbids": ",".join(batch), "inc": "artist tag release"},
            )
            r.raise_for_status()
            out.update(r.json())
        return out

    async def lookup(self, artist_name: str, recording_name: str) -> dict:
        """Name -> MBID mapping (requires the user token). {} when no match."""
        r = await self._get(
            f"{API_BASE}/metadata/lookup/",
            params={"artist_name": artist_name, "recording_name": recording_name},
        )
        if r.status_code in (401, 403):
            return {}
        r.raise_for_status()
        return r.json() or {}

    async def mb_recording(self, mbid: str) -> dict | None:
        """MusicBrainz fallback resolver for MBIDs missing from LB metadata."""
        await self._mb_limiter.wait()
        r = await self.client.get(
            f"{MB_BASE}/recording/{mbid}",
            params={"fmt": "json"},
            headers={"User-Agent": self.headers["User-Agent"]},
        )
        if r.status_code != 200:
            return None
        d = r.json()
        artists = [ac.get("name", "") for ac in d.get("artist-credit", []) if ac.get("name")]
        return {
            "recording_mbid": d.get("id"),
            "recording_name": d.get("title"),
            "artist_name": " & ".join(artists),
            "length_ms": d.get("length"),
        }

    # --- Labs similarity ---

    async def _discover(self, kind: str) -> str | None:
        """Discover a valid Labs algorithm name for 'artists'/'recordings'.

        Algorithm names are data-dependent (regenerated on a schedule) and
        there is no listing endpoint; a request with a bogus algorithm yields
        a 400 whose body enumerates the permitted values.
        """
        if kind in self._algos:
            algos = self._algos[kind]
            return algos[0] if algos else None

        slug = "similar-artists" if kind == "artists" else "similar-recordings"
        field = "artist_mbids" if kind == "artists" else "recording_mbids"
        probe = [{field: ["00000000-0000-0000-0000-000000000000"], "algorithm": "rekandwave-probe"}]
        await self._limiter.wait()
        r = await self.client.post(
            f"{LABS_BASE}/{slug}/json", json=probe, headers=self.headers
        )
        algos: list[str] = []
        if r.status_code == 400:
            text = html.unescape(r.text)
            m = re.search(r"permitted:\s*((?:'[^']+\'\s*,?\s*)+)", text)
            if m:
                algos = re.findall(r"'([^']+)'", m.group(1))
        # Prefer the long-history (days_1800) model when present.
        preferred = next((a for a in algos if "days_1800" in a), None)
        self._algos[kind] = algos
        return preferred or (algos[0] if algos else None)

    async def similar_artists(self, artist_mbids: list[str], count: int = 20) -> list[dict]:
        algo = await self._discover("artists")
        if not algo or not artist_mbids:
            return []
        await self._limiter.wait()
        r = await self.client.post(
            f"{LABS_BASE}/similar-artists/json",
            params={"count": count},
            json=[{"artist_mbids": artist_mbids, "algorithm": algo}],
            headers=self.headers,
        )
        r.raise_for_status()
        return r.json() or []

    async def similar_recordings(self, recording_mbids: list[str], count: int = 30) -> list[dict]:
        algo = await self._discover("recordings")
        if not algo or not recording_mbids:
            return []
        await self._limiter.wait()
        r = await self.client.post(
            f"{LABS_BASE}/similar-recordings/json",
            params={"count": count},
            json=[{"recording_mbids": recording_mbids, "algorithm": algo}],
            headers=self.headers,
        )
        r.raise_for_status()
        return r.json() or []

    # --- user stats (history + fallback source) ---

    async def top_recordings(
        self,
        count: int = 50,
        range: str | None = None,
        from_ts: int | None = None,
        to_ts: int | None = None,
    ) -> list[dict] | None:
        """User's top recordings from LB stats. None when not yet computed (204).

        Pass from_ts/to_ts for an explicit window (recent listens) or `range`
        for a preset (all_time, monthly, ...). Each item has artist_name,
        track_name, listen_count, recording_mbid, release_name, artist_mbids.
        """
        params: dict = {"count": count}
        if from_ts is not None and to_ts is not None:
            params["from_ts"] = from_ts
            params["to_ts"] = to_ts
        else:
            params["range"] = range or "all_time"
        r = await self._get(f"{API_BASE}/stats/user/{self.username}/recordings", params=params)
        if r.status_code == 204:
            return None
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return (r.json().get("payload") or {}).get("recordings") or []

    # --- recommendation feedback (Phase 3) ---

    async def submit_feedback(self, recording_mbid: str, rating: str) -> None:
        """rating: 'love' | 'hate' | 'bad_recommendation'. Body must contain
        exactly these two keys."""
        if not self.token:
            raise ListenBrainzError("listenbrainz_token is not configured")
        await self._limiter.wait()
        r = await self.client.post(
            f"{API_BASE}/recommendation/feedback/submit",
            json={"recording_mbid": recording_mbid, "rating": rating},
            headers=self.headers,
        )
        r.raise_for_status()
