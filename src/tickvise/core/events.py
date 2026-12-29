"""
Event message definitions for the trading system.
"""

from dataclasses import dataclass, field
from time import time_ns

from .instruments import InstrumentBase
from .types import (
    Reason,
    Quantity,
    SignedPositionSize,
    BarInterval,
    DataSource,
    Volume,
    OrderId,
    FillId,
    BrokerFillId,
    TradeSide,
    TradeSize,
    BidSize,
    AskSize,
    AggressorSide,
    Exchange,
)
from .encodings import EncodedTimestamp, EncodedPrice, EncodedMonetaryAmount


@dataclass(frozen=True, kw_only=True)
class EventMessageBase:
    """
    Base class for all event messages.
    """

    timestamp: EncodedTimestamp = field(
        default_factory=lambda: EncodedTimestamp(time_ns())
    )
    """
    Wall-clock time at which the event message was created.
    """


@dataclass(frozen=True, kw_only=True)
class InstrumentRelated:
    """
    Mixin for event messages about a specific instrument.

    Use alongside `EventMessageBase`.
    """

    instrument: InstrumentBase


@dataclass(frozen=True, kw_only=True)
class OrderRelated:
    """
    Mixin for event messages about a specific order.

    The order is identified by its system-internal order ID (not the broker's); use
    alongside `EventMessageBase`.
    """

    order_id: OrderId


