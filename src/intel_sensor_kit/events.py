"""Thread-safe in-process event bus for live daemon updates."""

from __future__ import annotations

import queue
import threading
from typing import Any

Event = dict[str, Any]


class EventBus:
    """Fan-out event bus with bounded per-subscriber queues.

    Slow subscribers do not block publishers. When a subscriber's queue is
    full, the oldest event is dropped to make room for the newest one.
    """

    def __init__(self, maxsize: int = 100) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be at least 1")
        self._maxsize = maxsize
        self._lock = threading.Lock()
        self._subscribers: set[queue.Queue[Event]] = set()

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def subscribe(self) -> queue.Queue[Event]:
        """Register a subscriber and return its queue."""
        subscriber: queue.Queue[Event] = queue.Queue(maxsize=self._maxsize)
        with self._lock:
            self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: queue.Queue[Event]) -> None:
        """Remove a subscriber. Safe if already removed."""
        with self._lock:
            self._subscribers.discard(subscriber)

    def publish(self, event: Event) -> None:
        """Deliver an event to every current subscriber."""
        with self._lock:
            subscribers = list(self._subscribers)

        for subscriber in subscribers:
            try:
                subscriber.put_nowait(event)
            except queue.Full:
                try:
                    subscriber.get_nowait()
                except queue.Empty:
                    pass
                try:
                    subscriber.put_nowait(event)
                except queue.Full:
                    pass
