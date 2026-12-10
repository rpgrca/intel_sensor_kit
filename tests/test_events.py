"""Unit tests for the in-process event bus."""

from __future__ import annotations

import unittest

from intel_sensor_kit.events import EventBus


class EventBusTests(unittest.TestCase):
    def test_publish_to_subscriber(self) -> None:
        bus = EventBus()
        queue = bus.subscribe()

        bus.publish({"type": "update", "kit": "office"})

        self.assertEqual(queue.get_nowait(), {"type": "update", "kit": "office"})

    def test_multiple_subscribers(self) -> None:
        bus = EventBus()
        first = bus.subscribe()
        second = bus.subscribe()

        bus.publish({"n": 1})

        self.assertEqual(first.get_nowait(), {"n": 1})
        self.assertEqual(second.get_nowait(), {"n": 1})

    def test_unsubscribe_stops_delivery(self) -> None:
        bus = EventBus()
        queue = bus.subscribe()
        bus.unsubscribe(queue)

        bus.publish({"n": 1})

        self.assertTrue(queue.empty())
        self.assertEqual(bus.subscriber_count, 0)

    def test_full_queue_drops_oldest(self) -> None:
        bus = EventBus(maxsize=2)
        queue = bus.subscribe()
        bus.publish({"n": 1})
        bus.publish({"n": 2})
        bus.publish({"n": 3})

        self.assertEqual(queue.get_nowait(), {"n": 2})
        self.assertEqual(queue.get_nowait(), {"n": 3})
        self.assertTrue(queue.empty())

    def test_publish_without_subscribers(self) -> None:
        bus = EventBus()
        bus.publish({"n": 1})
        self.assertEqual(bus.subscriber_count, 0)

    def test_unsubscribe_unknown_queue(self) -> None:
        bus = EventBus()
        queue = bus.subscribe()
        bus.unsubscribe(queue)
        bus.unsubscribe(queue)
        self.assertEqual(bus.subscriber_count, 0)

    def test_invalid_maxsize(self) -> None:
        with self.assertRaises(ValueError):
            EventBus(maxsize=0)

    def test_subscriber_count(self) -> None:
        bus = EventBus()
        first = bus.subscribe()
        bus.subscribe()

        self.assertEqual(bus.subscriber_count, 2)

        bus.unsubscribe(first)
        self.assertEqual(bus.subscriber_count, 1)


if __name__ == "__main__":
    unittest.main()
