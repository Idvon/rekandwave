"""Daily mix pipeline.

Candidates (familiar: favorites + forgotten library; new: CF + Labs
similar-recordings + LB top recordings) are filtered, scored against the
taste profile, arranged with a same-artist run limit, and published as the
Navidrome playlist "Rekandwave Daily Mix".

New tracks not yet in the library are returned as `pending` entries — the
Phase 2 acquisition chain consumes them.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field

from .listenbrainz import ListenBrainz
from .navidrome_db import populate_playlist
from .state import State
from .subsonic import Subsonic
from .taste import TasteProfile, build_profile, norm

log = logging.getLogger(__name__)

PLAYLIST_NAME = "Rekandwave Daily Mix"
UNWANTED_VERSION_RE = re.compile(r"\b(live|remix|karaoke|cover|acoustic|demo)\b", re.I)


@dataclass
class Track:
    artist: str
    title: str
    song_id: str | None = None  # Navidrome id; None = not in library yet
    mbid: str | None = None
    genre: str | None = None
    source: str = "library"
    score: float = 0.0
    pending: bool = False


@dataclass
class MixResult:
    user: str
    playlist_id: str | None
    playlist_name: str
    tracks: list[Track] = field(default_factory=list)
    pending: list[Track] = field(default_factory=list)
    profile_refreshed: bool = False
    sources: dict[str, int] = field(default_factory=dict)


def _unwanted(title: str) -> bool:
    return bool(UNWANTED_VERSION_RE.search(title or ""))


def _affinity(track_artist: str, track_genre: str | None, profile: TasteProfile) -> float:
    """0..1 taste fit from artist weight + genre share."""
    a = profile.top_artists.get(norm(track_artist), 0.0)
    g = profile.genres.get(track_genre or "", 0.0)
    return min(1.0, a * 3 + g * 2)  # weights are normalized; scale & clamp


async def _collect_new(
    lb: ListenBrainz, profile: TasteProfile, settings, state: State
) -> tuple[list[Track], dict[str, int]]:
    """New-track candidates from ListenBrainz. Returns (tracks, source_counts)."""
    tracks: list[Track] = []
    counts: dict[str, int] = {}
    have: set[tuple[str, str]] = set()

    def add(artist: str, title: str, mbid: str | None, source: str, weight: float) -> None:
        key = (norm(artist), norm(title))
        if not title or key in have:
            return
        if _unwanted(title):
            return
        have.add(key)
        tracks.append(Track(artist=artist, title=title, mbid=mbid, source=source, score=weight))

    # 1) Collaborative filtering (mbids -> names via metadata, MB fallback).
    cf = await lb.cf_recommendations(count=100)
    if cf:
        mbids = [m["recording_mbid"] for m in cf]
        scores = {m["recording_mbid"]: m.get("score", 0.0) for m in cf}
        max_score = max(scores.values()) or 1.0
        meta = await lb.metadata_by_mbid(mbids)
        for mbid, sc in scores.items():
            entry = meta.get(mbid) or {}
            rec = entry.get("recording") or {}
            art = entry.get("artist") or {}
            title = rec.get("name")
            artist = art.get("name") or (
                (art.get("artists") or [{}])[0].get("name", "")
            )
            if not (title and artist):
                mb = await lb.mb_recording(mbid)  # MusicBrainz fallback
                if not mb:
                    continue
                title, artist = mb["recording_name"], mb["artist_name"]
            add(artist, title, mbid, "cf", (sc or 0.0) / max_score)
        counts["cf"] = sum(1 for t in tracks if t.source == "cf")

    # 2) Labs similar-recordings, seeded from recent/favorite tracks resolved
    #    to MBIDs via the LB lookup (cached in state).
    cache = state.load(("lb_lookup_cache.json"), default={}) or {}
    seeds: list[str] = []
    for item in profile.favorites[:3]:
        k = f"{norm(item['artist'])}|{norm(item.get('title', ''))}"
        mbid = cache.get(k)
        if mbid:
            seeds.append(mbid)
        else:
            res = await lb.lookup(item["artist"], item.get("title", ""))
            mbid = res.get("recording_mbid")
            if mbid:
                cache[k] = mbid
                seeds.append(mbid)
    if seeds:
        state.save(("lb_lookup_cache.json"), dict(list(cache.items())[-500:]))
        sims = await lb.similar_recordings(seeds, count=30)
        max_sc = max((s.get("score", 0) for s in sims), default=0) or 1
        for s in sims:
            add(
                s.get("artist_credit_name", ""),
                s.get("recording_name", ""),
                s.get("recording_mbid"),
                "similar",
                (s.get("score", 0) or 0) / max_sc,
            )
        counts["similar"] = sum(1 for t in tracks if t.source == "similar")

    # 3) Fallback: user's top recordings (names come directly).
    if not cf:
        tops = await lb.top_recordings(count=50)
        if tops:
            max_lc = max((t.get("listen_count", 0) for t in tops), default=0) or 1
            for t in tops:
                add(
                    t.get("artist_name", ""),
                    t.get("track_name", ""),
                    t.get("recording_mbid"),
                    "top",
                    t.get("listen_count", 0) / max_lc,
                )
            counts["top"] = sum(1 for t in tracks if t.source == "top")

    return tracks, counts


async def build_daily_mix(
    user: str,
    settings,
    sub: Subsonic,
    lb: ListenBrainz,
    state: State,
    client,
) -> MixResult:
    # --- taste profile (refresh if stale) ---
    profile = state.load_profile(user)
    refreshed = False
    stale = not profile or time.time() - profile.updated_at > settings.profile_refresh_hours * 3600
    if stale:
        profile = await build_profile(user, sub, lb, client, settings)
        state.save_profile(user, profile.to_dict())
        refreshed = True

    # --- candidates ---
    familiar = [
        Track(artist=f["artist"], title=f["title"], song_id=f["id"], genre=f.get("genre"), source="favorite")
        for f in profile.favorites
    ]
    forgotten = [
        Track(artist=f["artist"], title=f["title"], song_id=f["id"], genre=f.get("genre"), source="forgotten")
        for f in profile.forgotten
    ]
    new_tracks, counts = await _collect_new(lb, profile, settings, state)

    # --- filters ---
    recently_played = set(profile.recent_ids)
    recently_served: set[str] = set()
    for mix in state.load_mix_history()[-10:]:
        recently_served.update(mix.get("song_ids", []))
    disliked = set(profile.dislikes)

    def ok(t: Track) -> bool:
        if t.song_id is not None:
            if t.song_id in recently_played or t.song_id in recently_served or t.song_id in disliked:
                return False
        if _unwanted(t.title):
            return False
        return True

    # --- scoring ---
    for t in familiar + forgotten:
        base = 0.5 if t.source == "favorite" else 0.4
        t.score = base + (1 - base) * _affinity(t.artist, t.genre, profile)
    for t in new_tracks:
        t.score = 0.3 + 0.3 * _affinity(t.artist, "", profile) + 0.4 * t.score

    familiar_pool = [t for t in familiar + forgotten if ok(t)]
    familiar_pool.sort(key=lambda t: -t.score)
    new_pool = [t for t in new_tracks if ok(t)]
    new_pool.sort(key=lambda t: -t.score)

    # --- selection ---
    size = settings.mix_size
    fam_target = round(size * settings.familiar_ratio)
    picked: list[Track] = []
    picked_keys = set()

    def take(pool: list[Track], n: int) -> None:
        for t in pool:
            if n <= 0:
                return
            key = (norm(t.artist), norm(t.title))
            if key in picked_keys:
                continue
            picked_keys.add(key)
            picked.append(t)
            n -= 1

    take(new_pool, size - fam_target)
    take(familiar_pool, fam_target)
    # Top up from the other pool if one ran short.
    if len(picked) < size:
        for pool in (familiar_pool, new_pool):
            if len(picked) >= size:
                break
            take(pool, size - len(picked))

    picked = picked[:size]

    # --- arrange: greedy, genre-continuous, artist-run-limited ---
    # Smooth adjacency: each next pick prefers the same genre as the previous
    # track (then taste score), subject to the consecutive-same-artist limit.
    # (Mood/tempo/energy axes need audio analysis; genre is the available axis.)
    def genre_of(t: Track) -> str:
        return norm(t.genre or "")

    remaining = sorted(picked, key=lambda t: -t.score)
    arranged: list[Track] = []
    if remaining:
        arranged.append(remaining.pop(0))
    current_artist: str | None = norm(arranged[-1].artist) if arranged else None
    current_run = 1 if arranged else 0

    while remaining:
        def run_after(t: Track) -> int:
            return current_run + 1 if norm(t.artist) == current_artist else 1

        eligible = [t for t in remaining if run_after(t) <= settings.max_same_artist_run]
        if not eligible:  # every remaining track is the current artist at limit
            eligible = list(remaining)
        prev_genre = genre_of(arranged[-1])

        def pick_key(t: Track):
            cont = 1.0 if (prev_genre and genre_of(t) == prev_genre) else 0.0
            return (cont, t.score)

        eligible.sort(key=pick_key, reverse=True)
        nxt = eligible[0]
        remaining.remove(nxt)
        arranged.append(nxt)
        if norm(nxt.artist) == current_artist:
            current_run += 1
        else:
            current_artist = norm(nxt.artist)
            current_run = 1

    # --- publish to Navidrome ---
    in_library = [t for t in arranged if t.song_id is not None]
    pending = [t for t in arranged if t.song_id is None]

    playlist = await sub.find_playlist(client, PLAYLIST_NAME)
    playlist_id = None
    if playlist is None:
        playlist_id = await sub.create_playlist(client, PLAYLIST_NAME)
    else:
        playlist_id = playlist["id"]
    if in_library:
        try:
            populate_playlist(playlist_id, [t.song_id for t in in_library], settings.navidrome_db)
        except Exception:
            log.exception(
                "best-effort: failed to populate playlist %s in Navidrome DB",
                playlist_id,
            )

    # --- history ---
    mixes = state.load_mix_history()
    mixes.append(
        {
            "ts": int(time.time()),
            "user": user,
            "playlist_id": playlist_id,
            "song_ids": [t.song_id for t in in_library],
            "pending": [
                {"artist": t.artist, "title": t.title, "mbid": t.mbid, "source": t.source}
                for t in pending
            ],
        }
    )
    state.save_mix_history(mixes)

    return MixResult(
        user=user,
        playlist_id=playlist_id,
        playlist_name=PLAYLIST_NAME,
        tracks=[t for t in arranged if t.song_id is not None],
        pending=pending,
        profile_refreshed=refreshed,
        sources=counts,
    )
