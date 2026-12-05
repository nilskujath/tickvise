"""
Event message definitions for the trading system.

Contains the base event message class, inheritance mixins for instrument- and
order-related events, and the `DomainEvents` and `SystemEvents` namespace classes
that group all concrete event message types that are used for communications between
system components.

`DomainEvents` represent occurrences in the trading domain itself (e.g., market data,
orders, fills etc.), which exist independently of how the system is built.
`SystemEvents` represent what the system communicates about itself (e.g., the decision
to shut down, or indicator readings that a strategy publishes for charting and analysis
purposes etc.).
"""

from dataclasses import dataclass, field
from time import time_ns


from .instruments import InstrumentBase
from .types import (
    EncodedTimestamp,
    Reason,
    EncodedPrice,
    Quantity,
    SignedPositionSize,
    BarInterval,
    DataSource,
    Volume,
    IndicatorName,
    IndicatorReading,
    OrderId,
    FillId,
    BrokerFillId,
    EncodedMonetaryAmount,
    TradeSide,
)


def wall_clock_time() -> EncodedTimestamp:
    """
    Current wall-clock time, used as the default `timestamp` of event messages.
    """
    return EncodedTimestamp(time_ns())


@dataclass(frozen=True, kw_only=True)
class EventMessageBase:
    """
    Base class for all event messages.

    Each event message carries two timestamps with fixed meanings: `timestamp`, the
    wall-clock time of its creation, and `data_time`, the bar time frontier at its
    publication.

    Parameters:
        timestamp:
            Wall-clock time of event creation.
        data_time:
            Latest bar close the event bus had seen when it published the event (for a
                [`NewBar`](events.md#tickvise.domain.events.DomainEvents.NewBar), its
                own close); set by the event bus, `None` before the first bar.
            Not yet set by the event bus, so currently always `None`.
    """

    timestamp: EncodedTimestamp = field(default_factory=wall_clock_time)
    data_time: EncodedTimestamp | None = field(default=None, compare=False)


@dataclass(frozen=True, kw_only=True)
class InstrumentRelated:
    """
    Mixin for event messages associated with a specific instrument.

    Should only be used alongside
    [`EventMessageBase`](events.md#tickvise.domain.events.EventMessageBase) via multiple
    inheritance.

    Parameters:
        instrument:
            The specific instrument this event relates to.
    """

    instrument: InstrumentBase


@dataclass(frozen=True, kw_only=True)
class OrderRelated:
    """
    Mixin for event messages associated with a specific order via its order ID.

    Should only be used alongside
    [`EventMessageBase`](events.md#tickvise.domain.events.EventMessageBase) via multiple
    inheritance.

    Parameters:
        order_id:
            Unique system-internal identifier of the order this event relates to.
    """

    order_id: OrderId


