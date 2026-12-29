"""
Base class for implementing technical analysis indicators.
"""

from abc import ABC, abstractmethod
from collections import deque


class IndicatorBase[Input](ABC):
    """
    Abstract base class for indicators.

    Each input fed via
    [`.update`](base.md#tickvise.indicators.base.IndicatorBase.update) gives the
    indicator its next value, e.g., a bar close or the value of another indicator.
    `Input` is the type of one input (e.g., `float` for an SMA of bar closes).
    [`.peek`](base.md#tickvise.indicators.base.IndicatorBase.peek) returns the value
    the next input would give, without changing the indicator.
    Values are NaN until the indicator has seen enough inputs.

    Subclasses must implement the following methods:

    - [`._compute`](base.md#tickvise.indicators.base.IndicatorBase._compute)
    - [`._remember`](base.md#tickvise.indicators.base.IndicatorBase._remember)
    """

    def __init__(self, max_history: int = 100) -> None:
        """
        Parameters:
            max_history:
                Number of most recent values to keep.
        """
        self._values: deque[float] = deque(maxlen=max_history)
        """
        Most recent values, the latest last.
        """

    def __getitem__(self, index: int) -> float:
        """
        Returns a past value, e.g., `-1` for the latest, `-2` for the one before.

        Parameters:
            index:
                Position of the value, counted back from the latest.

        Returns:
            The value, or NaN if it is not kept.
        """
        try:
            return self._values[index]
        except IndexError:
            return float("nan")

    @property
    def value(self) -> float:
        """
        Latest value, or NaN before the first input.
        """
        return self[-1]

    def update(self, next_input: Input) -> None:
        """
        Feeds the next input and keeps the value it gives.

        Parameters:
            next_input:
                The next input.
        """
        next_value = self._compute(next_input)
        self._remember(next_input)
        self._values.append(next_value)

    def peek(self, next_input: Input) -> float:
        """
        Returns the value the next input would give, without changing the indicator.

        Parameters:
            next_input:
                The input that may come next.

        Returns:
            The value the input would give.
        """
        return self._compute(next_input)

    @abstractmethod
    def _compute(self, next_input: Input) -> float:
        """
        Computes the value the next input gives.

        Must not change the indicator, since
        [`.peek`](base.md#tickvise.indicators.base.IndicatorBase.peek) calls it for
        inputs that may never come.

        Parameters:
            next_input:
                The next input.

        Returns:
            The value, or NaN if the indicator has not seen enough inputs yet.
        """
        ...

    @abstractmethod
    def _remember(self, next_input: Input) -> None:
        """
        Keeps what the indicator needs of the next input to compute later values.

        Called by [`.update`](base.md#tickvise.indicators.base.IndicatorBase.update)
        after [`._compute`](base.md#tickvise.indicators.base.IndicatorBase._compute).
        Indicators that need nothing beyond their own values implement it with `pass`.

        Parameters:
            next_input:
                The next input.
        """
        ...
