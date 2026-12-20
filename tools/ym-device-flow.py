#!/usr/bin/env python3
"""One-shot: get a Yandex Music OAuth token via the Device Flow.

Usage (WSL):
    pip install yandex-music
    python tools/ym-device-flow.py

The script prints a URL and a code. Open the URL, log in with your
Yandex account, enter the code. The access token is printed at the end —
store it as the `rekandwave.ym_access_token` Clan var.

No paid subscription needed: a free account gives 128 kbps downloads.
"""

import time

from yandex_music import YandexMusic


def main() -> None:
    ym = YandexMusic()
    code = ym.request_device_code()

    print()
    print("1. Open this URL:")
    print(f"   {code.verification_url}")
    print("2. Enter this code:")
    print(f"   {code.user_code}")
    print("3. Log in with your Yandex account and confirm the device.")
    print()
    print("Waiting for confirmation...")

    while True:
        tok = ym.poll_device_token(code.device_code)
        if tok is not None:
            print()
            print("SUCCESS")
            print(f"access_token: {tok.access_token}")
            if tok.refresh_token:
                print(f"refresh_token: {tok.refresh_token}")
            return
        time.sleep(code.interval)


if __name__ == "__main__":
    main()
