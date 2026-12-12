#!/usr/bin/env python3
"""Django management entrypoint."""

import os
import sys


def main() -> None:
    """Execute a Django management command with the project's runtime settings."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
