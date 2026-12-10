"""Module containing moving average indicators."""

# fmt: off
from collections import defaultdict, deque
# fmt: on

from ..core.events import NewBar
from ..core.instruments import InstrumentBase
from ..core.types import BarInterval
from .base import IndicatorName, IndicatorValue
from .base import IndicatorBase


class SMA(IndicatorBase):
    """
    Simple Moving Average of the source indicator's output values.

    Returns `float("nan")` until enough bars have been received to fill the
    averaging window.

    Example:
        ```python
        sma = SMA(20, Close())
        ```
    """

    def __init__(self, period: int, source: IndicatorBase) -> None:
        """
        Parameters:
            period:
                Number of values to average over. Must be >= 1.
            source:
                The input indicator whose values are averaged. Determines
                `ON_PRICE_SCALE` — an SMA of prices is, an SMA of volume is not.

        Raises:
            ValueError: If `period` is less than 1.
        """
        if period < 1:
            raise ValueError("period must be positive")
        super().__init__()
        self.ON_PRICE_SCALE = source.ON_PRICE_SCALE
        self._period = period
        self._source = self.add_input(source)
        self._sliding_window: defaultdict[
            tuple[InstrumentBase, BarInterval], deque[IndicatorValue]
        ] = defaultdict(lambda: deque(maxlen=self._period))

    @property
    def name(self) -> IndicatorName:
        """
        Returns a unique identifier including the period and source indicator name
        (e.g., `"SMA (20, Close)"`).
        """
        return IndicatorName(f"SMA ({self._period}, {self._source.name})")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        """
        Implementation of the parent class's `_compute` abstract method.

        Appends the source indicator's latest value to the sliding window and
        returns the arithmetic mean once the window is full.

        Parameters:
            bar:
                The completed bar to compute from.

        Returns:
            The arithmetic mean of the last `period` source values, or `float("nan")` if
                the window is not yet full.
        """
        key = (bar.instrument, bar.bar_interval)
        self._sliding_window[key].append(
            self._source[bar.instrument, bar.bar_interval, -1]
        )
        if len(self._sliding_window[key]) < self._period:
            return IndicatorValue(float("nan"))
        return IndicatorValue(sum(self._sliding_window[key]) / self._period)