class DomainEvents:
    """
    Namespace class for domain-related event messages.
    """

    @dataclass(frozen=True, kw_only=True)
    class NewBar(EventMessageBase, InstrumentRelated):
        """
        Event message indicating that a new price bar has completed for the given
        instrument and bar aggregation interval.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            period_start:
                Timestamp marking the beginning of the bar's aggregation period.
            bar_interval:
                Time unit and multiplier defining the bar's aggregation period.
            open:
                Opening price of the bar.
            high:
                Highest price during the bar.
            low:
                Lowest price during the bar.
            close:
                Closing price of the bar.
            volume:
                Number of contracts or shares traded during the bar.
            data_source:
                Origin of the market data (e.g., information about datafeed provider
                    and exchange).
            is_historical:
                If `True`, this indicates that the bar completed before the system went
                    live (e.g., fetched from a historical datafeed on startup to
                    provide indicators with history to properly warm up) and should not
                    be traded on (see
                    [`StrategyBase`](../strategies/base.md#tickvise.strategies.base.StrategyBase):
                    indicators are updated, but trading logic is not triggered).
                Bars replayed in backtests stand in for live bars and must be set to
                    `False`.
                Defaults to `False`.

        Example:
            Where `mnq` is an
            [`Instrument.Future`](instruments.md#tickvise.domain.instruments.Instrument.Future):

            ```python
            DomainEvents.NewBar(
                instrument=mnq,
                period_start=TIMESTAMP_ENCODING.encode(
                    Timestamp(datetime(2024, 11, 4, 14, 30, tzinfo=timezone.utc))
                ),
                bar_interval=BarInterval(TimeUnit.MINUTE),
                open=PRICE_ENCODING.encode(Price(20000.25)),
                high=PRICE_ENCODING.encode(Price(20004.50)),
                low=PRICE_ENCODING.encode(Price(19998.75)),
                close=PRICE_ENCODING.encode(Price(20003.00)),
                volume=Volume(1_250),
                data_source=DataSource("Databento"),
            )
            ```
        """

        # fmt: off
        period_start:   EncodedTimestamp
        bar_interval:   BarInterval

        open:           EncodedPrice
        high:           EncodedPrice
        low:            EncodedPrice
        close:          EncodedPrice
        volume:         Volume

        data_source:    DataSource

        is_historical:  bool = False
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class OrderRequest(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that the trading system requests to submit an order
        for the given instrument.

        Only limit and stop-limit orders are supported.
        Market orders and plain stop orders must be expressed as their limit
        counterparts with marketable limit prices.

        A limit order is created when only `limit_price` is set.
        A stop-limit order is created when both `limit_price` and `stop_price` are set.

        The order ID is not auto-generated at event creation but must be generated by
        the caller.
        This allows the caller to keep track of submitted orders via their order ID.

        Implementation Note:
            More complex order types should be approximated within the strategy logic
            via cancel-and-resubmit mechanisms.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.
            trade_side:
                Direction of the order (buy or sell).
            qty:
                Number of contracts or shares to trade.
            limit_price:
                Limit price for the order.
            stop_price:
                If set, the order becomes a stop-limit order that activates at this
                    price.
                If not set, the order becomes a limit order.

        Example:
            Where `mnq` is an
            [`Instrument.Future`](instruments.md#tickvise.domain.instruments.Instrument.Future):

            ```python
            DomainEvents.OrderRequest(
                instrument=mnq,
                order_id=OrderId(uuid4()),
                trade_side=TradeSide.BUY,
                qty=Quantity(2),
                limit_price=PRICE_ENCODING.encode(Price(19990.00)),
            )
            ```
        """

        # fmt: off
        trade_side:     TradeSide
        qty:            Quantity

        limit_price:    EncodedPrice
        stop_price:     EncodedPrice | None = None
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class CancellationRequest(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that the trading system requests to cancel a
        previously submitted order.

        Implementation Note:
            Order modification is not supported.
            To modify an order, cancel the existing order and submit a new
            [`OrderRequest`](events.md#tickvise.domain.events.DomainEvents.OrderRequest).
            This significantly reduces the surface area and complexity of the system.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.

        Example:
            Where `request` is the order request of the order to cancel:

            ```python
            DomainEvents.CancellationRequest(
                instrument=request.instrument,
                order_id=request.order_id,
            )
            ```
        """

        pass

    @dataclass(frozen=True, kw_only=True)
    class OrderSubmitted(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that an order has been accepted by the broker and is
        now live on the market.

        The `synthetic` field is used to indicate whether the event is synthetic (if
        `True`) or not (if `False`).
        A synthetic `OrderSubmitted` event is emitted by a broker connector component
        on (re-)connect to communicate to the system the working orders that already
        exist for the account (it does not represent an acceptance of an order request
        submitted during this run).

        Implementation Note:
            The mechanism of emitting synthetic events to inform the system of existing
            account state on (re-)connect allows the broker account to be the single
            source of truth (SSOT) for our trading system, which makes a system crash
            easier to recover from.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.
            source_request:
                The original
                    [`OrderRequest`](events.md#tickvise.domain.events.DomainEvents.OrderRequest)
                    that led to this submission.
            synthetic:
                If `True`, this event was emitted on (re-)connect to restore the
                    system's view of working orders already present at the broker.

        Example:
            Where `request` is the accepted order request:

            ```python
            DomainEvents.OrderSubmitted(
                instrument=request.instrument,
                order_id=request.order_id,
                source_request=request,
            )
            ```
        """

        # fmt: off
        source_request: "DomainEvents.OrderRequest"
        synthetic:      bool = False
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class OrderRejected(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that an order has been rejected by the broker.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.
            source_request:
                The original
                    [`OrderRequest`](events.md#tickvise.domain.events.DomainEvents.OrderRequest)
                    that was rejected.
            reason:
                Broker-provided explanation for the rejection.

        Example:
            Where `request` is the rejected order request:

            ```python
            DomainEvents.OrderRejected(
                instrument=request.instrument,
                order_id=request.order_id,
                source_request=request,
                reason=Reason("insufficient margin"),
            )
            ```
        """

        # fmt: off
        source_request: "DomainEvents.OrderRequest"
        reason:         Reason
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class OrderCancelled(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that an order has been cancelled successfully by the
        broker and is thus no longer live in the market.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.

        Example:
            Where `request` is the order request of the cancelled order:

            ```python
            DomainEvents.OrderCancelled(
                instrument=request.instrument,
                order_id=request.order_id,
            )
            ```
        """

        pass

    @dataclass(frozen=True, kw_only=True)
    class CancellationRejected(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that a cancellation request has been rejected by
        the broker.
        The order should still be assumed to be live on the market.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.
            reason:
                Broker-provided explanation for the rejection.

        Example:
            Where `request` is the order request of the order that stays live:

            ```python
            DomainEvents.CancellationRejected(
                instrument=request.instrument,
                order_id=request.order_id,
                reason=Reason("order already filled"),
            )
            ```
        """

        reason: Reason

    @dataclass(frozen=True, kw_only=True)
    class Fill(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that an order has been (partially or fully) filled.

        Each fill carries the post-fill position state (`signed_position_size` and
        `position_cost_basis`) as determined by the broker connector from the broker's
        execution reports. This eliminates the need for computing position sizes and
        cost bases in strategies.

        The `synthetic` field is used to indicate whether the event is synthetic (if
        `True`) or not (if `False`).
        A synthetic `Fill` event is emitted by a broker connector component on
        (re-)connect to communicate to the system the position state that already
        exists for the account (it does not represent an actual execution).

        Implementation Note:
            The mechanism of emitting synthetic events to inform the system of existing
            account state on (re-)connect allows the broker account to be the single
            source of truth (SSOT) for our trading system, which makes a system crash
            easier to recover from.

            The `position_cost_basis` of a fill is the weighted average fill price of
            the position, without costs, which are reported separately in cost reports.
            A synthetic fill carries the cost basis as the broker reports it, which may
            include costs (as the average cost reported by Interactive Brokers does).

            An order that fills at multiple price levels produces multiple `Fill`
            events, one per partial execution.
            Each carries the updated aggregate position state after that particular
            partial fill.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.
            fill_id:
                Unique system-internal identifier of this fill; the cost report of the
                    fill refers to it.
            broker_fill_id:
                Identifier of this fill assigned by the broker (e.g., the execution ID
                    of Interactive Brokers), or `None` if the broker reports none (e.g.,
                    for synthetic fills).
            trade_side:
                Direction of the fill (buy or sell).
            filled_qty:
                Number of contracts or shares filled in this execution.
            remaining_qty:
                Number of contracts or shares still outstanding on the order.
                Zero indicates the order is fully filled.
            fill_price:
                Price at which this fill was executed.
            synthetic:
                If `True`, this event was emitted on (re-)connect to restore the
                    system's view of positions already present at the broker.
            signed_position_size:
                Net position size after this fill, as reported by the broker.
            position_cost_basis:
                Weighted average fill price of the position after this fill, without
                    costs.
                `None` if the position is flat.

        Example:
            Where `request` is the order request to buy 2 contracts, filled in full
            from a flat position:

            ```python
            DomainEvents.Fill(
                instrument=request.instrument,
                order_id=request.order_id,
                fill_id=FillId(uuid4()),
                trade_side=request.trade_side,
                filled_qty=Quantity(2),
                remaining_qty=Quantity(0),
                fill_price=PRICE_ENCODING.encode(Price(19990.00)),
                signed_position_size=SignedPositionSize(2),
                position_cost_basis=PRICE_ENCODING.encode(Price(19990.00)),
            )
            ```
        """

        # fmt: off
        fill_id:                FillId
        broker_fill_id:         BrokerFillId | None = None
        trade_side:             TradeSide
        filled_qty:             Quantity
        remaining_qty:          Quantity
        fill_price:             EncodedPrice

        synthetic:              bool = False

        signed_position_size:   SignedPositionSize
        position_cost_basis:    EncodedPrice | None = None
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class CostReport(EventMessageBase, InstrumentRelated):
        """
        Event message reporting the costs (commissions and fees) charged for a fill.

        A broker connector emits exactly one cost report for every fill that is not
        synthetic, after the fill, even if no costs were charged (with a cost of zero).
        Synthetic fills get none, since they do not represent an actual execution.

        Implementation Note:
            Interactive Brokers reports the costs of an execution separately from the
            execution itself, and possibly later.
            A separate event message keeps fills from being held back until their costs
            are known.

            Brokers refer to fills by their own identifiers (e.g., the commission
            reports of Interactive Brokers refer to the execution ID), so the broker
            connector maps them to the system-internal fill ID.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            fill_id:
                Unique system-internal identifier of the fill the costs were charged
                    for.
            cost:
                Commissions and fees charged for the fill, in the currency of the
                    instrument.

        Example:
            Where `fill` is the fill the costs were charged for:

            ```python
            DomainEvents.CostReport(
                instrument=fill.instrument,
                fill_id=fill.fill_id,
                cost=MONETARY_AMOUNT_ENCODING.encode(MonetaryAmount(1.24)),
            )
            ```
        """

        # fmt: off
        fill_id:    FillId
        cost:       EncodedMonetaryAmount
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class OrderExpired(EventMessageBase, InstrumentRelated, OrderRelated):
        """
        Event message indicating that an order has expired and is no longer live
        on the market.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            order_id:
                Unique system-internal identifier of the order this event relates to.

        Example:
            Where `request` is the order request of the expired order:

            ```python
            DomainEvents.OrderExpired(
                instrument=request.instrument,
                order_id=request.order_id,
            )
            ```
        """

        pass


class SystemEvents:
    """
    Namespace class for system-level event messages.
    """

    @dataclass(frozen=True, kw_only=True)
    class ShutdownDecision(EventMessageBase):
        """
        Event message that represents the decision that the system should shut down.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            reason:
                Why the system is shutting down.

        Example:
            ```python
            SystemEvents.ShutdownDecision(
                reason=Reason("end of historical data (600 bars emitted)"),
            )
            ```
        """

        reason: Reason

    @dataclass(frozen=True, kw_only=True)
    class IndicatorUpdate(EventMessageBase, InstrumentRelated):
        """
        Event message carrying the indicator readings computed from a bar.

        Parameters:
            timestamp:
                Wall-clock time of event creation.
            data_time:
                Latest bar close the event bus had seen when it published the event.
            instrument:
                The specific instrument this event relates to.
            source_bar:
                The [`NewBar`](events.md#tickvise.domain.events.DomainEvents.NewBar)
                    event these readings were computed from.
            readings:
                Pairs of indicator name and its computed reading.
                A tuple instead of a `dict`, so that the event stays immutable
                    (`dict(readings)` gives a mapping for lookups).

        Example:
            Where `bar` is the bar the readings were computed from:

            ```python
            SystemEvents.IndicatorUpdate(
                instrument=bar.instrument,
                source_bar=bar,
                readings=(
                    (
                        IndicatorName("RSI (14, Close)"),
                        IndicatorReading(IndicatorValue(54.2), is_scaled=False),
                    ),
                ),
            )
            ```
        """

        source_bar: "DomainEvents.NewBar"
        readings: tuple[tuple[IndicatorName, IndicatorReading], ...]
