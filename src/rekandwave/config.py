"""Environment-driven configuration.

Every secret arrives at runtime via the root-only env file written by the
rekandwave-env oneshot (see machines/igor/rekandwave.nix); nothing secret is
ever baked into the image or the Nix store.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # --- Navidrome (Subsonic API, via the LAN front door) ---
    # The service authenticates AS the music user, so favorites are that
    # user's and the mix playlist is created under their account.
    navidrome_url: str = "http://10.0.13.4:4040"
    navidrome_username: str = "i.navidrome"
    navidrome_password: str = ""

    # Users to build taste profiles for. Must match the Subsonic identity for
    # v1 (single music user); per-user credentials would extend this later.
    profile_users: list[str] = ["i.navidrome"]

    # --- ListenBrainz ---
    listenbrainz_username: str = ""
    # User token (https://listenbrainz.org/settings/): needed for the
    # recommendation feedback API and /metadata/lookup (name -> MBID).
    listenbrainz_token: str = ""

    # --- Service auth ---
    # HS256 key for the API JWT (Clan var rekandwave.jwt-secret).
    jwt_secret: str = ""

    # --- State (mounted /var/lib/rekandwave) ---
    state_dir: str = "/data"

    # --- Daily mix parameters ---
    mix_size: int = 50
    familiar_ratio: float = 0.4
    # "Recently played/served" exclusion window and "forgotten" threshold.
    recent_window_days: int = 14
    forgotten_after_days: int = 60
    # Arrangement: max consecutive tracks by the same artist.
    max_same_artist_run: int = 1
    # Local time (HH:MM) at which the daily mix runs.
    daily_mix_time: str = "06:00"
    # Rebuild taste profiles at most this often (hours).
    profile_refresh_hours: int = 24

    # --- Outbound API etiquette ---
    user_agent: str = "rekandwave/0.1 (self-hosted; +https://listenbrainz.org)"
