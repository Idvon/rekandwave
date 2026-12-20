"""rekandwave FastAPI application.

Auth: every /api/v1 route requires `Authorization: Bearer <jwt>` (HS256,
secret = Clan var rekandwave.jwt-secret). Generate a token with
tools/rekandwave-token.py.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
import jwt
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from . import __version__
from .acquire import acquire_pending
from .config import Settings
from .listenbrainz import ListenBrainz, ListenBrainzError
from .mix import PLAYLIST_NAME, build_daily_mix
from .scheduler import run_daily_mix_loop
from .state import State
from .subsonic import Subsonic, SubsonicError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("rekandwave")

settings = Settings()
security = HTTPBearer(auto_error=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = settings
    app.state.http = httpx.AsyncClient(timeout=30, follow_redirects=True)
    app.state.state = State(settings.state_dir)
    app.state.sub = Subsonic(
        settings.navidrome_url, settings.navidrome_username, settings.navidrome_password
    )
    app.state.lb = ListenBrainz(
        settings.listenbrainz_username,
        settings.listenbrainz_token,
        user_agent=settings.user_agent,
        client=app.state.http,
    )
    task = None
    if settings.navidrome_password and settings.listenbrainz_username:
        import asyncio

        task = asyncio.create_task(run_daily_mix_loop(app))
        log.info("scheduler started (daily mix at %s)", settings.daily_mix_time)
    try:
        yield
    finally:
        if task:
            task.cancel()
        await app.state.http.aclose()


app = FastAPI(title="rekandwave", version=__version__, lifespan=lifespan)


# --- auth ---

def require_auth(creds: HTTPAuthorizationCredentials | None = Depends(security)):
    if creds is None or not settings.jwt_secret:
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        jwt.decode(creds.credentials, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise HTTPException(status_code=401, detail=f"invalid token: {e}")


# --- schemas ---

class MixRequest(BaseModel):
    user: str | None = None


class AcquireRequest(BaseModel):
    user: str | None = None
    limit: int = 10


class WaveRequest(BaseModel):
    user: str | None = None


def _profile_user(body_user: str | None) -> str:
    user = body_user or (settings.profile_users[0] if settings.profile_users else None)
    if user not in settings.profile_users:
        raise HTTPException(status_code=400, detail=f"unknown profile user: {user}")
    return user


# --- routes ---

@app.get("/healthz")
async def healthz():
    return {"status": "ok", "version": __version__}


@app.get("/api/v1/status", dependencies=[Depends(require_auth)])
async def status(request: Request):
    state: State = request.app.state.state
    out = {
        "version": __version__,
        "playlist": PLAYLIST_NAME,
        "users": {},
        "last_mix": None,
    }
    mixes = state.load_mix_history()
    if mixes:
        out["last_mix"] = mixes[-1]
    for user in settings.profile_users:
        p = state.load_profile(user)
        out["users"][user] = {
            "profile": None if p is None else {"updated_at": p.updated_at},
        }
    return out


@app.post("/api/v1/mix", dependencies=[Depends(require_auth)])
async def mix(request: Request, body: MixRequest):
    user = _profile_user(body.user)
    try:
        result = await build_daily_mix(
            user,
            request.app.state.settings,
            request.app.state.sub,
            request.app.state.lb,
            request.app.state.state,
            request.app.state.http,
        )
    except (SubsonicError, ListenBrainzError) as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {
        "user": result.user,
        "playlist_id": result.playlist_id,
        "playlist_name": result.playlist_name,
        "profile_refreshed": result.profile_refreshed,
        "sources": result.sources,
        "tracks": [
            {"artist": t.artist, "title": t.title, "song_id": t.song_id, "source": t.source, "score": round(t.score, 3)}
            for t in result.tracks
        ],
        "pending": [
            {"artist": t.artist, "title": t.title, "mbid": t.mbid, "source": t.source}
            for t in result.pending
        ],
    }


@app.get("/api/v1/mix/history", dependencies=[Depends(require_auth)])
async def mix_history(request: Request, limit: int = 10):
    mixes = request.app.state.state.load_mix_history()
    return {"mixes": mixes[-limit:][::-1]}


@app.post("/api/v1/scan", dependencies=[Depends(require_auth)])
async def scan(request: Request):
    """Trigger a Navidrome library scan (after Phase 2 lands new files)."""
    try:
        await request.app.state.sub.start_scan(request.app.state.http)
    except SubsonicError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"status": "scan started"}


@app.post("/api/v1/acquire", status_code=202, dependencies=[Depends(require_auth)])
async def acquire(request: Request, body: AcquireRequest):
    """Acquire the pending (not-in-library) tracks of the user's last mix.

    Runs in the background; results land in state under acquire/results.json
    and the files in the landing folder (Navidrome scan is triggered).
    """
    state: State = request.app.state.state
    user = _profile_user(body.user)
    mixes = [m for m in state.load_mix_history() if m.get("user") == user]
    if not mixes:
        raise HTTPException(status_code=404, detail="no mix found; run /api/v1/mix first")
    pending = (mixes[-1].get("pending") or [])[: body.limit]
    if not pending:
        raise HTTPException(status_code=409, detail="no pending tracks to acquire")
    task = asyncio.create_task(
        acquire_pending(
            user, pending, request.app.state.settings, state,
            sub=request.app.state.sub, http=request.app.state.http,
        )
    )
    request.app.state.acquire_task = task  # keep a reference until done
    return {"status": "accepted", "user": user, "pending": len(pending)}


@app.post("/api/v1/wave", dependencies=[Depends(require_auth)])
async def wave(request: Request, body: WaveRequest):
    raise HTTPException(status_code=501, detail="wave is not implemented yet (Phase 3)")


class FeedbackRequest(BaseModel):
    recording_mbid: str
    rating: str  # love | hate | bad_recommendation


@app.post("/api/v1/feedback", dependencies=[Depends(require_auth)])
async def feedback(request: Request, body: FeedbackRequest):
    raise HTTPException(status_code=501, detail="feedback is not implemented yet (Phase 3)")
