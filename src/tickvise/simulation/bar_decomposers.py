"""
Bar decomposers that turn bars into the trades and quotes that may have formed them.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from itertools import pairwise

from ..core.encodings import (
    PRICE_ENCODING,
    TIMESTAMP_ENCODING,
    EncodedPrice,
    EncodedTimestamp,
)
from ..core.events import NewBar, NewQuote, NewTrade
from ..core.types import (
    AggressorSide,
    AskSize,
    BidSize,
    DataSource,
    Timestamp,
    TradeSize,
)


class BarDecomposerBase(ABC):
    """
    Abstract base class for bar decomposers.

    A bar decomposer turns bar data into a simulated stream of trades and quotes.
    It lets the simulated exchange replay bar data as the trades and quotes that may
    have formed the bars.
    Bars are taken one at a time from an iterator and their trades and quotes are
    yielded one at a time, since market data is usually too big to be held in memory.
    Each bar is yielded after its trades and quotes, so strategies can receive it.

    Subclasses must implement the following method:

    - [`._decompose_bar`](bar_decomposers.md#tickvise.simulation.bar_decomposers.BarDecomposerBase._decompose_bar)
    """

    def market_replay(
        self, bars: Iterator[NewBar]
    ) -> Iterator[NewTrade | NewQuote | NewBar]:
        """
        Turns bars into a replay of the trades and quotes that may have formed them.

        Parameters:
            bars:
                The bars to decompose, in chronological order.

        Returns:
            Each bar's trades and quotes followed by the bar, in chronological order.
        """
        for bar in bars:
            yield from self._decompose_bar(bar)
            yield bar

    @abstractmethod
    def _decompose_bar(self, bar: NewBar) -> Iterator[NewTrade | NewQuote]:
        """
        Decomposes a bar into the trades and quotes that may have formed it.

        Each trade and quote must be of the bar's instrument and fall within its period.
        The trades must open at the bar's open, reach its high and low, close at its
        close and add up to its volume.
        The data source of each trade and quote must name the bar's data source, the
        decomposer and its parameters.
        Must be deterministic, so the same bar always yields the same trades and quotes.

        Parameters:
            bar:
                The bar to decompose.

        Returns:
            The trades and quotes of the bar, in chronological order.

        Raises:
            ValueError:
                If the bar cannot have been formed by trades.
        """
        ...


class ZigzagBarDecomposer(BarDecomposerBase):
    """
    Bar decomposer going straight from the open via both extremes to the close.

    The extreme nearer the open is reached first.
    If both are equally near, an up bar reaches its low first and a down bar its high,
    since that is the shorter path, and any other bar its low.
    A bar too thin for that order reaches the other extreme first.
    Prices move by one tick size per trade, or jump between the open, the extremes and
    the close if the bar's volume is too small for that.
    Each trade is followed by a quote one tick size wide at the same time, with the
    trade at the ask after an up move and at the bid otherwise.
    The events are spread evenly over the bar's period, and the volume evenly over the
    trades.
    """

    def _decompose_bar(self, bar: NewBar) -> Iterator[NewTrade | NewQuote]:
        """
        Decomposes a bar into the trades and quotes that may have formed it.

        Implementation of the parent class's `_decompose_bar` abstract method.

        Parameters:
            bar:
                The bar to decompose.

        Raises:
            ValueError:
                If the bar's open or close lies outside its range, or its volume is too
                small for a trade at the open, both extremes and the close.
        """
        tick_size = PRICE_ENCODING.encode(bar.instrument.tick_size)
        period_start = TIMESTAMP_ENCODING.decode(bar.period_start)
        if not bar.low <= bar.open <= bar.high or not bar.low <= bar.close <= bar.high:
            raise ValueError(f"Open or close outside the bar at {period_start}.")

        to_low, to_high = bar.open - bar.low, bar.high - bar.open
        low_first = to_low < to_high if to_low != to_high else bar.close >= bar.open
        if bar.volume < 4 and bar.close in (bar.low, bar.high):
            low_first = bar.close == bar.high
        extremes = (bar.low, bar.high) if low_first else (bar.high, bar.low)

        prices = [bar.open]
        for end in (*extremes, bar.close):
            step = tick_size if end > prices[-1] else -tick_size
            prices += map(EncodedPrice, range(prices[-1] + step, end + step, step))
        if len(prices) > bar.volume:
            waypoints = pairwise((bar.open, *extremes, bar.close))
            prices = [bar.open] + [end for start, end in waypoints if end != start]
        if len(prices) > bar.volume:
            raise ValueError(f"Volume too small for the bar at {period_start}.")

        for index, price in enumerate(prices):
            exchange_time = TIMESTAMP_ENCODING.encode(
                Timestamp(
                    period_start + bar.bar_interval * (index + 1) / (len(prices) + 1)
                )
            )
            moved_up = index > 0 and price > prices[index - 1]
            yield NewTrade(
                instrument=bar.instrument,
                exchange_time=exchange_time,
                price=price,
                size=TradeSize(
                    bar.volume // len(prices)
                    + (1 if index < bar.volume % len(prices) else 0)
                ),
                aggressor_side=(
                    None
                    if index == 0
                    else AggressorSide.BUY if moved_up else AggressorSide.SELL
                ),
                data_source=DataSource(f"{bar.data_source}/{type(self).__name__}"),
                is_historical=bar.is_historical,
            )
            yield NewQuote(
                instrument=bar.instrument,
                exchange_time=exchange_time,
                bid_price=EncodedPrice(price - tick_size) if moved_up else price,
                bid_size=BidSize(1),
                ask_price=price if moved_up else EncodedPrice(price + tick_size),
                ask_size=AskSize(1),
                data_source=DataSource(f"{bar.data_source}/{type(self).__name__}"),
                is_historical=bar.is_historical,
            )
