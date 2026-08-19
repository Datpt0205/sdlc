"""SqliteBackedInProcessEventBus — persist first, publish live second (PLAN.md §28).

Crash sau persist nhưng trước publish: UI reconnect vẫn replay được từ DB.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import AsyncIterator

from agentic_platform.application.events import RunEvent
from agentic_platform.application.ports import EventRepository


class SqliteBackedInProcessEventBus:
    def __init__(self, repository: EventRepository) -> None:
        self._repository = repository
        self._subscribers: dict[str, list[asyncio.Queue[RunEvent]]] = defaultdict(list)

    async def publish(self, event: RunEvent) -> RunEvent:
        stamped = self._repository.append(event)  # persist first
        for queue in list(self._subscribers.get(stamped.run_id, [])):
            queue.put_nowait(stamped)  # publish live second
        return stamped

    async def subscribe(self, run_id: str, after_sequence: int = 0) -> AsyncIterator[RunEvent]:
        queue: asyncio.Queue[RunEvent] = asyncio.Queue()
        self._subscribers[run_id].append(queue)
        try:
            # replay từ DB trước, sau đó live — dedupe bằng sequence
            last = after_sequence
            for ev in self._repository.list_events(run_id, after_sequence):
                last = ev.sequence
                yield ev
            while True:
                ev = await queue.get()
                if ev.sequence <= last:
                    continue
                last = ev.sequence
                yield ev
        finally:
            self._subscribers[run_id].remove(queue)
