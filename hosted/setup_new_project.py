#!/usr/bin/env python3
"""Create the aipprentice Supabase project and apply the schema, from one token.

Needs SUPABASE_ACCESS_TOKEN (a Personal Access Token from
https://supabase.com/dashboard/account/tokens). Nothing else.

    python3 hosted/setup_new_project.py --dry-run          # show orgs + plan, change nothing
    python3 hosted/setup_new_project.py                    # create, write env, apply schema
    python3 hosted/setup_new_project.py --existing <ref>   # skip creation, just wire + migrate

Writes a marked block into ~/.hermes/.env so credentials never live in the repo.
Idempotent: if a project with the target name already exists in the org, it reuses it.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import string
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.supabase.com/v1"
ENV_FILE = Path.home() / ".hermes" / ".env"
MARK_BEGIN = "# >>> aipprentice supabase >>>"
MARK_END = "# <<< aipprentice supabase <<<"
REGION = "ap-southeast-1"  # Singapore, same as the treasury project


def token() -> str:
    value = os.environ.get("SUPABASE_ACCESS_TOKEN")
    if value:
        return value.strip()
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("SUPABASE_ACCESS_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit(
        "No SUPABASE_ACCESS_TOKEN. Create one at https://supabase.com/dashboard/account/tokens\n"
        "Then add it to ~/.hermes/.env as SUPABASE_ACCESS_TOKEN=*** and rerun."
    )


def call(method: str, path: str, payload: dict | None = None) -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        f"{API}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {token()}",
            "Content-Type": "application/json",
            "User-Agent": "aipprentice-bootstrap/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:400]
        sys.exit(f"{method} {path} failed: {exc.code} {detail}")


def pick_org(wanted: str) -> dict:
    orgs = call("GET", "/organizations")
    if isinstance(orgs, dict):
        orgs = orgs.get("organizations", [])
    match = [o for o in orgs if wanted.lower() in json.dumps(o).lower()]
    if not match:
        avail = ", ".join(f"{o.get('name')} ({o.get('id')})" for o in orgs)
        sys.exit(f"No organization matching '{wanted}'. Available: {avail}")
    return match[0]


def gen_password(length: int = 28) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def write_env(values: dict[str, str]) -> None:
    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.exists() else ""
    block = [MARK_BEGIN] + [f"{k}={v}" for k, v in values.items()] + [MARK_END]
    if MARK_BEGIN in text and MARK_END in text:
        head = text.split(MARK_BEGIN)[0]
        tail = text.split(MARK_END)[1]
        text = head + "\n".join(block) + tail
    else:
        text = text.rstrip() + "\n\n" + "\n".join(block) + "\n"
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text(text, encoding="utf-8")
    ENV_FILE.chmod(0o600)


def keys_for(ref: str) -> dict[str, str]:
    data = call("GET", f"/projects/{ref}/api-keys")
    entries = data if isinstance(data, list) else data.get("api_keys", [])
    out: dict[str, str] = {}
    for item in entries:
        name = (item.get("name") or item.get("type") or "").lower()
        key = item.get("api_key") or item.get("key") or ""
        if name in {"anon", "service_role"} and key:
            out[name] = key
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", default="smooth", help="organization name or slug to search for")
    ap.add_argument("--name", default="aipprentice")
    ap.add_argument("--region", default=REGION)
    ap.add_argument("--existing", help="project ref to reuse instead of creating one")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    org = pick_org(args.org)
    print(f"organization: {org.get('name')} ({org.get('id')})")

    existing = call("GET", "/projects")
    if isinstance(existing, dict):
        existing = existing.get("projects", [])
    ours = [p for p in existing if p.get("name") == args.name]
    for p in existing:
        print(f"  existing project: {p.get('name'):20} {p.get('id')}  {p.get('region')}  {p.get('status')}")

    if args.existing:
        ref, password = args.existing, None
        print(f"\nreusing project ref {ref}")
    elif ours:
        ref = ours[0]["id"]
        print(f"\nproject '{args.name}' already exists ({ref}), reusing it. "
              f"Pass a new --name to create a separate one.")
        password = None
    else:
        password = gen_password()
        print(f"\nwould create '{args.name}' in {args.region} (free tier default)")
        if args.dry_run:
            print("dry run: no project created, no env written")
            return 0
        created = call(
            "POST",
            "/projects",
            {
                "organization_id": org["id"],
                "name": args.name,
                "region": args.region,
                "db_pass": password,
                "plan": "free",
            },
        )
        ref = created.get("id") or created.get("ref")
        print(f"created project {ref}, waiting for it to become healthy")
        for _ in range(60):
            status = call("GET", f"/projects/{ref}").get("status")
            print(f"  status: {status}")
            if status in {"ACTIVE_HEALTHY", "ACTIVE"}:
                break
            time.sleep(10)
        else:
            sys.exit("project did not become healthy in 10 minutes; check the dashboard")

        # The database password is only returned at creation time. Persist it now.
        Path(ENV_FILE.parent / "aipprentice-db-pass.txt").write_text(password, encoding="utf-8")
        os.chmod(ENV_FILE.parent / "aipprentice-db-pass.txt", 0o600)

    if password is None:
        pass_file = ENV_FILE.parent / "aipprentice-db-pass.txt"
        if not pass_file.exists():
            sys.exit(
                "No database password on disk for this project. Reset it in the dashboard "
                "(Settings > Database > Reset password), put it in ~/.hermes/aipprentice-db-pass.txt, "
                "then rerun with --existing <ref>."
            )
        password = pass_file.read_text(encoding="utf-8").strip()

    dsn = f"postgresql://postgres:{password}@db.{ref}.supabase.co:5432/postgres"
    k = keys_for(ref)
    values = {
        "DATABASE_URL": dsn,
        "SUPABASE_URL": f"https://{ref}.supabase.co",
        "SUPABASE_PROJECT_REF": ref,
    }
    if "anon" in k:
        values["SUPABASE_ANON_KEY"] = k["anon"]
    if "service_role" in k:
        values["SUPABASE_SERVICE_ROLE_KEY"] = k["service_role"]

    write_env(values)
    print(f"wrote {len(values)} variables to {ENV_FILE} between markers")

    os.environ["DATABASE_URL"] = dsn
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import apply_schema

    return apply_schema.main()


if __name__ == "__main__":
    raise SystemExit(main())
