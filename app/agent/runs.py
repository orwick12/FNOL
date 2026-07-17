"""In-process run registry and kill switch — roadmap A3.

TWO KILL MECHANISMS, BECAUSE ONE IS NOT ENOUGH
-----------------------------------------------
- **This registry** holds the asyncio Task and a cancel Event for every run in
  THIS process. `request_kill()` sets the event *and* cancels the task. The
  event gives a clean cooperative stop at the next boundary; the cancel
  interrupts an in-flight `messages.create()` mid-HTTP. Sub-second.
- **`investigations.kill_requested_at`** (see app/agent/audit.py) is the
  portable path, checked before every provider call. Turn granularity.

THE LIMITATION, STATED
-----------------------
Under `uvicorn --workers N`, this registry only reaches runs in the same worker.
A kill request that lands on worker 2 cannot cancel a task on worker 1. The DB
flag is what covers that, at turn granularity.

Do not let a demo imply the in-process switch is the whole story. "The kill
switch works" is true here and would be false at N>1 without the DB flag.
"""

import asyncio
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class RunHandle:
    """One live investigation."""

    investigation_id: int
    cancel: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


class RunRegistry:
    """Tracks live runs so they can be killed mid-flight."""

    def __init__(self) -> None:
        self._runs: dict[int, RunHandle] = {}

    def register(self, investigation_id: int) -> RunHandle:
        handle = RunHandle(investigation_id=investigation_id)
        self._runs[investigation_id] = handle
        return handle

    def attach_task(self, investigation_id: int, task: asyncio.Task) -> None:
        handle = self._runs.get(investigation_id)
        if handle:
            handle.task = task

    def get(self, investigation_id: int) -> RunHandle | None:
        return self._runs.get(investigation_id)

    def request_kill(self, investigation_id: int) -> bool:
        """Stop a run now. Returns False if it is not in this process."""
        handle = self._runs.get(investigation_id)
        if handle is None:
            # Either finished, or running on another worker. The DB flag is the
            # fallback and the caller sets it regardless.
            return False

        handle.cancel.set()
        if handle.task and not handle.task.done():
            handle.task.cancel()
        logger.warning("kill requested for investigation %s", investigation_id)
        return True

    def release(self, investigation_id: int) -> None:
        self._runs.pop(investigation_id, None)

    def live_ids(self) -> list[int]:
        return [i for i, h in self._runs.items() if h.task and not h.task.done()]

    async def cancel_all(self, timeout: float = 10.0) -> None:
        """Shutdown hook: do not leave investigations running into the void.

        Cancelling is not enough on its own. A cancelled task must still get a
        turn on the loop to run its `except CancelledError -> finalise_sync`
        block, or the terminal "killed" row is never written and the loop tears
        down around a half-finished run. So we cancel every live run and then
        AWAIT them here, bounded by `timeout`, so the guarantee lives with the
        mechanism rather than with whoever remembers to gather afterwards.
        """
        live = [h.task for h in self._runs.values() if h.task and not h.task.done()]
        for investigation_id in list(self._runs):
            self.request_kill(investigation_id)
        if live:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*live, return_exceptions=True), timeout=timeout
                )
            except asyncio.TimeoutError:
                logger.warning(
                    "timed out waiting for %d investigation(s) to finalise", len(live)
                )


# Module-level singleton, mirroring how the app holds other shared state.
registry = RunRegistry()
