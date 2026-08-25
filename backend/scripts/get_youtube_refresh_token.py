#!/usr/bin/env python3
"""One-time helper: obtain a YouTube (Data API v3) OAuth2 **refresh token**.

Run this once on your own machine. It performs the OAuth2 *installed-app*
(loopback) flow: opens Google's consent screen, captures the authorization
code on a local port, and exchanges it for a long-lived refresh token. Paste
the printed values into your ``.env``:

    YOUTUBE_CLIENT_ID=...
    YOUTUBE_CLIENT_SECRET=...
    YOUTUBE_REFRESH_TOKEN=...
    YOUTUBE_UPLOAD_ENABLED=true

Prerequisites (Google Cloud Console):
  1. Create/enable the "YouTube Data API v3" for your project.
  2. Configure the OAuth consent screen (External is fine; add yourself as a
     Test user while it's unverified).
  3. Create an OAuth client ID of type **Desktop app** — its client id/secret
     are what you pass here. Desktop clients allow loopback redirects
     (http://127.0.0.1:PORT) without pre-registering the URI.

Pure standard library: no third-party packages required.

Usage:
    python scripts/get_youtube_refresh_token.py \
        --client-id XXXX.apps.googleusercontent.com --client-secret YYYY
    # or set YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET in the environment
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"


class _CodeHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server API
        query = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(query)
        self.server.auth_code = (params.get("code") or [None])[0]  # type: ignore[attr-defined]
        self.server.auth_error = (params.get("error") or [None])[0]  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        msg = (
            "Authorization received. You can close this tab and return to the terminal."
            if self.server.auth_code  # type: ignore[attr-defined]
            else "Authorization failed. Check the terminal."
        )
        self.wfile.write(f"<html><body><h3>{msg}</h3></body></html>".encode())

    def log_message(self, *_args) -> None:  # silence the default request logging
        return


def _exchange_code(code: str, client_id: str, client_secret: str, redirect_uri: str) -> dict:
    data = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode()
    req = urllib.request.Request(TOKEN_ENDPOINT, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed Google endpoint
        return json.loads(resp.read().decode())


def main() -> int:
    parser = argparse.ArgumentParser(description="Obtain a YouTube OAuth2 refresh token.")
    parser.add_argument("--client-id", default=os.environ.get("YOUTUBE_CLIENT_ID", ""))
    parser.add_argument("--client-secret", default=os.environ.get("YOUTUBE_CLIENT_SECRET", ""))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if not args.client_id or not args.client_secret:
        print(
            "ERROR: provide --client-id/--client-secret (or set "
            "YOUTUBE_CLIENT_ID / YOUTUBE_CLIENT_SECRET).",
            file=sys.stderr,
        )
        return 2

    redirect_uri = f"http://127.0.0.1:{args.port}"
    auth_url = f"{AUTH_ENDPOINT}?" + urllib.parse.urlencode(
        {
            "client_id": args.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
        }
    )

    server = HTTPServer(("127.0.0.1", args.port), _CodeHandler)
    server.auth_code = None  # type: ignore[attr-defined]
    server.auth_error = None  # type: ignore[attr-defined]

    print("\nOpening your browser to authorize YouTube upload access...")
    print(f"If it doesn't open, visit this URL manually:\n{auth_url}\n")
    webbrowser.open(auth_url)

    server.handle_request()  # blocks until the redirect hits the loopback port

    if server.auth_error:  # type: ignore[attr-defined]
        err = server.auth_error  # type: ignore[attr-defined]
        print(f"ERROR: authorization failed: {err}", file=sys.stderr)
        return 1
    code = server.auth_code  # type: ignore[attr-defined]
    if not code:
        print("ERROR: no authorization code received.", file=sys.stderr)
        return 1

    try:
        tokens = _exchange_code(code, args.client_id, args.client_secret, redirect_uri)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: token exchange failed: {exc}", file=sys.stderr)
        return 1

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        print(
            "ERROR: no refresh_token in the response. Revoke prior access at "
            "https://myaccount.google.com/permissions and re-run (the flow "
            "forces prompt=consent to return one).",
            file=sys.stderr,
        )
        print(json.dumps(tokens, indent=2), file=sys.stderr)
        return 1

    print("\nSUCCESS. Add these to your .env:\n")
    print(f"YOUTUBE_CLIENT_ID={args.client_id}")
    print(f"YOUTUBE_CLIENT_SECRET={args.client_secret}")
    print(f"YOUTUBE_REFRESH_TOKEN={refresh_token}")
    print("YOUTUBE_UPLOAD_ENABLED=true\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
