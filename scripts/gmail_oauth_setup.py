"""Generate a Gmail API refresh token for TradingBox.

Run:
    python scripts/gmail_oauth_setup.py --update-env

The script opens a browser for Google consent and writes only GMAIL_REFRESH_TOKEN
back to .env when --update-env is passed.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = PROJECT_ROOT / ".env"
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


def configured(value: str | None) -> bool:
    cleaned = (value or "").strip()
    return bool(cleaned and not cleaned.lower().startswith("your_"))


def build_client_config() -> dict[str, dict[str, object]]:
    client_id = os.getenv("GMAIL_CLIENT_ID", "").strip()
    client_secret = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    token_uri = os.getenv("GMAIL_TOKEN_URI", "https://oauth2.googleapis.com/token").strip()

    missing = [
        name
        for name, value in (
            ("GMAIL_CLIENT_ID", client_id),
            ("GMAIL_CLIENT_SECRET", client_secret),
        )
        if not configured(value)
    ]
    if missing:
        raise SystemExit("Missing required env values: " + ", ".join(missing))

    return {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": token_uri or "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }


def update_env_value(path: Path, key: str, value: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    updated = False
    next_lines: list[str] = []

    for line in lines:
        if line.strip().startswith(f"{key}="):
            next_lines.append(f"{key}={value}")
            updated = True
        else:
            next_lines.append(line)

    if not updated:
        next_lines.append(f"{key}={value}")

    path.write_text("\n".join(next_lines).rstrip() + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Gmail refresh token for TradingBox.")
    parser.add_argument(
        "--update-env",
        action="store_true",
        help="Write the generated refresh token to .env as GMAIL_REFRESH_TOKEN.",
    )
    parser.add_argument(
        "--client-secrets",
        type=Path,
        help="Optional Google OAuth client JSON file. Use this if your env client is not a Desktop app.",
    )
    args = parser.parse_args()

    load_dotenv(ENV_PATH)

    if args.client_secrets:
        flow = InstalledAppFlow.from_client_secrets_file(str(args.client_secrets), SCOPES)
    else:
        flow = InstalledAppFlow.from_client_config(build_client_config(), SCOPES)

    credentials = flow.run_local_server(
        host="127.0.0.1",
        port=0,
        prompt="consent",
        authorization_prompt_message="Open this URL and approve Gmail send access:\n{url}\n",
    )

    if not credentials.refresh_token:
        raise SystemExit(
            "Google did not return a refresh token. Re-run with prompt=consent or revoke old consent and try again."
        )

    print("Gmail refresh token generated successfully.")
    print("GMAIL_REFRESH_TOKEN=" + credentials.refresh_token)

    if args.update_env:
        update_env_value(ENV_PATH, "GMAIL_REFRESH_TOKEN", credentials.refresh_token)
        update_env_value(ENV_PATH, "GMAIL_API_SCOPES", SCOPES[0])
        print(f"Updated {ENV_PATH}")


if __name__ == "__main__":
    main()