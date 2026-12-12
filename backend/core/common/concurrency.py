"""Bounded parallel execution of independent tasks that may use the database."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from django.db import connections


class TaskRunner(Protocol):
    """Runs a function over items and returns the results in item order."""

    def map[T, R](self, function: Callable[[T], R], items: Sequence[T]) -> list[R]:
        """Return ``function(item)`` for every item, in order; re-raise the first error."""
        ...


class ThreadedRunner:
    """Run tasks on worker threads of one call; each thread closes its database connections.

    Tasks must not rely on the caller's transaction: every worker uses its own
    connection and sees only committed data.
    """

    def __init__(self, workers: int) -> None:
        """Bound the number of concurrent tasks; raise ValueError when below one."""
        if workers < 1:
            raise ValueError("A task runner needs at least one worker.")
        self.workers = workers

    def map[T, R](self, function: Callable[[T], R], items: Sequence[T]) -> list[R]:
        """Return ``function(item)`` for every item, in order; re-raise the first error."""
        if not items:
            return []

        def task(item: T) -> R:
            """Run one item and release this worker's database connections."""
            try:
                return function(item)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=min(self.workers, len(items))) as pool:
            return list(pool.map(task, items))
