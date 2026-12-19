"""Upload a Track 02 release and (re)load its dedicated PythonAnywhere ASGI site."""

import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import re
from secrets import token_hex
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


HOSTS = {"us": "www.pythonanywhere.com", "eu": "eu.pythonanywhere.com"}


def call(base, token, endpoint, method="GET", payload=None, content_type="application/json"):
    url = base + endpoint
    request = Request(url, data=payload, method=method, headers={
        "Authorization": f"Token {token}",
        "Content-Type": content_type,
        "Accept": "application/json",
    })
    with urlopen(request, timeout=45) as response:
        return response.read()


def put_file(base, token, path, payload):
    boundary = token_hex(16)
    part = f'--{boundary}\r\nContent-Disposition: form-data; name="content"; filename="upload"\r\n'
    part += "Content-Type: application/octet-stream\r\n\r\n"
    multipart = part.encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    call(base, token, "files/path" + quote(path), "POST", multipart,
         f"multipart/form-data; boundary={boundary}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("bundle", type=Path, nargs="?")
    parser.add_argument("--reload-only", action="store_true", help="Reload an existing Track 02 site in place")
    parser.add_argument("--region", choices=HOSTS, default="us")
    parser.add_argument("--token-file", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", args.username):
        parser.error("Invalid PythonAnywhere username.")
    if not args.reload_only and not args.bundle:
        parser.error("Pass the Track 02 release bundle or use --reload-only.")
    token = (args.token_file.read_text(encoding="utf-8-sig").strip() if args.token_file else
             os.environ.get("PYTHONANYWHERE_API_TOKEN") or getpass("PythonAnywhere API token: "))
    settings = {key: os.environ.get(key) for key in (
        "PAYMENT_WEBHOOK_SECRET", "AUTHORIZE_SANDBOX_LOGIN_ID", "AUTHORIZE_SANDBOX_TRANSACTION_KEY",
        "AUTHORIZE_SANDBOX_TRANSACTION_ID",
    )}
    missing = [key for key, value in settings.items() if not value]
    if not token:
        parser.error("A PythonAnywhere API token is required.")
    if not args.reload_only and missing:
        parser.error("Missing runtime settings: " + ", ".join(missing))
    host = HOSTS[args.region]
    suffix = host.removeprefix("www.")
    domain = f"{args.username.lower()}.{suffix}"
    base = f"https://{host}/api"
    v0 = f"{base}/v0/user/{args.username}/"
    v1 = f"{base}/v1/user/{args.username}/"
    remote = f"/home/{args.username}/pilgrim-track02"
    command = f'python3.12 {remote}/app.pyz --uds "${{DOMAIN_SOCKET}}" --no-access-log'
    try:
        try:
            existing = json.loads(call(v1, token, f"websites/{domain}/"))
        except HTTPError as error:
            if error.code != 404:
                raise
            existing = None
        if existing and existing.get("webapp", {}).get("command") != command:
            parser.exit(1, "This domain already serves another app. Existing deployment was left alone.\n")
        if args.reload_only:
            if not existing:
                parser.exit(1, "The Track 02 site does not exist on this account yet.\n")
            call(v1, token, f"websites/{domain}/reload", "POST", b"")
            print(f"Reload requested for https://{domain}/")
            return

        put_file(v0, token, f"{remote}/settings.json", json.dumps(settings).encode())
        put_file(v0, token, f"{remote}/app.pyz", args.bundle.read_bytes())
        if existing:
            call(v1, token, f"websites/{domain}/reload", "POST", b"")
        else:
            call(v1, token, "websites/", "POST", json.dumps({
                "domain_name": domain, "enabled": True, "webapp": {"command": command},
            }).encode())
    except HTTPError as error:
        parser.exit(1, f"PythonAnywhere returned HTTP {error.code} on {error.url}.\n")
    print(f"Deployment requested for https://{domain}/")


if __name__ == "__main__":
    main()
