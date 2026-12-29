"""
Base class for trading strategy components.
"""

from abc import abstractmethod
from collections.abc import Generator
from contextlib import contextmanager
from typing import ClassVar
from uuid import uuid4


from ..core.events import (
    EventMessageBase,
    NewBar,
    NewQuote,
    NewTrade,
    DataStreamRequest,
    DataStreamRejected,
    StopDataStreamRequest,
    OrderRequest,
    CancellationRequest,
    OrderSubmitted,
    OrderRejected,
    OrderCancelled,
    CancellationRejected,
    Fill,
    OrderExpired,
    AccountStateRequest,
    AccountStateReported,
    AccountStateRejected,
    ShutdownDecided,
)
from ..core.instruments import InstrumentBase
from ..core.types import (
    BarInterval,
    SignedPositionSize,
    OrderId,
    Quantity,
    Reason,
    TradeSide,
)
from ..core.encodings import EncodedPrice, EncodedTimestamp

from ..indicators.base import IndicatorBase, IndicatorName

from ..core.eventbus import EventBus
from ..core.subscriber import SubscriberBase


class StrategyBase(SubscriberBase):
    """
    Abstract base class for trading strategies.

    A trading strategy component executes the trading logic based on incoming market
    data and order/fill status information from the broker.
    The following event messages are observed: `NewBar`, `NewTrade`, `NewQuote`,
    `DataStreamRejected`, `OrderSubmitted`, `OrderRejected`, `OrderCancelled`,
    `CancellationRejected`, `Fill`, `OrderExpired`, `AccountStateReported`,
    `AccountStateRejected`.

    Subclasses must implement the `.on_bar`, `.on_trade` and `.on_quote` abstract
    methods to define the core trading logic.
    A strategy that does not act on one of them implements it with `pass`.

    Danger:
        Strategies filter events by instrument, which allows multiple strategies on the
        same event bus.
        However, two strategies must not trade the same instrument: each would receive
        the other's order lifecycle events and fills and fail with a `KeyError` on
        orders it never submitted, and both would track the account's combined position
        in the instrument instead of their own.
    """

    SUBSCRIBE_TO: ClassVar[tuple[type[EventMessageBase], ...]] = (
        NewBar,
        NewTrade,
        NewQuote,
        DataStreamRejected,
        OrderSubmitted,
        OrderRejected,
        OrderCancelled,
        CancellationRejected,
        Fill,
        OrderExpired,
        AccountStateReported,
        AccountStateRejected,
    )

    def __init__(
        self,
        event_bus: EventBus,
        instruments: set[InstrumentBase],
        bar_interval: BarInterval,
    ) -> None:
        """
        Initialize the strategy with its event bus and the set of instruments it trades.

        Sets up internal tracking structures for indicators, orders at each lifecycle
        stage, and positions.

        Parameters:
            event_bus:
                Event bus instance this component subscribes to and publishes through.
            instruments:
                Set of instruments this strategy is allowed to trade; events for
                    instruments outside this set are discarded by `_on_event`.
            bar_interval:
                Bar interval of the bar stream requested for each instrument at start.
        """
        # fmt: off
        self._instruments:      set[InstrumentBase] = instruments
        self._bar_interval:     BarInterval = bar_interval
        self._indicators:       dict[IndicatorName, IndicatorBase] = {}
        self._pending_orders:   dict[OrderId, OrderRequest] = {}
        self._active_orders:    dict[OrderId, OrderRequest] = {}
        self._pending_cancels:  dict[OrderId, CancellationRequest] = {}
        # Last event message that reported each open position
        self._positions:        dict[InstrumentBase, Fill | AccountStateReported] = {}
        # Instruments whose account state has not been reported yet
        self._awaiting_account_state: set[InstrumentBase] = set(instruments)
        # fmt: on
        super().__init__(event_bus, instruments)

    def _post_init_hook(self) -> None:
        """
        Start the strategy and request the account state and a bar stream for each of
        its instruments.
        """
        super()._post_init_hook()
        for instrument in self._instruments:
            self.emit(AccountStateRequest(instrument=instrument))
            self.request_data_stream(instrument, NewBar, self._bar_interval)

    @contextmanager
    def _instrument_context(
        self, instrument: InstrumentBase
    ) -> Generator[None, None, None]:
        """
        Context manager that temporarily binds `_current_instrument` to the given
        instrument for the duration of the `with` block.

        This allows query methods like `position()` and `active_orders()` to default to
        the instrument currently being processed instead of requiring an explicit
        argument.

        The attribute is deleted on exit (including on exception) so that any access
        outside a `with` block raises `AttributeError` rather than silently returning
        stale state.

        Parameters:
            instrument:
                The instrument to bind as the current instrument.
        """
        self._current_instrument = instrument
        try:
            yield
        finally:
            del self._current_instrument

    def position(self, instrument: InstrumentBase | None = None) -> SignedPositionSize:
        """
        Return the signed position size for the given instrument.

        Positive values indicate a long position, negative values a short position, and
        zero means flat.

        Parameters:
            instrument:
                Instrument to query; defaults to `_current_instrument` when called
                    inside a `_instrument_context`.

        Returns:
            The net signed position size, or `0` if no position is held.
        """
        position = self._positions.get(instrument or self._current_instrument)
        return (
            position.signed_position_size
            if position is not None
            else SignedPositionSize(0)
        )

    def cost_basis(
        self, instrument: InstrumentBase | None = None
    ) -> EncodedPrice | None:
        """
        Return the cost basis of the current position for the given instrument.

        Parameters:
            instrument:
                Instrument to query; defaults to `_current_instrument` when called
                    inside a `_instrument_context`.

        Returns:
            The cost basis as an `EncodedPrice`, or `None` if no position is held.
        """
        position = self._positions.get(instrument or self._current_instrument)
        return position.position_cost_basis if position is not None else None

    def active_orders(
        self, instrument: InstrumentBase | None = None
    ) -> list[OrderRequest]:
        """
        Return all orders that have been confirmed by the broker and are currently live
        on the market for the given instrument.

        Parameters:
            instrument:
                Instrument to query; defaults to `_current_instrument` when called
                    inside a `_instrument_context`.

        Returns:
            List of active `OrderRequest` events.
        """
        instrument = instrument or self._current_instrument
        return [o for o in self._active_orders.values() if o.instrument == instrument]

    def pending_orders(
        self, instrument: InstrumentBase | None = None
    ) -> list[OrderRequest]:
        """
        Return all orders that have been submitted to the broker but are not yet
        confirmed or rejected by the broker for the given instrument.

        Parameters:
            instrument:
                Instrument to query; defaults to `_current_instrument` when called
                    inside a `_instrument_context`.

        Returns:
            List of pending `OrderRequest` events.
        """
        instrument = instrument or self._current_instrument
        return [o for o in self._pending_orders.values() if o.instrument == instrument]

    def pending_cancels(
        self, instrument: InstrumentBase | None = None
    ) -> list[CancellationRequest]:
        """
        Return all cancellation requests that have been submitted to but are not yet
        confirmed or rejected by the broker for the given instrument.

        Parameters:
            instrument:
                Instrument to query; defaults to `_current_instrument` when called
                    inside a `_instrument_context`

        Returns:
            List of pending `CancellationRequest` events.
        """
        instrument = instrument or self._current_instrument
        return [c for c in self._pending_cancels.values() if c.instrument == instrument]

    def submit_order(
        self,
        trade_side: TradeSide,
        qty: Quantity,
        limit_price: EncodedPrice,
        stop_price: EncodedPrice | None = None,
        instrument: InstrumentBase | None = None,
    ) -> OrderId:
        """
        Submit an order for the given instrument and track it as pending.

        Constructs an `OrderRequest` event, records it in `_pending_orders`, and emits
        it on the event bus.
        The order moves from `_pending_orders` to `_active_orders` once the broker
        confirms it via a `OrderSubmitted` message received by the strategy component.

        Parameters:
            trade_side:
                Direction of the order (buy or sell).
            qty:
                Number of contracts or shares to trade.
            limit_price:
                Limit price for the order.
            stop_price:
                If set, the order becomes a stop-limit order that activates at this
                    price.
            instrument:
                Instrument to submit the order for; defaults to `_current_instrument`
                    when called inside `on_bar`.

        Returns:
            The generated order ID, which can be used to track and cancel the order.
        """
        event = OrderRequest(
            instrument=instrument or self._current_instrument,
            order_id=(order_id := OrderId(uuid4())),
            trade_side=trade_side,
            qty=qty,
            limit_price=limit_price,
            stop_price=stop_price,
        )

        self._pending_orders[order_id] = event
        self.emit(event)
        return order_id

    def submit_cancel(self, order_id: OrderId) -> None:
        """
        Request cancellation of an active order.

        Constructs a `CancellationRequest` event, records it in `_pending_cancels`, and
        emits it on the event bus.

        The instrument is looked up from `_active_orders` because only broker-confirmed
        orders can be cancelled.

        Parameters:
            order_id:
                The order ID returned by `submit_order`.

        Raises:
            KeyError: If `order_id` is not in `_active_orders`.
        """
        event = CancellationRequest(
            instrument=self._active_orders[order_id].instrument,
            order_id=order_id,
        )
        self._pending_cancels[order_id] = event
        self.emit(event)

    def request_data_stream(
        self,
        instrument: InstrumentBase,
        data_type: type[NewTrade | NewQuote | NewBar],
        bar_interval: BarInterval | None = None,
        history_start: EncodedTimestamp | None = None,
    ) -> None:
        """
        Request a stream of market data for an instrument.

        Parameters:
            instrument:
                Instrument to stream market data for.
            data_type:
                Type of the market data events to stream.
            bar_interval:
                Interval of the bars; required for bars, `None` otherwise.
            history_start:
                If set, the stream first delivers historical market data from this time
                onward, then continues with live market data.
        """
        self.emit(
            DataStreamRequest(
                instrument=instrument,
                data_type=data_type,
                bar_interval=bar_interval,
                history_start=history_start,
            )
        )

    def stop_data_stream(
        self,
        instrument: InstrumentBase,
        data_type: type[NewTrade | NewQuote | NewBar],
        bar_interval: BarInterval | None = None,
    ) -> None:
        """
        Request to stop a stream of market data for an instrument.

        Parameters:
            instrument:
                Instrument to stop streaming market data for.
            data_type:
                Type of the market data events to stop streaming.
            bar_interval:
                Interval of the bars; required for bars, `None` otherwise.
        """
        self.emit(
            StopDataStreamRequest(
                instrument=instrument, data_type=data_type, bar_interval=bar_interval
            )
        )

    @abstractmethod
    def on_bar(self, event: NewBar) -> None:
        """
        Called when a new completed bar is received for an instrument this strategy
        trades.

        Subclasses implement their trading logic here.
        Query methods like `position()`, `active_orders()`, etc. default to the bar's
        instrument and only require an explicit instrument argument when querying an
        instrument other than the one currently being processed.

        Parameters:
            event:
                The completed bar event.
        """
        ...

    @abstractmethod
    def on_trade(self, event: NewTrade) -> None:
        """
        Called when a new trade is received for an instrument this strategy trades.

        Subclasses implement their trading logic here.
        Query methods like `position()`, `active_orders()`, etc. default to the trade's
        instrument and only require an explicit instrument argument when querying an
        instrument other than the one currently being processed.

        Parameters:
            event:
                The trade event.
        """
        ...

    @abstractmethod
    def on_quote(self, event: NewQuote) -> None:
        """
        Called when a new quote is received for an instrument this strategy trades.

        Subclasses implement their trading logic here.
        Query methods like `position()`, `active_orders()`, etc. default to the quote's
        instrument and only require an explicit instrument argument when querying an
        instrument other than the one currently being processed.

        Parameters:
            event:
                The quote event.
        """
        ...

    def register_indicator(self, indicator: IndicatorBase) -> IndicatorBase:
        """
        Register an indicator to be updated automatically on each new bar.

        Called during `__init__` of the subclass.
        Duplicate indicator names are rejected because the second registration would
        shadow the first in the internal dictionary.

        Parameters:
            indicator:
                The indicator instance to register.

        Returns:
            The same indicator instance, for convenient assignment in `__init__` via:
                `self._sma = self.register_indicator(SMA(20))`.

        Raises:
            ValueError: If an indicator with the same `name` is already registered.
        """
        if indicator.name in self._indicators:
            self.emit(
                ShutdownDecided(
                    reason=Reason(f"duplicate indicator {indicator.name!r}.")
                )
            )
            raise ValueError(f"duplicate indicator {indicator.name!r}.")

        self._indicators[indicator.name] = indicator
        return indicator

    def _update_indicators(self, event: NewBar) -> None:
        """
        Update all registered indicators with the new bar.

        Called before the trading logic so that indicator values are current
        when `on_bar` runs.

        Parameters:
            event:
                The completed bar event to feed into each indicator.
        """
        for indicator in self._indicators.values():
            indicator.update(event)

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Route an incoming event message to the appropriate handler method.

        Events that carry an `instrument` attribute are silently discarded if that
        instrument is not in this strategy's instrument set.
        This is necessary because two strategies on the same event bus must not trade
        the same instrument: they would receive each other's fills and order lifecycle
        events, causing conflicting state transitions.

        Parameters:
            event_message:
                Event message to process.
        """

        if (
            instrument := getattr(event_message, "instrument", None)
        ) is not None and instrument not in self._instruments:
            return

        match event_message:
            case NewBar():
                self._on_new_bar(event_message)
            case NewTrade():
                self._on_new_trade(event_message)
            case NewQuote():
                self._on_new_quote(event_message)
            case DataStreamRejected():
                self._on_data_stream_rejected(event_message)
            case OrderSubmitted():
                self._on_order_submitted(event_message)
            case OrderRejected():
                self._on_order_rejected(event_message)
            case OrderCancelled():
                self._on_order_cancelled(event_message)
            case CancellationRejected():
                self._on_cancellation_rejected(event_message)
            case Fill():
                self._on_fill(event_message)
            case OrderExpired():
                self._on_order_expired(event_message)
            case AccountStateReported():
                self._on_account_state_reported(event_message)
            case AccountStateRejected():
                self._on_account_state_rejected(event_message)

    def _on_new_bar(self, event: NewBar) -> None:
        """
        Handle a `NewBar` event by entering the bar context, updating the associated
        indicators and running the strategy logic implemented via `.on_bar`.

        Historical bars update indicators but do not trigger trading logic, which
        allows indicators to warm up without generating trades.
        The same holds for bars that arrive before the account state of their
        instrument, so that the strategy never trades on a position it does not know.

        Parameters:
            event:
                The completed bar event.
        """
        with self._instrument_context(event.instrument):
            self._update_indicators(event)
            if event.is_historical or event.instrument in self._awaiting_account_state:
                return
            self.on_bar(event)

    def _on_new_trade(self, event: NewTrade) -> None:
        """
        Handle a `NewTrade` event by entering the instrument context and running the
        strategy logic implemented via `.on_trade`.

        Historical trades and trades that arrive before the account state of their
        instrument do not trigger trading logic, as for bars.

        Parameters:
            event:
                The trade event.
        """
        with self._instrument_context(event.instrument):
            if event.is_historical or event.instrument in self._awaiting_account_state:
                return
            self.on_trade(event)

    def _on_new_quote(self, event: NewQuote) -> None:
        """
        Handle a `NewQuote` event by entering the instrument context and running the
        strategy logic implemented via `.on_quote`.

        Historical quotes and quotes that arrive before the account state of their
        instrument do not trigger trading logic, as for bars.

        Parameters:
            event:
                The quote event.
        """
        with self._instrument_context(event.instrument):
            if event.is_historical or event.instrument in self._awaiting_account_state:
                return
            self.on_quote(event)

    def _on_data_stream_rejected(self, event: DataStreamRejected) -> None:
        """
        Handle a `DataStreamRejected` event by deciding to shut down the system.

        A strategy cannot run without the market data it requested.

        Parameters:
            event:
                The rejection, with the reason given by the data provider.
        """
        self.emit(ShutdownDecided(reason=event.reason))

    def _on_order_submitted(self, event: OrderSubmitted) -> None:
        """
        Handle an `OrderSubmitted` event by promoting the order from `_pending_orders`
        to `_active_orders`.

        Parameters:
            event:
                The order submission confirmation from the broker.
        """
        self._active_orders[event.order_id] = self._pending_orders.pop(event.order_id)

    def _on_order_rejected(self, event: OrderRejected) -> None:
        """
        Handle an `OrderRejected` event by removing the order from `_pending_orders`.

        Parameters:
            event:
                The order rejection from the broker.
        """
        self._pending_orders.pop(event.order_id)

    def _on_order_cancelled(self, event: OrderCancelled) -> None:
        """
        Handle an `OrderCancelled` event by removing the order from
        `_pending_cancels` and `_active_orders`.

        Uses a defensive pop on `_pending_cancels` because a fill processed before this
        event may have already cleared the entry.

        Parameters:
            event:
                The cancellation confirmation from the broker.
        """
        self._pending_cancels.pop(event.order_id, None)
        self._active_orders.pop(event.order_id)

    def _on_cancellation_rejected(self, event: CancellationRejected) -> None:
        """
        Handle a `CancellationRejected` event by removing the cancellation request from
        `_pending_cancels`.

        Uses a defensive pop (default `None`) because a fill or expiration may have
        already cleared the entry in `_pending_cancels` before this event was processed.

        Parameters:
            event:
                The cancellation rejection from the broker.
        """
        self._pending_cancels.pop(event.order_id, None)

    def _on_fill(self, event: Fill) -> None:
        """
        Handle a `Fill` event by updating position state and order tracking.

        Any in-flight cancellation request for the order is cleared, the order is
        removed from `_active_orders` if fully filled, and the position is updated or
        removed based on the post-fill state reported by the broker.

        Parameters:
            event:
                The fill confirmation from the broker.
        """
        self._pending_cancels.pop(event.order_id, None)

        if event.remaining_qty == 0:
            self._active_orders.pop(event.order_id)

        if event.signed_position_size == 0:
            self._positions.pop(event.instrument)

        else:
            self._positions[event.instrument] = event

    def _on_order_expired(self, event: OrderExpired) -> None:
        """
        Handle an `OrderExpired` event by removing the order from `_active_orders`.

        Defensively pops from `_pending_cancels` because a cancellation request may
        have been in flight when the order expired.

        Parameters:
            event:
                The order expiration notification from the broker.
        """
        self._active_orders.pop(event.order_id)
        self._pending_cancels.pop(event.order_id, None)

    def _on_account_state_reported(self, event: AccountStateReported) -> None:
        """
        Handle an `AccountStateReported` event by taking over the position and the live
        orders the broker reports.

        Parameters:
            event:
                The account state reported by the broker.
        """
        if event.signed_position_size == 0:
            self._positions.pop(event.instrument, None)
        else:
            self._positions[event.instrument] = event
        for order_request in event.live_orders:
            self._active_orders[order_request.order_id] = order_request
        self._awaiting_account_state.discard(event.instrument)

    def _on_account_state_rejected(self, event: AccountStateRejected) -> None:
        """
        Handle an `AccountStateRejected` event by deciding to shut down the system.

        A strategy cannot trade an instrument without knowing the account state in it.

        Parameters:
            event:
                The rejection, with the reason given by the broker.
        """
        self.emit(ShutdownDecided(reason=event.reason))
