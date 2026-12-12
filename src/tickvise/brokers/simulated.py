"""
Simulated broker connector for backtesting.

In backtesting, there is no external broker API to submit orders to and receive fills
from.
The `SimulatedBrokerConnector` fills this role by evaluating resting orders against
incoming bar data and emitting (approximately) the same order lifecycle events that a
live broker connector would produce.
"""

from typing import NamedTuple
from uuid import uuid4

from ..core.events import (
    EventMessageBase,
    NewBar,
    OrderRequest,
    CancellationRequest,
    OrderSubmitted,
    OrderCancelled,
    Fill,
    CostReport,
)
from ..core.instruments import InstrumentBase
from ..core.types import FillId, OrderId, Quantity, SignedPositionSize, TradeSide
from ..core.encodings import EncodedMonetaryAmount, EncodedPrice
from ..core.eventbus import EventBus
from .base import BrokerConnectorBase
from .commissions import CommissionModel


class BacktestEventBus(EventBus):
    """
    Event bus subclass that implements two-phase `NewBar` delivery for backtesting.

    In live trading, orders get executed as the current period for the observed bar
    aggregation period unfolds.
    Because of this, a `NewBar` event message for that bar will be received only after
    the fills that happened during this bar have been received.

    Backtesting and live trading are treated the same wrt. the way strategy
    implementations work, as they simply receive the new bar of market data and do what
    they have to do in terms of sending or cancelling orders with the broker.
    The difference lies within the simulated broker connection.
    Since we need to evaluate resting orders against the same `NewBar` event before
    strategies see it, we need a mechanism that allows the simulated broker component to
    first process the received market data and only then (after fills have been
    propagated) the strategy (and other interested components) should see the new bar.

    `NewBar` events are first delivered to broker connectors (to evaluate fills against
    the bar), then to all remaining subscribers (e.g., strategies, recorders, etc.)
    after the system has fully drained.

    All non-`NewBar` events are delivered normally via the parent class's non-phased
    delivery mechanism.
    """

    def publish(self, event_message: EventMessageBase) -> None:
        """
        Override the parent's `publish` to implement two-phase `NewBar` delivery.

        Warning:
            A `NewBar` must not be published from inside a subscriber's `_on_event`.
            The idle waits would count the event message being processed as in flight
            until `_on_event` returns, causing a deadlock.

        Warning:
            An order submitted in reaction to a fill during Phase 1 will not be
            evaluated against the same bar.
            In live trading, such an order would be live for the remainder of the bar
            and could be filled within it.
            Our bar-based simulation architecture cannot model this since the intra-bar
            price sequence is unknown.
            These kinds of strategies would need to be tested on sub-bar market data.

        Warning:
            The Phase 2 drain ensures that orders submitted by strategies in response
            to the bar are resting at the broker before the next bar arrives in the
            next Phase 1.
            This is the closest approximation to live trading given bar-level
            granularity, but may be optimistic for orders intended to fill at the open,
            where real-world calculation and submission latency could cause the
            strategy to miss the opening price.

        Parameters:
            event_message:
                Event message instance to deliver.
        """
        # Regular delivery for all non-`NewBar` event messages
        if not isinstance(event_message, NewBar):
            super().publish(event_message)
            return

        subscribers = self._subscribers_by_event_type.get(type(event_message), ())

        # Phase 1: broker connectors evaluate fills against the bar.
        self._deliver(
            event_message,
            tuple(s for s in subscribers if isinstance(s, BrokerConnectorBase)),
        )
        self.wait_until_idle_or_shutdown()

        # Phase 2: strategies and recorders see the bar with fills already applied.
        self._deliver(
            event_message,
            tuple(s for s in subscribers if not isinstance(s, BrokerConnectorBase)),
        )

        # Drain orders strategies submit in response to this bar so they are resting at
        # the broker before the next bar arrives in Phase 1.
        self.wait_until_idle_or_shutdown()


