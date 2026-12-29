"""
Moving average indicators.
"""

from collections import deque

from .base import IndicatorBase


class SMA(IndicatorBase[float]):
    """
    Simple moving average of the last `period` inputs.
    """

    def __init__(self, period: int) -> None:
        """
        Parameters:
            period:
                Number of inputs to average over. Must be >= 1.

        Raises:
            ValueError: If `period` is less than 1.
        """
        if period < 1:
            raise ValueError("period must be positive")
        super().__init__()
        self._period = period
        self._window: deque[float] = deque()
        """
        Last `period - 1` inputs, which the next input completes to a full period.
        """
        self._sum: float = 0.0
        """
        Sum of the inputs in `_window`, kept so that a value costs the same at any
        period.
        """

    def _compute(self, next_input: float) -> float:
        if len(self._window) < self._period - 1:
            return float("nan")
        return (self._sum + next_input) / self._period

    def _remember(self, next_input: float) -> None:
        self._window.append(next_input)
        self._sum += next_input

        if len(self._window) == self._period:
            self._sum -= self._window.popleft()
