"""
Bar decomposers that turn bars into the trades and quotes that may have formed them.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator

from ..core.events import NewBar, NewQuote, NewTrade


class BarDecomposerBase(ABC):
    """
    Abstract base class for bar decomposers.

    A bar decomposer turns bar data into a simulated stream of trades and quotes.
    It lets the simulated exchange replay bar data as the trades and quotes that may
    have formed the bars.
    Bars are taken one at a time from an iterator and their trades and quotes are
    yielded one at a time, since market data is usually too big to be held in memory.

    Subclasses must implement the following method:

    - [`.decompose`](bar_decomposers.md#tickvise.simulation.bar_decomposers.BarDecomposerBase.decompose)
    """

    @abstractmethod
    def decompose(self, bars: Iterator[NewBar]) -> Iterator[NewTrade | NewQuote]:
        """
        Decomposes bars into the trades and quotes that may have formed them.

        Must yield all trades and quotes of a bar before taking the next from `bars`.
        Each trade and quote must be of the bar's instrument and fall within its period.
        The trades of each bar must open at its open, reach its high and low, close at
        its close and add up to its volume.
        The data source of each trade and quote must name the bar's data source, the
        decomposer and its parameters.
        Must be deterministic, so the same bars always yield the same trades and quotes.

        Parameters:
            bars:
                The bars to decompose, in chronological order.

        Returns:
            The trades and quotes of all bars, in chronological order.

        Raises:
            ValueError:
                If a bar cannot have been formed by trades.
        """
        ...
