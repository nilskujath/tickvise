"""
Example strategy implementations that demonstrate how to subclass `StrategyBase`.

These are educational references and/or dummy strategies to test the system, not
production-ready strategies.
"""

from ..core.encodings import price
from ..core.events import NewBar, NewQuote, NewTrade
from ..core.instruments import InstrumentBase
from ..core.types import BarInterval, Price, Quantity, TradeSide

from ..indicators.moving_averages import SMA

from ..core.eventbus import EventBus

from .base import StrategyBase


class SMACrossover(StrategyBase):
    """
    A simple moving average crossover strategy.

    Goes long one contract when the fast SMA crosses above the slow SMA, and closes the
    position when the fast SMA crosses back below the slow SMA.
    Trades with limit orders ten ticks beyond the triggering bar's close price level,
    so that they are marketable and fill at the best bid or ask.

    Parameters:
        event_bus:
            Event bus instance this component subscribes to and publishes through.
        instrument:
            Instrument this strategy trades.
        bar_interval:
            Bar interval of the bars the strategy trades on.
        fast_period:
            Period for the fast SMA.
        slow_period:
            Period for the slow SMA.
    """

    def __init__(
        self,
        event_bus: EventBus,
        instrument: InstrumentBase,
        bar_interval: BarInterval,
        fast_period: int = 10,
        slow_period: int = 20,
    ) -> None:
        """
        Initialize the strategy with its event bus, instrument, and SMA periods.

        Creates a fast and slow SMA, both fed with each bar's close price level.

        Parameters:
            event_bus:
                Event bus instance this component subscribes to and publishes through.
            instrument:
                Instrument this strategy trades.
            bar_interval:
                Bar interval of the bars the strategy trades on.
            fast_period:
                Period for the fast SMA.
            slow_period:
                Period for the slow SMA.
        """
        super().__init__(event_bus, {instrument})
        self._instrument = instrument
        self._bar_interval = bar_interval
        self._fast_sma = SMA(fast_period)
        self._slow_sma = SMA(slow_period)
        self._limit_offset = Price(10 * instrument.tick_size)

    def on_start(self) -> None:
        """
        Implement the abstract `on_start` method by requesting the bar stream.
        """
        self.request_data_stream(self._instrument, NewBar, self._bar_interval)

    def on_bar(self, event: NewBar) -> None:
        """
        Implement the abstract `on_bar` method with the crossover logic.

        Parameters:
            event:
                The completed bar event.
        """
        close = price(event.close)
        self._fast_sma.update(close)
        self._slow_sma.update(close)
        fast, slow = self._fast_sma, self._slow_sma

        crossed_above = fast[-2] <= slow[-2] and fast[-1] > slow[-1]
        crossed_below = fast[-2] >= slow[-2] and fast[-1] < slow[-1]

        if crossed_above and self.position() == 0:
            buy_limit = Price(close + self._limit_offset)
            self.submit_order(TradeSide.BUY, Quantity(1), buy_limit)
        elif crossed_below and self.position() > 0:
            sell_limit = Price(close - self._limit_offset)
            self.submit_order(TradeSide.SELL, Quantity(self.position()), sell_limit)

    def on_trade(self, event: NewTrade) -> None:
        """
        Implement the abstract `on_trade` method; the strategy trades on bars only.
        """
        pass

    def on_quote(self, event: NewQuote) -> None:
        """
        Implement the abstract `on_quote` method; the strategy trades on bars only.
        """
        pass