class Position(NamedTuple):
    """
    A value type that represents a non-flat position.

    The cost basis follows weighted average accounting: each fill's price is weighted
    by its quantity to produce a single blended entry price for the position.
    The alternative would have been to use FIFO (first-in-first-out) accounting, where
    each unit retains its original entry price and partial exits close the oldest units
    first.
    Weighted average was chosen because it requires only a single value instead of a
    queue of individual lots, it matches how most brokers report cost basis,
    and it is sufficient for strategies that only need to know the aggregate position's
    breakeven price rather than the profitability of individual lots (which might be
    important for strategies that work with partial exits).

    Implementation Note:
        A flat position (no position held) is represented by the absence of an entry,
        not by a position with a size of 0 in the parts of the system concerned with
        positions.

        Strategies that require lot-level accounting (e.g., for selective partial exits
        or FIFO-based PnL attribution) can build their own lot tracking from the
        individual
        [`Fill`](../core/events.md#tickvise.core.events.Fill)
        events they receive.

        However, lot-level state is not restored on reconnect in our system:
        While broker APIs may offer recent fill history, this history is usually
        limited in time range and cannot reliably cover positions held across days or
        weeks.
        Rather than providing lot-level state that is silently incomplete, the system
        restores only the aggregate position, which is always correct and complete.
        Strategies that rely on lot-level tracking should persist and restore
        that state independently, taking into account that this makes the system more
        fragile.
    """

    size: SignedPositionSize
    cost_basis: EncodedPrice


def position_after_fill(
    position: Position | None,
    signed_qty: SignedPositionSize,
    fill_price: EncodedPrice,
) -> Position | None:
    """
    Return the position after a fill, using weighted average cost basis accounting, or
    `None` if the fill flattens the position.

    Four cases exist:
    (1) Flattens (new size is zero): returns `None`.
    (2) Opens or flips through flat (was flat, or the fill crosses zero): cost basis is
    the fill price.
    (3) Adds to the position (fill in the same direction): cost basis is the weighted
    average of the existing position and the fill.
    (4) Reduces the position (fill in the opposite direction, without crossing zero):
    cost basis is unchanged.

    Parameters:
        position:
            Position before the fill, or `None` if flat.
        signed_qty:
            Signed fill quantity (positive for buy, negative for sell).
        fill_price:
            Execution price.
    """
    size = position.size if position is not None else 0
    new_size = SignedPositionSize(size + signed_qty)

    if new_size == 0:
        return None

    if position is None or size * new_size < 0:
        return Position(new_size, fill_price)

    if size * signed_qty > 0:
        return Position(
            new_size,
            EncodedPrice(
                (size * position.cost_basis + signed_qty * fill_price) // new_size
            ),
        )

    return position


