"""
Simulated datafeed connector for backtesting.

Drip-feeds `NewBar` event messages into the system one-by-one from a
provided `.pkl` file with serialized bar data  (`NewBar` event messages).
"""

import pickle
from dataclasses import replace
from pathlib import Path
from time import time_ns

from ..core.events import ShutdownDecided
from ..core.instruments import InstrumentBase
from ..core.types import BarInterval, Reason
from ..core.encodings import EncodedTimestamp
from ..core.eventbus import EventBus
from .base import DatafeedConnectorBase


class SimulatedDatafeedConnector(DatafeedConnectorBase):
    """
    Datafeed connector that replays historical bar data from a pickle file.

    The pickle file must contain a chronological sequence of `NewBar`
    objects.
    Only bars whose `(instrument, bar_interval)` pair is in the `data_subscriptions`
    set are emitted.

    Warning:
        The pickle file must have been serialized with the same version of the
        `NewBar` dataclass that is used now to deserialize it.
        If fields have been added, removed, or renamed since the file was written,
        `pickle.load` will raise an error or silently produce corrupt objects.
        Re-export the historical data after schema changes.

    Parameters:
        event_bus:
            Event bus instance to publish bars through.
        data_subscriptions:
            Set of `(instrument, bar_interval)` pairs to replay.
        path_to_pkl:
            Path to the pickle file containing serialized `NewBar` events.
        max_bars:
            Optional cap on the number of bars to emit; `None` replays all bars in the
            `.pkl` file.
    """

    def __init__(
        self,
        event_bus: EventBus,
        data_subscriptions: set[tuple[InstrumentBase, BarInterval]],
        path_to_pkl: Path,
        max_bars: int | None = None,
    ) -> None:
        self._path_to_pkl = path_to_pkl
        self._max_bars = max_bars

        super().__init__(event_bus, data_subscriptions)

    def _connect(self) -> None:
        """
        Replay bars from the pickle file onto the event bus.

        Reads serialized `NewBar` events sequentially, filters by `data_subscriptions`,
        replaces the stale serialization timestamp with the current timestamp, and
        emits each matching bar.

        After each `emit`, it waits until the system is idle, so every bar is fully
        processed before the next one is emitted.

        After all bars have been emitted (or `max_bars` is reached), it waits for the
        system to fully drain and then emits a `ShutdownDecided` to signal the end of
        the backtest.

        If another component publishes a `ShutdownDecided` during the replay (e.g.,
        after a crash), the replay stops and no further `ShutdownDecided` is emitted.
        """
        bars_emitted = 0
        with open(self._path_to_pkl, "rb") as f:
            while not self._event_bus.is_shutting_down:
                try:
                    bar = pickle.load(f)
                except EOFError:
                    break
                if (bar.instrument, bar.bar_interval) in self._data_subscriptions:
                    self.emit(replace(bar, timestamp=EncodedTimestamp(time_ns())))
                    self._event_bus.wait_until_idle_or_shutdown()
                    bars_emitted += 1
                    if self._max_bars is not None and bars_emitted == self._max_bars:
                        break

        self._event_bus.wait_until_idle_or_shutdown()
        if self._event_bus.is_shutting_down:
            return
        self.emit(
            ShutdownDecided(
                reason=Reason(f"end of historical data ({bars_emitted} bars emitted)")
            )
        )

    def _disconnect(self) -> None:
        """
        No-op since the simulated datafeed has no external connection to close.
        """
        pass
