#!/usr/bin/env python3
"""One-shot: get a VK Music API token from login/password.

Usage (WSL):
    pip install vkpymusic
    python tools/vk-token.py

Handles captcha / 2FA interactively in the terminal. The token is
printed at the end — store it as the `rekandwave.vk_token` Clan var.
The user-agent is the fixed VkMobileClient string, already known to the
service (no need to store it separately).

No paid subscription needed: a free account gives 64 kbps downloads.
"""

from getpass import getpass

from vkpymusic import TokenReceiver


def main() -> None:
    login = input("VK login (phone or email): ").strip()
    password = getpass("VK password: ")

    receiver = TokenReceiver(login=login, password=password)

    def on_captcha(url: str) -> str:
        print(f"\nSolve the captcha (open the image URL):\n   {url}")
        return input("Captcha answer: ").strip()

    def on_2fa() -> str:
        return input("2FA code (SMS): ").strip()

    ok = receiver.auth(on_captcha=on_captcha, on_2fa=on_2fa)
    if not ok:
        raise SystemExit("Authentication failed")

    print()
    print("SUCCESS")
    print(f"token: {receiver.get_token()}")


if __name__ == "__main__":
    main()
