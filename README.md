# rekandwave

Taste-aware music discovery, daily mix and (Phase 2) acquisition for the igor
Navidrome library. Runs as a loopback-only Podman container on igor, fronted
by nginx at `10.0.13.4:4041`.

## Layout

```
src/rekandwave/
  config.py        environment-driven settings (secrets via /run/rekandwave/env)
  state.py         JSON state under the mounted state dir (/data)
  subsonic.py      minimal async Subsonic (Navidrome) client
  listenbrainz.py  ListenBrainz client (CF, Labs similarity, metadata, feedback)
  taste.py         per-user taste profile from Navidrome history
  mix.py           daily mix pipeline (candidates -> score -> arrange -> publish)
  wave.py          Phase 3 stub (interactive listening session)
  acquire/         Phase 2 stub (multi-source download chain)
  scheduler.py     daily mix at the configured local time
  main.py          FastAPI app (JWT-authenticated /api/v1)
```

## Building the image

```bash
docker build -t rekandwave:0.1 .
```

The Dockerfile pins the base image by digest; bump it deliberately (see the
comment at the top of the Dockerfile).

## API

All `/api/v1` routes require `Authorization: Bearer <jwt>` (HS256, secret =
Clan var `rekandwave.jwt-secret`). Generate a token:

```bash
python3 tools/rekandwave-token.py   # reads the secret file, prints a JWT
```

| Route | Method | Purpose |
|---|---|---|
| `/healthz` | GET | liveness (public) |
| `/api/v1/status` | GET | profiles, last mix |
| `/api/v1/mix` | POST | build the daily mix now (`{"user": "i.navidrome"}`) |
| `/api/v1/mix/history` | GET | recent mixes |
| `/api/v1/scan` | POST | trigger a Navidrome library scan |
| `/api/v1/acquire` | POST | Phase 2 (501 until implemented) |
| `/api/v1/wave` | POST | Phase 3 (501 until implemented) |
| `/api/v1/feedback` | POST | Phase 3 (501 until implemented) |

## Secrets (Clan vars, consumed at runtime)

| Var | Purpose |
|---|---|
| `rekandwave.navidrome-password` | Subsonic API password of the `rekandwave` Navidrome user |
| `rekandwave.lb-token` | ListenBrainz user token (feedback API, name→MBID lookup) |
| `rekandwave.jwt-secret` | HS256 key for API JWTs |

Optional (Phase 2): `rekandwave.ym-access-token`, `rekandwave.ym-refresh-token`,
`rekandwave.sc-client-id`, `rekandwave.sc-client-secret`.