class SimulatedBrokerConnector(BrokerConnectorBase):
    """
    Broker connector that simulates order execution against bar data for backtesting.

    Resting orders are evaluated against each incoming `NewBar` event. Position state
    is tracked internally using weighted average cost basis accounting.

    Warning:
        All fills are modeled as complete.
        Partial fills are not simulated.
        Orders are treated as GTC (good-till-cancelled) with no expiration.
        Limit fills use strict inequality against the bar's extreme: an order whose
        limit price is merely touched but not penetrated is not filled.

    Parameters:
        event_bus:
            Must be a `BacktestEventBus` instance to ensure two-phase `NewBar` delivery.
    """

    SUBSCRIBE_TO = BrokerConnectorBase.SUBSCRIBE_TO + (NewBar,)
    """
    Extends the parent's subscriptions with `NewBar` so that resting orders can be
    evaluated against incoming bar data.
    """

    def __init__(
        self,
        event_bus: BacktestEventBus,
        commission_model: CommissionModel | None = None,
    ) -> None:
        """
        Initialize the simulated broker connector.

        Parameters:
            event_bus:
                Must be a `BacktestEventBus` instance; a `TypeError` is raised
                    otherwise.
            commission_model:
                Optional callable that computes the costs (commissions and fees) of a
                    fill, given the instrument, quantity, and fill price, as an amount
                    in the currency of the instrument.
                The costs are reported in a `CostReport` after the fill.
                Defaults to zero costs if not provided.
        """
        if not isinstance(event_bus, BacktestEventBus):
            raise TypeError(
                f"SimulatedBrokerConnector requires a BacktestEventBus instance, "
                f"got {type(event_bus).__name__}"
            )

        super().__init__(event_bus)

        # fmt: off
        self._commission_model = commission_model or (
            lambda inst, qty, price: EncodedMonetaryAmount(0)
        )
        self._working_orders:   dict[OrderId, OrderRequest]    = {}
        self._positions:        dict[InstrumentBase, Position] = {}
        # fmt: on

    def _connect(self) -> None:
        """No-op. There is no external broker to connect to."""
        pass

    def _disconnect(self) -> None:
        """No-op. There is no external broker to disconnect from."""
        pass

    def _emit_account_state(self) -> None:
        """
        No-op. A backtest starts with a clean slate: no existing positions and no
        working orders to restore.
        """
        pass

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Route incoming events to the appropriate handler.

        `NewBar` events are routed to `_on_bar` for fill evaluation.
        All other events are delegated to the parent's `_on_event` routing,
        which handles `OrderRequest` and `CancellationRequest`.

        Parameters:
            event_message:
                The incoming event message.
        """
        match event_message:
            case NewBar():
                self._on_bar(event_message)
            case _:
                super()._on_event(event_message)

    def _on_order_request(self, event_message: OrderRequest) -> None:
        """
        Implementation of `BrokerConnectorBase._on_order_request`.

        Accept an order request by storing it as a working order and emitting an
        `OrderSubmitted` event.

        Orders are treated as GTC (good-till-cancelled) with no expiration.

        Parameters:
            event_message:
                The order request to accept.
        """
        self._working_orders[event_message.order_id] = event_message
        self.emit(
            OrderSubmitted(
                instrument=event_message.instrument,
                order_id=event_message.order_id,
                source_request=event_message,
            )
        )

    def _on_cancellation_request(self, event_message: CancellationRequest) -> None:
        """
        Implementation of `BrokerConnectorBase._on_cancellation_request`.

        Cancel a working order and emit an `OrderCancelled` event.

        The order is hard-deleted from `_working_orders`.
        A `KeyError` here means the strategy tried to cancel an order that does not
        exist (already filled or never submitted), which is a bug in the strategy.
        Two-phase bar delivery guarantees that the strategy has seen all fills before
        it can issue a cancel, so this should never happen with a correctly implemented
        strategy.

        Parameters:
            event_message:
                The cancellation request to process.
        """
        del self._working_orders[event_message.order_id]
        self.emit(
            OrderCancelled(
                instrument=event_message.instrument,
                order_id=event_message.order_id,
            )
        )

    def _on_bar(self, bar: NewBar) -> None:
        """
        Evaluate all resting orders for the bar's instrument against the bar's OHLC
        data.

        Stop-limit orders are checked for stop trigger first.
        If triggered, the stop component is removed and the order becomes a plain limit
        order that may fill immediately or rest for the next bar.
        Plain limit orders are evaluated for fill directly.

        Parameters:
            bar:
                The new bar to evaluate resting orders against.
        """
        for order in list(self._working_orders.values()):
            if order.instrument != bar.instrument:
                continue
            if order.stop_price is not None:
                self._try_trigger_stop(order, bar)
            else:
                self._try_fill_limit(order, bar)

    def _try_fill_limit(self, order: OrderRequest, bar: NewBar) -> None:
        """
        Attempt to fill a limit order against the bar.

        A buy limit fills when the bar's low is strictly below the limit price.
        A sell limit fills when the bar's high is strictly above the limit price.
        Strict inequality is used conservatively: a limit price that is merely touched
        but not penetrated does not fill.

        The fill price is the better of the limit price and the bar's open.
        This handles the gap-through case where the market opens beyond the limit and
        the order would have filled at the (better) opening price.

        Parameters:
            order:
                The limit order to evaluate.
            bar:
                The bar to evaluate the order against.
        """
        if order.trade_side is TradeSide.BUY and bar.low < order.limit_price:
            self._fill(order=order, fill_price=min(order.limit_price, bar.open))
        elif order.trade_side is TradeSide.SELL and bar.high > order.limit_price:
            self._fill(order=order, fill_price=max(order.limit_price, bar.open))

    def _try_trigger_stop(self, order: OrderRequest, bar: NewBar) -> None:
        """
        Check whether a stop-limit order's stop component triggers against the bar,
        and if so, handle the resulting limit order.

        A buy stop triggers when the bar's high reaches or exceeds the stop price.
        A sell stop triggers when the bar's low reaches or drops below the stop price.

        Once triggered, the stop component is removed and the order becomes a plain
        limit order stored in `_working_orders`.
        Whether this limit order fills immediately depends on the relationship between
        the limit price and the stop price:

        A stop-limit order's limit price either serves as slippage protection beyond
        the stop level or fishes for a pullback after the breakout.

        Slippage protection orders fill at the worse of the stop price and the bar's
        open, which accounts for gap-through without being pessimistic.
        If the gap is large enough to open past the limit price, the order rests as a
        plain limit and is evaluated on the next bar by `_try_fill_limit`.

        Pullback orders are deferred to the next bar since bar data cannot confirm
        the retracement occurred after the stop triggered.

        Parameters:
            order:
                The stop-limit order to evaluate.
            bar:
                The bar to evaluate the order against.
        """
        assert order.stop_price is not None

        stop_triggered = (
            order.trade_side is TradeSide.BUY and bar.high >= order.stop_price
        ) or (order.trade_side is TradeSide.SELL and bar.low <= order.stop_price)

        if not stop_triggered:
            return

        limit_order = OrderRequest(
            instrument=order.instrument,
            order_id=order.order_id,
            trade_side=order.trade_side,
            qty=order.qty,
            limit_price=order.limit_price,
            stop_price=None,
        )
        self._working_orders[order.order_id] = limit_order

        if order.trade_side is TradeSide.BUY and order.limit_price >= order.stop_price:
            fill_price = max(order.stop_price, bar.open)
            if fill_price <= order.limit_price:
                self._fill(order=limit_order, fill_price=fill_price)

        elif (
            order.trade_side is TradeSide.SELL and order.limit_price <= order.stop_price
        ):
            fill_price = min(order.stop_price, bar.open)
            if fill_price >= order.limit_price:
                self._fill(order=limit_order, fill_price=fill_price)

    def _fill(self, order: OrderRequest, fill_price: EncodedPrice) -> None:
        """
        Execute a complete fill for the given order at the given price.

        The costs of the fill are computed via the injected commission model and
        reported in a `CostReport` right after the `Fill`.

        Parameters:
            order:
                The order being filled.
            fill_price:
                The execution price.
        """
        signed_fill_qty = SignedPositionSize(
            order.qty if order.trade_side is TradeSide.BUY else -order.qty
        )

        fill_id = FillId(uuid4())
        cost = self._commission_model(order.instrument, order.qty, fill_price)

        del self._working_orders[order.order_id]

        held = position_after_fill(
            self._positions.get(order.instrument), signed_fill_qty, fill_price
        )

        self.emit(
            Fill(
                instrument=order.instrument,
                order_id=order.order_id,
                fill_id=fill_id,
                trade_side=order.trade_side,
                filled_qty=order.qty,
                remaining_qty=Quantity(0),
                fill_price=fill_price,
                signed_position_size=(
                    held.size if held is not None else SignedPositionSize(0)
                ),
                position_cost_basis=held.cost_basis if held is not None else None,
            )
        )
        self.emit(
            CostReport(
                instrument=order.instrument,
                order_id=order.order_id,
                fill_id=fill_id,
                cost=cost,
            )
        )

        if held is None:
            self._positions.pop(order.instrument)
        else:
            self._positions[order.instrument] = held
