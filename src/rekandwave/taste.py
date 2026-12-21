"""Per-user taste profile.

Data sources (all real, verified endpoints):
  * library + favorites  -> Navidrome Subsonic (getSongs / getStarred),
                            authenticated as the music user.
  * listening history    -> ListenBrainz stats (the same scrobble data
                            Navidrome sends to LB). Navidrome exposes no
                            Subsonic history endpoint, so LB is the source.

The profile is the single input to the daily mix:
  * top_artists  -> artist name -> weight (all-time LB listens + 5x favorites)
  * genres       -> genre -> share over recent listens + favorites
  * favorites    -> hearted tracks (library details)
  * forgotten    -> library tracks not played recently, pre-ranked by fit
  * recent_ids   -> Navidrome ids of tracks listened within the recent window
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

from .listenbrainz import ListenBrainz
from .subsonic import Subsonic


def norm(name: str) -> str:
    return " ".join((name or "").lower().replace("  ", " ").split())


@dataclass
class TasteProfile:
    user: str
    updated_at: float = 0.0
    top_artists: dict[str, float] = field(default_factory=dict)
    genres: dict[str, float] = field(default_factory=dict)
    favorites: list[dict] = field(default_factory=list)
    forgotten: list[dict] = field(default_factory=list)
    recent_ids: list[str] = field(default_factory=list)
    dislikes: list[str] = field(default_factory=list)  # filled by Phase 3

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TasteProfile":
        return cls(**d)


def _genre(item: dict) -> str:
    return (item.get("genre") or "").strip() or "Unknown"


async def build_profile(
    user: str,
    sub: Subsonic,
    lb: ListenBrainz,
    client,
    settings,
    max_forgotten: int = 200,
) -> TasteProfile:
    now = time.time()
    window = settings.recent_window_days * 86400

    songs = await sub.get_songs(client)
    favorites = await sub.get_favorites(client)

    # Join library by normalized (artist, track) so LB listens map to a
    # Navidrome id + genre.
    lib_by_name: dict[tuple[str, str], dict] = {}
    for s in songs:
        lib_by_name.setdefault((norm(s.get("artist", "")), norm(s.get("title") or s.get("name", ""))), s)

    def resolve(artist: str, track: str) -> dict | None:
        return lib_by_name.get((norm(artist), norm(track)))

    # --- listening history from ListenBrainz ---
    recent_lb = await lb.top_recordings(
        from_ts=int(now - window), to_ts=int(now), count=500
    ) or []
    alltime_lb = await lb.top_recordings(range="all_time", count=200) or []

    recent_ids: list[str] = []
    recent_genres: dict[str, int] = {}
    for rec in recent_lb:
        s = resolve(rec.get("artist_name", ""), rec.get("track_name", ""))
        if not s:
            continue
        recent_ids.append(s["id"])
        g = _genre(s)
        recent_genres[g] = recent_genres.get(g, 0) + 1
    recent_set = set(recent_ids)
    fav_ids = {f["id"] for f in favorites}

    # --- artist weights: all-time LB listens (by listen_count) + 5x favorites ---
    weights: dict[str, float] = {}
    for rec in alltime_lb:
        a = norm(rec.get("artist_name", ""))
        if a:
            weights[a] = weights.get(a, 0.0) + float(rec.get("listen_count", 1))
    for f in favorites:
        a = norm(f.get("artist", ""))
        if a:
            weights[a] = weights.get(a, 0.0) + 5.0
    total = sum(weights.values()) or 1.0
    top_artists = {k: v / total for k, v in weights.items()}

    # --- genre share: recent listens + favorites ---
    genre_count: dict[str, int] = dict(recent_genres)
    for f in favorites:
        g = _genre(f)
        genre_count[g] = genre_count.get(g, 0) + 1
    tg = sum(genre_count.values()) or 1
    genres = {k: v / tg for k, v in genre_count.items()}
    top_genres = {g for g, _ in sorted(genres.items(), key=lambda kv: -kv[1])[:10]}

    # --- forgotten: library not recently played and not favorited ---
    forgotten: list[dict] = []
    for s in songs:
        if s["id"] in recent_set or s["id"] in fav_ids:
            continue
        a = norm(s.get("artist", ""))
        g = _genre(s)
        score = top_artists.get(a, 0.0) + (0.5 if g in top_genres else 0.0)
        forgotten.append(
            {"id": s["id"], "artist": s.get("artist", ""), "title": s.get("title") or s.get("name", ""), "genre": g, "score": score}
        )
    forgotten.sort(key=lambda x: -x["score"])
    forgotten = forgotten[:max_forgotten]

    return TasteProfile(
        user=user,
        updated_at=now,
        top_artists=top_artists,
        genres=genres,
        favorites=[
            {"id": f["id"], "artist": f.get("artist", ""), "title": f.get("title") or f.get("name", ""), "genre": _genre(f)}
            for f in favorites
        ],
        forgotten=forgotten,
        recent_ids=recent_ids,
    )
