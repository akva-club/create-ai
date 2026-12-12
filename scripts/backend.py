#!/usr/bin/env python3
"""Manage only this checkout's backend and PostgreSQL; never touch other services."""

import argparse
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import psycopg
from dotenv import load_dotenv, set_key
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".venv/bin/python"


def run(arguments, **kwargs):
    return subprocess.run(arguments, cwd=ROOT, check=True, **kwargs)


def port_available(port: int) -> bool:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def create_environment() -> None:
    path = ROOT / ".env"
    if path.exists():
        return
    contents = (
        (ROOT / ".env.example")
        .read_text()
        .replace("replace-with-local-password", secrets.token_urlsafe(32))
    )
    with open(path, "x", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(contents)
    print("Created ignored .env with a random local database password.", flush=True)


class Database:
    def __init__(self, mode: str):
        self.mode = mode
        self.pg_bin = None
        self.data = ROOT / "data/postgres/local"
        self.url = os.environ.get("DATABASE_URL", "")
        if mode not in {"docker", "local", "external"}:
            raise RuntimeError("AKVA_DATABASE_MODE must be docker, local, or external.")
        if mode != "external":
            parsed = urlsplit(self.url)
            expected = (
                os.environ.get("POSTGRES_USER"),
                os.environ.get("POSTGRES_PASSWORD"),
                os.environ.get("POSTGRES_DB"),
            )
            actual = (
                unquote(parsed.username or ""),
                unquote(parsed.password or ""),
                unquote(parsed.path.lstrip("/")),
            )
            if (
                parsed.scheme not in {"postgres", "postgresql"}
                or parsed.hostname not in {"127.0.0.1", "localhost"}
                or parsed.port != 55432
                or not all(expected)
                or actual != expected
            ):
                raise RuntimeError(
                    "Managed database requires DATABASE_URL on 127.0.0.1:55432 matching "
                    "POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB. "
                    "For a separately managed PostgreSQL 17 use --database external."
                )

    def compose(self, *arguments, **kwargs):
        return run(
            [
                "docker",
                "compose",
                "--project-directory",
                str(ROOT),
                "--env-file",
                str(ROOT / ".env"),
                "-f",
                str(ROOT / "compose.yaml"),
                *arguments,
            ],
            **kwargs,
        )

    def native_binary(self, name: str) -> str:
        if self.pg_bin is None:
            candidates = [
                os.environ.get("POSTGRES_BIN", ""),
                str(ROOT / ".local/postgresql/bin"),
                "/Applications/Postgres.app/Contents/Versions/17/bin",
                "/opt/homebrew/opt/postgresql@17/bin",
                "/usr/local/opt/postgresql@17/bin",
                str(Path(shutil.which("pg_ctl") or "/missing/pg_ctl").parent),
            ]
            for candidate in filter(None, candidates):
                executable = Path(candidate).expanduser().resolve() / "pg_ctl"
                if not executable.is_file():
                    continue
                version = run([str(executable), "--version"], capture_output=True, text=True)
                if re.search(r"\(PostgreSQL\) 17\.", version.stdout):
                    self.pg_bin = executable.parent
                    break
            if self.pg_bin is None:
                raise RuntimeError(
                    "PostgreSQL 17 binaries not found. Set POSTGRES_BIN to their bin directory "
                    "(e.g. .local/postgresql/bin); see README native macOS setup."
                )
        executable = self.pg_bin / name
        if not executable.is_file():
            raise RuntimeError(f"PostgreSQL 17 binary {name} is missing.")
        return str(executable)

    def start(self, *, setup: bool) -> bool:
        """Return whether this invocation started a database that it may later stop."""
        if self.mode == "external":
            return False
        if self.mode == "docker":
            if shutil.which("docker") is None:
                raise RuntimeError("Install/start Docker with Compose, or use --database local.")
            run(["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            running = self.compose(
                "ps", "--status", "running", "-q", "postgres", capture_output=True, text=True
            ).stdout.strip()
            if running:
                return False
            if not port_available(55432):
                raise RuntimeError("Port 55432 is occupied; the existing process was left running.")
            # Only explicit setup is allowed to download a database runtime.
            if not setup:
                self.compose("config", "--quiet")
            try:
                self.compose(
                    "up",
                    "-d",
                    "--wait",
                    "--wait-timeout",
                    "60",
                    "--pull",
                    "missing" if setup else "never",
                    "postgres",
                )
            except BaseException:
                self.stop()
                raise
            return True

        pg_ctl = self.native_binary("pg_ctl")
        if not (self.data / "PG_VERSION").exists():
            if not setup:
                raise RuntimeError("Native cluster is not initialized; run setup.sh first.")
            if not port_available(55432):
                raise RuntimeError("Port 55432 is occupied; the existing process was left running.")
            self.data.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", dir=ROOT / ".local") as password_file:
                password_file.write(os.environ["POSTGRES_PASSWORD"])
                password_file.flush()
                run(
                    [
                        self.native_binary("initdb"),
                        "-D",
                        str(self.data),
                        "--username",
                        os.environ["POSTGRES_USER"],
                        "--encoding=UTF8",
                        "--locale=C",
                        "--auth=scram-sha-256",
                        "--pwfile",
                        password_file.name,
                    ]
                )
        if (self.data / "PG_VERSION").read_text().strip() != "17":
            raise RuntimeError("Native data directory is not PostgreSQL 17; it was left unchanged.")
        status = subprocess.run(
            [pg_ctl, "-D", str(self.data), "status"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if status.returncode == 0:
            return False
        if not port_available(55432):
            raise RuntimeError("Port 55432 is occupied; the existing process was left running.")
        socket_dir = ROOT / ".local/postgres-socket"
        socket_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        options = shlex.join(["-h", "127.0.0.1", "-p", "55432", "-k", str(socket_dir)])
        try:
            run(
                [
                    pg_ctl,
                    "-D",
                    str(self.data),
                    "-l",
                    str(ROOT / ".local/postgres.log"),
                    "-o",
                    options,
                    "-w",
                    "-t",
                    "30",
                    "start",
                ]
            )
        except BaseException:
            self.stop()
            raise
        return True

    def create_native_database(self) -> None:
        if self.mode != "local":
            return
        try:
            with psycopg.connect(
                self.url, dbname="postgres", connect_timeout=3, autocommit=True
            ) as connection:
                name = os.environ["POSTGRES_DB"]
                exists = connection.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
                ).fetchone()
                if not exists:
                    connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        except psycopg.Error:
            raise RuntimeError(
                "Could not create native database; check .env and PostgreSQL log."
            ) from None

    def check(self) -> None:
        try:
            with psycopg.connect(self.url, connect_timeout=3) as connection:
                if not 170000 <= connection.info.server_version < 180000:
                    raise RuntimeError("STAGE=BASE requires PostgreSQL 17.")
                if connection.execute("SELECT 1").fetchone() != (1,):
                    raise RuntimeError("PostgreSQL SELECT 1 failed.")
        except (psycopg.Error, ValueError):
            raise RuntimeError(
                "PostgreSQL connection failed; check DATABASE_URL and selected database mode."
            ) from None

    def stop(self) -> None:
        if self.mode == "docker":
            self.compose("stop", "postgres")
        elif self.mode == "local":
            run([self.native_binary("pg_ctl"), "-D", str(self.data), "-w", "-m", "fast", "stop"])


def start_server(database: Database) -> None:
    if not port_available(8000):
        raise RuntimeError("Port 8000 is occupied; the existing process was left running.")
    started = False
    child = None
    try:
        started = database.start(setup=False)
        database.check()
        run([str(PYTHON), "manage.py", "check"])
        run([str(PYTHON), "manage.py", "migrate", "--check"])
        print("AKVA CLUB BASE: http://127.0.0.1:8000/api/health/ (Ctrl+C to stop)", flush=True)
        child = subprocess.Popen(
            [str(PYTHON), "manage.py", "runserver", "127.0.0.1:8000", "--noreload"],
            cwd=ROOT,
            start_new_session=True,
        )
        code = child.wait()
        if code:
            raise RuntimeError(f"Django exited with status {code}.")
    finally:
        if child is not None and child.poll() is None:
            child.send_signal(signal.SIGINT)
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        if started:
            database.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["setup", "start"])
    parser.add_argument("--backend-only", action="store_true", help="BASE is always backend-only")
    parser.add_argument("--database", choices=["docker", "local", "external"])
    arguments = parser.parse_args()
    if arguments.command == "setup":
        create_environment()
    if not (ROOT / ".env").exists():
        raise RuntimeError("Missing .env; run ./setup.sh --backend-only first.")
    load_dotenv(ROOT / ".env", override=False)
    if arguments.database:
        os.environ["AKVA_DATABASE_MODE"] = arguments.database
        if arguments.command == "setup":
            set_key(ROOT / ".env", "AKVA_DATABASE_MODE", arguments.database)
    database = Database(os.environ.get("AKVA_DATABASE_MODE", "docker"))
    if arguments.command == "setup":
        database.start(setup=True)
        database.create_native_database()
        database.check()
        run([str(PYTHON), "manage.py", "check"])
        run([str(PYTHON), "manage.py", "migrate", "--noinput"])
        run([str(PYTHON), "scripts/verify_base.py"])
        print("BASE_READY. Database remains running. Start backend: ./start.sh --backend-only")
    else:
        start_server(database)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped this invocation's backend and any database it started.")
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Backend: {error}", file=sys.stderr)
        sys.exit(1)