@dataclass(frozen=True, kw_only=True)
class NewBar(EventMessageBase, InstrumentRelated):
    """
    A new price bar has completed.
    """

    # fmt: off
    period_start:   EncodedTimestamp
    """
    Start of the bar's aggregation period.
    """
    bar_interval:   BarInterval

    open:           EncodedPrice
    high:           EncodedPrice
    low:            EncodedPrice
    close:          EncodedPrice
    volume:         Volume

    data_source:    DataSource

    is_historical:  bool = False
    """
    `True` for bars that completed before the system went live (e.g., history for
    warming up indicators), which must not be traded on; bars replayed in backtests
    stand in for live bars and are not marked as historical.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class NewTrade(EventMessageBase, InstrumentRelated):
    """
    A trade has happened at a trading venue.

    An incoming order that trades against several price levels results in one trade
    per price level.
    """

    # fmt: off
    exchange_time:         EncodedTimestamp
    """
    Time of the trade as reported by the trading venue.
    """
    provider_receipt_time: EncodedTimestamp | None = None
    """
    Time the data provider received the trade from the trading venue.

    `None` if the source doesn't report it.
    """

    price:                 EncodedPrice
    size:                  TradeSize
    aggressor_side:        AggressorSide | None = None
    """
    Side of the liquidity-taking order; `None` if the source doesn't report it (e.g.,
    for auction or off-exchange trades).
    """
    venue:                 Exchange | None = None
    """
    Venue where the trade happened; `None` if the source doesn't report it (e.g.,
    anonymized consolidated feeds).
    """

    data_source:           DataSource

    is_historical:         bool = False
    """
    Same meaning as for [`NewBar`](events.md#tickvise.core.events.NewBar).
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class NewQuote(EventMessageBase, InstrumentRelated):
    """
    The top of the book at the end of an exchange event.

    An exchange event is everything the trading venue reports as the result of one
    action that can be taken at the exchange (e.g., an incoming order that trades
    against several price levels is one exchange event and results in several reported
    trades and top of book changes).
    A `NewQuote` event signals that an exchange event changed the price or size of the
    best bid or ask, and it follows the event's trades.
    Each quote carries the complete top of the book (both sides), even if only one side
    has changed in price or size.
    """

    # fmt: off
    exchange_time:         EncodedTimestamp
    """
    Time of the change as reported by the trading venue.
    """
    provider_receipt_time: EncodedTimestamp | None = None
    """
    Time the data provider received the change from the trading venue.

    `None` if the source doesn't report it.
    """

    bid_price:             EncodedPrice | None
    """
    Price of the best bid; `None` if the bid side is empty.
    """
    bid_size:              BidSize | None
    """
    Size of the best bid; `None` if the bid side is empty.
    """
    bid_venue:             Exchange | None = None
    """
    Venue of the best bid; `None` if the source doesn't report it (e.g., anonymized
    consolidated feeds) or the bid side is empty.
    """

    ask_price:             EncodedPrice | None
    """
    Price of the best ask; `None` if the ask side is empty.
    """
    ask_size:              AskSize | None
    """
    Size of the best ask; `None` if the ask side is empty.
    """
    ask_venue:             Exchange | None = None
    """
    Venue of the best ask; `None` if the source doesn't report it (e.g., anonymized
    consolidated feeds) or the ask side is empty.
    """

    data_source:           DataSource

    is_historical:         bool = False
    """
    Same meaning as for [`NewBar`](events.md#tickvise.core.events.NewBar).
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class OrderRequest(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    The trading system requests to submit an order.

    Only limit and stop-limit orders are supported.
    Market orders and plain stop orders must be expressed as their limit
    counterparts with marketable limit prices.

    Orders stay live until filled or cancelled, or until the broker or exchange ends
    them (e.g., at the expiry of the contract), which is reported as `OrderExpired`.

    The order ID is not auto-generated at event creation but must be generated by
    the caller.
    This allows the caller to keep track of submitted orders via their order ID.

    Implementation Note:
        More complex order types should be approximated within the strategy logic
        via cancel-and-resubmit mechanisms.
    """

    # fmt: off
    trade_side:     TradeSide
    qty:            Quantity

    limit_price:    EncodedPrice
    stop_price:     EncodedPrice | None = None
    """
    If set, the order is a stop-limit order that activates once the market reaches
    this price; otherwise it is a limit order.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class CancellationRequest(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    The trading system requests to cancel an order.

    Implementation Note:
        Order modification is not supported.
        To modify an order, cancel the existing order and submit a new
        [`OrderRequest`](events.md#tickvise.core.events.OrderRequest).
        This significantly reduces the surface area and complexity of the system.
    """

    pass


@dataclass(frozen=True, kw_only=True)
class AccountStateRequest(EventMessageBase, InstrumentRelated):
    """
    The trading system requests the account state for an instrument.

    The account state is the position and the live orders in the instrument.
    """

    pass


@dataclass(frozen=True, kw_only=True)
class DataStreamRequest(EventMessageBase, InstrumentRelated):
    """
    The trading system requests a market data stream for an instrument.
    """

    # fmt: off
    data_type:      type[NewBar | NewTrade | NewQuote]
    """
    Type of the market data events to stream.
    """
    bar_interval:   BarInterval | None = None
    """
    Interval of the bars; required for bars, `None` otherwise.
    """
    history_start:  EncodedTimestamp | None = None
    """
    If set, the datafeed first streams historical market data from this time onward,
    then continues seamlessly with live market data; otherwise it streams live market
    data only.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class StopDataStreamRequest(EventMessageBase, InstrumentRelated):
    """
    The trading system requests to stop a market data stream for an instrument.
    """

    # fmt: off
    data_type:      type[NewBar | NewTrade | NewQuote]
    """
    Type of the market data events to stop streaming.
    """
    bar_interval:   BarInterval | None = None
    """
    Interval of the bars; required for bars, `None` otherwise.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class DataStreamRejected(EventMessageBase, InstrumentRelated):
    """
    A data stream request has been rejected by the market data source.
    """

    # fmt: off
    source_request: DataStreamRequest
    """
    The data stream request that was rejected.
    """
    reason:         Reason
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class OrderSubmitted(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    An order has been accepted by the broker and is now live on the market.
    """

    source_request: OrderRequest
    """
    The order request that was accepted.
    """


@dataclass(frozen=True, kw_only=True)
class OrderRejected(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    An order has been rejected by the broker.
    """

    # fmt: off
    source_request: OrderRequest
    """
    The order request that was rejected.
    """
    reason:         Reason
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class OrderCancelled(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    An order has been cancelled by the broker and is no longer live on the market.
    """

    pass


@dataclass(frozen=True, kw_only=True)
class CancellationRejected(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    A cancellation request has been rejected by the broker.

    The order should still be assumed to be live on the market.
    """

    reason: Reason


@dataclass(frozen=True, kw_only=True)
class Fill(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    An order has been (partially or fully) filled.

    There is one fill per execution the broker reports, so an order can produce several
    fills. Each carries the position after its execution (`signed_position_size` and
    `position_cost_basis`), as determined by the broker connector from the broker's
    execution reports.
    """

    # fmt: off
    fill_id:                FillId
    """
    System-internal ID of the fill, which cost reports refer to.
    """
    broker_fill_id:         BrokerFillId | None = None
    """
    The broker's own ID of the fill, or `None` if it reports none.
    """
    exchange_time:          EncodedTimestamp
    """
    Time of the execution as reported by the trading venue.
    """
    trade_side:             TradeSide
    filled_qty:             Quantity
    remaining_qty:          Quantity
    """
    Quantity of the order still unfilled; zero once the order is fully filled.
    """
    fill_price:             EncodedPrice

    signed_position_size:   SignedPositionSize
    """
    Position size after this fill.
    """
    position_cost_basis:    EncodedPrice | None = None
    """
    Cost basis of the position after this fill; `None` while the position is flat.

    The cost basis is the weighted average fill price of the position; fill prices
    enter it without costs, which are reported separately in cost reports, but a cost
    basis carried over from an `AccountStateReported` may include costs.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class CostReport(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    The costs (commissions and fees) charged for a fill have been reported.

    Every fill gets exactly one cost report, after the fill, even if no costs were
    charged (with a cost of zero).

    Costs are a separate event message because brokers may report them after the
    execution; fills are therefore never held back until their costs are known.
    """

    # fmt: off
    fill_id:    FillId
    """
    System-internal ID of the fill whose costs are reported.
    """
    cost:       EncodedMonetaryAmount
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class OrderExpired(EventMessageBase, InstrumentRelated, OrderRelated):
    """
    An order has expired and is no longer live on the market.
    """

    pass


@dataclass(frozen=True, kw_only=True)
class AccountStateReported(EventMessageBase, InstrumentRelated):
    """
    The broker has reported the account state for an instrument.

    It is a snapshot of the position and the live orders.
    It represents no execution and therefore gets no associated cost report.
    The costs of the executions that built the position were charged when those
    executions happened and are unknown to the system.

    Implementation Note:
        Asking the broker for the account state allows the broker account to be the
        single source of truth (SSOT) for our trading system, which makes a system
        crash easier to recover from.
    """

    # fmt: off
    signed_position_size:   SignedPositionSize
    position_cost_basis:    EncodedPrice | None
    """
    Cost basis of the position as the broker reports it, which may include costs (as
    the average cost reported by Interactive Brokers does); `None` while the position
    is flat.
    """
    live_orders:            tuple[OrderRequest, ...]
    """
    Orders of the account that are live on the market in the instrument.
    """
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class AccountStateRejected(EventMessageBase, InstrumentRelated):
    """
    An account state request has been rejected by the broker.
    """

    # fmt: off
    source_request: AccountStateRequest
    """
    The account state request that was rejected.
    """
    reason:         Reason
    # fmt: on


@dataclass(frozen=True, kw_only=True)
class ShutdownDecided(EventMessageBase):
    """
    The system has decided to shut down.
    """

    reason: Reason
