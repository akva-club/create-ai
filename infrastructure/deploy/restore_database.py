"""Restore explicitly selected database credentials without changing database records."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit


def restore_configuration(previous: Path, environment: Path) -> None:
    """Read private container metadata and atomically restore only database settings."""
    containers = json.loads(previous.read_text())
    if not isinstance(containers, list) or len(containers) != 1:
        raise ValueError("Exactly one previous web container is required.")
    container = containers[0]
    if not isinstance(container, dict) or not isinstance(container.get("Config"), dict):
        raise ValueError("The previous container configuration is invalid.")
    values = container["Config"].get("Env")
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ValueError("The previous container environment is invalid.")
    urls = [
        value.removeprefix("DATABASE_URL=") for value in values if value.startswith("DATABASE_URL=")
    ]
    if len(urls) != 1:
        raise ValueError("The previous container must have one DATABASE_URL.")
    parsed = urlsplit(urls[0])
    if parsed.scheme not in {"postgres", "postgresql"} or not all(
        (parsed.username, parsed.password, parsed.hostname, parsed.path.strip("/"))
    ):
        raise ValueError("The previous database configuration is incomplete.")
    restored = {
        "POSTGRES_USER": unquote(parsed.username),
        "POSTGRES_PASSWORD": unquote(parsed.password),
        "POSTGRES_DB": unquote(parsed.path.strip("/")),
        "DATABASE_URL": urls[0],
    }
    if any(not re.fullmatch(r"[A-Za-z0-9_:/@.%-]+", value) for value in restored.values()):
        raise ValueError("Restore database values containing special characters manually.")
    original = environment.read_text()
    backup = environment.with_name(".env.before-database-restore")
    with backup.open("x") as output:
        backup.chmod(0o600)
        output.write(original)
    lines = [
        line for line in original.splitlines() if line.partition("=")[0].strip() not in restored
    ]
    lines.extend(f"{key}={value}" for key, value in restored.items())
    with NamedTemporaryFile(mode="w", dir=environment.parent, delete=False) as output:
        output.write("\n".join(lines) + "\n")
        temporary = Path(output.name)
    temporary.chmod(0o600)
    temporary.replace(environment)
    print("Previous database configuration restored; other private settings preserved.")


def main() -> None:
    """Restrict private file permissions and execute the explicitly selected restoration."""
    os.umask(0o077)
    restore_configuration(Path("/previous.json"), Path("/deployment/.env"))


if __name__ == "__main__":
    main()
