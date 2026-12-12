#!/usr/bin/env python3
"""Set up and run this checkout's Docker Compose services."""

import argparse
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def compose(*arguments: str) -> subprocess.CompletedProcess[bytes]:
    """Run Compose for this checkout and propagate command failures."""
    return subprocess.run(
        ["docker", "compose", "--project-directory", str(ROOT), *arguments],
        cwd=ROOT,
        check=True,
    )


def create_environment() -> None:
    """Create private configuration and fill missing secrets without replacing existing values."""
    path = ROOT / ".env"
    if not path.exists():
        contents = (
            (ROOT / ".env.example")
            .read_text()
            .replace("replace-with-local-password", secrets.token_urlsafe(32))
        )
        with open(path, "x", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
            stream.write(contents)
        print("Created .env with a random local database password.", flush=True)
    contents = path.read_text()
    values = {
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
        "LOCAL_UID": str(os.getuid()),
        "LOCAL_GID": str(os.getgid()),
    }
    for name, value in values.items():
        pattern = rf"(?m)^{name}=([^\n]*)$"
        existing = re.search(pattern, contents)
        if existing and existing[1].strip().strip("\"'"):
            continue
        line = f"{name}={value}"
        contents = (
            re.sub(pattern, lambda _, line=line: line, contents)
            if existing
            else contents + f"\n{line}\n"
        )
    path.write_text(contents)
    (ROOT / "data/uploads").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/browser").mkdir(parents=True, exist_ok=True)


def main() -> None:
    """Execute the supported setup or startup flow using the existing Compose services."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "start"])
    arguments = parser.parse_args()
    if arguments.command == "setup":
        create_environment()
        compose("build", "--pull", "web", "browser")
        compose("pull", "postgres", "redis", "redis-stream")
        compose("up", "-d", "--wait", "postgres")
        compose("run", "--rm", "--no-deps", "web", "python", "manage.py", "check")
        compose("run", "--rm", "--no-deps", "web", "python", "manage.py", "migrate", "--noinput")
        print("Ready. Run ./start.sh", flush=True)
    else:
        if not (ROOT / ".env").exists():
            raise RuntimeError("Missing .env; run ./setup.sh first.")
        compose("up", "-d", "--wait", "--no-build", "--pull", "never", "postgres")
        compose(
            "run",
            "--rm",
            "--no-deps",
            "web",
            "python",
            "manage.py",
            "migrate",
            "--check",
        )
        compose(
            "up",
            "-d",
            "--wait",
            "--no-build",
            "--pull",
            "never",
            "web",
            "redis",
            "redis-stream",
            "egress",
            "dispatcher",
            "browser",
        )
        print("AKVA CLUB: http://127.0.0.1:8000/api/health/\nStop: docker compose stop", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print(f"Backend: {error}", file=sys.stderr)
        sys.exit(1)
