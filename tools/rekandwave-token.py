#!/usr/bin/env python3
"""Generate a rekandwave API JWT (HS256) from the Clan jwt-secret.

Usage:
    python3 tools/rekandwave-token.py --value 'the-secret'
    python3 tools/rekandwave-token.py /path/to/secret-file

The secret is the Clan var rekandwave.jwt-secret
(`clan vars get rekandwave.jwt-secret`). The printed token works against
every /api/v1 route of the service.
"""

import base64
import hashlib
import hmac
import json
import sys
import time


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(secret: bytes) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"iss": "rekandwave-tools", "exp": int(time.time()) + 10 * 365 * 86400}
    signing_input = (
        b64url(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + b64url(json.dumps(payload, separators=(",", ":")).encode())
    )
    sig = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    return signing_input + "." + b64url(sig)


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    if len(sys.argv) == 3 and sys.argv[1] == "--value":
        secret = sys.argv[2].encode()
    elif len(sys.argv) == 2:
        with open(sys.argv[1], "rb") as f:
            secret = f.read().strip()
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    print(make_token(secret))


if __name__ == "__main__":
    main()
