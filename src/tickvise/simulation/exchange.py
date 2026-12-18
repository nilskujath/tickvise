import bisect
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NewType

from ..core.encodings import TIMESTAMP_ENCODING, EncodedTimestamp
from ..core.eventbus import EventBus
from ..core.events import (
    CancellationRejected,
    CancellationRequest,
    EventMessageBase,
    NewBar,
    NewQuote,
    NewTrade,
    OrderCancelled,
    OrderRejected,
    OrderRequest,
    OrderSubmitted,
)
from ..core.types import OrderId, Quantity, Reason

Latency = NewType("Latency", int)
"""
Time an event takes to travel a path, in nanoseconds.
"""


class SimulatedExchange:
    """
    Simulates an exchange that matches our orders against a stream of historical data.

    Stop-limit orders are held by the exchange and become limit orders once a trade
    reaches their stop price.
    Some exchanges do not take stop orders, which backtests should be mindful of.

    Orders are identified by the trading system's internal order ID to reduce handoff
    complexity.
    """

    # fmt: off
    MARKET_DATA_LATENCY:            Latency = Latency(0)
    """
    Latency of market data from the exchange to our datafeed connector.
    """
    TICKVISE_TO_BROKER_LATENCY:     Latency = Latency(0)
    """
    Latency of a request from TickVise to the broker.

    Includes the processing time of TickVise, since the clock stands still while it
    reacts.
    """
    BROKER_TO_EXCHANGE_LATENCY:     Latency = Latency(0)
    """
    Latency of a request from the broker to the exchange.
    """
    EXCHANGE_TO_BROKER_LATENCY:     Latency = Latency(0)
    """
    Latency of a report from the exchange to the broker.
    """
    BROKER_TO_TICKVISE_LATENCY:     Latency = Latency(0)
    """
    Latency of a report from the broker to our broker connector.
    """
    # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class _OwnStopOrder:
        """
        A stop-limit order waiting for a trade to reach its stop price.
        """

        # fmt: off
        request:    OrderRequest
        """
        Original order request message holding the order request's details.
        """
        live_since: EncodedTimestamp
        """
        Time the order went live in the stop book.
        """
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class _OwnLimitOrder:
        """
        A limit order in the order book.

        Triggered stop-limit orders are treated as limit orders.
        """

        # fmt: off
        request:        OrderRequest
        """
        Original order request message holding the order request's details.
        """
        live_since:     EncodedTimestamp
        """
        Time the order went live in the order book.

        For a triggered stop-limit order, this is the time of the triggering trade.
        """
        remaining_qty:  Quantity
        """
        Quantity not yet filled.
        """
        # fmt: on

    @dataclass(frozen=True, kw_only=True)
    class _EventInTransit:
        """
        An event together with its latency-delayed arrival time at its destination.
        """

        # fmt: off
        event:          EventMessageBase
        """
        Event to deliver.
        """
        arrival_time:   EncodedTimestamp
        """
        Exchange time at which the event will reach its destination.

        This is the time the event was sent plus the latency delay of its path.
        """
        # fmt: on

    def __init__(
        self, feed: Iterator[NewTrade | NewQuote | NewBar], event_bus: EventBus
    ) -> None:
        self._feed: Iterator[NewTrade | NewQuote | NewBar] = feed
        """
        Historical market data in the order it happened at the exchange.
        """
        self._event_bus: EventBus = event_bus
        """
        Event bus of the system components.

        The exchange waits until it is idle after each step.
        """

        self._own_stop_orders: dict[OrderId, SimulatedExchange._OwnStopOrder] = {}
        """
        Our stop-limit orders in the stop book, by order ID.
        """
        self._own_limit_orders: dict[OrderId, SimulatedExchange._OwnLimitOrder] = {}
        """
        Our limit orders in the order book, by order ID.

        Includes triggered stop-limit orders.
        """

        self._now: EncodedTimestamp = EncodedTimestamp(0)
        """
        Current exchange time.

        All other simulated components take their time from this clock. Once our system
        is idle, it jumps to the time of the next historical market data event or the
        next arrival of an event in transit, whichever comes first.
        """

        self._events_in_transit: list[SimulatedExchange._EventInTransit] = []
        """
        Events on their way to their destination, sorted by arrival time.

        Events with the same arrival time keep the order they were added in.
        """

    def run(self) -> None:
        """
        Runs the simulation until the feed is exhausted and nothing is in transit.

        Each step handles either the next feed event or the next arrival, whichever
        comes first.
        On a tie, the feed event goes first.
        Trades with the same time usually come from one incoming order filling against
        several resting orders, which an order or cancel arriving at that time cannot
        take part in.
        This also keeps backtest fills on the pessimistic side.
        After each step, the exchange waits until the event bus is idle, and it stops
        early if the event bus is shutting down.
        """
        feed_event = next(self._feed, None)

        while feed_event is not None or self._events_in_transit:
            if feed_event is None:
                self._on_arrival(self._events_in_transit.pop(0))
            elif not self._events_in_transit:
                self._on_feed_event(feed_event)
                feed_event = next(self._feed, None)
            elif self._events_in_transit[0].arrival_time < self._event_time(feed_event):
                self._on_arrival(self._events_in_transit.pop(0))
            else:
                self._on_feed_event(feed_event)
                feed_event = next(self._feed, None)

            self._event_bus.wait_until_idle_or_shutdown()
            if self._event_bus.is_shutting_down:
                return

    def deliver_after(self, event: EventMessageBase, latency: Latency) -> None:
        """
        Delivers an event to its destination once the latency of its path has passed.

        Parameters:
            event:
                The event to deliver.
            latency:
                The latency of the path the event travels.
        """
        bisect.insort(
            self._events_in_transit,
            self._EventInTransit(
                event=event, arrival_time=EncodedTimestamp(self._now + latency)
            ),
            key=lambda event_in_transit: event_in_transit.arrival_time,
        )

    def _on_feed_event(self, feed_event: NewTrade | NewQuote | NewBar) -> None:
        """
        Handles a feed event at the time it happens at the exchange.

        Parameters:
            feed_event:
                The feed event that happens.

        Raises:
            ValueError:
                If the feed event happens earlier than the current exchange time.
        """
        if (event_time := self._event_time(feed_event)) < self._now:
            raise ValueError(f"Feed event at {event_time} is earlier than {self._now}.")

        self._now = event_time

        self.deliver_after(feed_event, self.MARKET_DATA_LATENCY)

    def _on_arrival(self, event_in_transit: _EventInTransit) -> None:
        """
        Handles an event in transit at the time it arrives at its destination.

        Parameters:
            event_in_transit:
                The event in transit that arrives.
        """
        self._now = event_in_transit.arrival_time

        match event := event_in_transit.event:
            case OrderRequest():
                self._receive_order(event)

            case CancellationRequest():
                self._receive_cancellation(event)

            case NewTrade() | NewQuote() | NewBar():
                raise NotImplementedError(
                    "Market data reaching our datafeed connector."
                )

            case _:
                raise NotImplementedError("Reports reaching our broker connector.")

    def _receive_order(self, request: OrderRequest) -> None:
        """
        Puts an order into its book and reports back whether the exchange accepted it.

        Stop-limit orders go into the stop book, all other orders into the order book.

        Parameters:
            request:
                The order request message submitted to the exchange.
        """
        if (reason := self._order_entry_check_hook(request)) is not None:
            self.deliver_after(
                OrderRejected(
                    instrument=request.instrument,
                    order_id=request.order_id,
                    source_request=request,
                    reason=reason,
                ),
                Latency(
                    self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY
                ),
            )
            return

        match request.stop_price:
            case None:
                self._own_limit_orders[request.order_id] = self._OwnLimitOrder(
                    request=request, live_since=self._now, remaining_qty=request.qty
                )
            case _:
                self._own_stop_orders[request.order_id] = self._OwnStopOrder(
                    request=request, live_since=self._now
                )

        self.deliver_after(
            OrderSubmitted(
                instrument=request.instrument,
                order_id=request.order_id,
                source_request=request,
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )

    def _receive_cancellation(self, request: CancellationRequest) -> None:
        """
        Removes a working order from its book and reports back whether that succeeded.

        Parameters:
            request:
                The original cancellation request message for the order to cancel.
        """
        if (reason := self._cancel_check_hook(request)) is None:
            if (
                self._own_stop_orders.pop(request.order_id, None) is None
                and self._own_limit_orders.pop(request.order_id, None) is None
            ):
                reason = Reason("Order is no longer working.")

        if reason is not None:
            self.deliver_after(
                CancellationRejected(
                    instrument=request.instrument,
                    order_id=request.order_id,
                    reason=reason,
                ),
                Latency(
                    self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY
                ),
            )
            return

        self.deliver_after(
            OrderCancelled(
                instrument=request.instrument,
                order_id=request.order_id,
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )

    def _order_entry_check_hook(self, request: OrderRequest) -> Reason | None:
        """
        Hook for the checks the exchange should run before accepting an order.

        Override in a subclass to model the specific exchange rules to enforce.

        Accepts every order unless overridden.

        Parameters:
            request:
                The order request to check.

        Returns:
            The reason to reject the order, or `None` to accept it.
        """
        return None

    def _cancel_check_hook(self, request: CancellationRequest) -> Reason | None:
        """
        Hook for the checks the exchange should run before cancelling a working order.

        Override in a subclass to model the specific exchange rules to enforce.

        Accepts every cancellation unless overridden.

        Parameters:
            request:
                The cancellation request to check.

        Returns:
            The reason to reject the cancellation, or `None` to accept it.
        """
        return None

    @staticmethod
    def _event_time(feed_event: NewTrade | NewQuote | NewBar) -> EncodedTimestamp:
        """
        Gives the time a feed event happens at the exchange.

        A bar happens at the end of its period, once it is complete.

        Parameters:
            feed_event:
                The feed event to time.

        Returns:
            The exchange time of the feed event.
        """
        match feed_event:
            case NewTrade() | NewQuote():
                return feed_event.exchange_time
            case NewBar():
                period_start = TIMESTAMP_ENCODING.decode(feed_event.period_start)
                return TIMESTAMP_ENCODING.encode(period_start + feed_event.bar_interval)
