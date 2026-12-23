import bisect
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NewType

from ..core.encodings import TIMESTAMP_ENCODING, EncodedTimestamp
from ..core.eventbus import EventBus
from ..core.events import (
    AccountStateReported,
    AccountStateRequest,
    CancellationRejected,
    CancellationRequest,
    DataStreamRejected,
    DataStreamRequest,
    EventMessageBase,
    NewBar,
    NewQuote,
    NewTrade,
    OrderCancelled,
    OrderRejected,
    OrderRequest,
    OrderSubmitted,
    ShutdownDecided,
    StopDataStreamRequest,
)
from ..core.instruments import InstrumentBase
from ..core.types import BarInterval, OrderId, Quantity, Reason, SignedPositionSize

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
    MARKET_DATA_ARRIVAL_LATENCY:    Latency = Latency(0)
    """
    Latency of market data from the exchange to our datafeed connector.
    """
    DATA_PROVIDER_REQUEST_LATENCY:  Latency = Latency(0)
    """
    Latency of a request to start or stop a data stream, from our datafeed connector to
    the data provider.
    """
    DATA_PROVIDER_RESPONSE_LATENCY: Latency = Latency(0)
    """
    Latency of a response to a data stream request, from the data provider to our
    datafeed connector.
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
        self, market_replay: Iterator[NewTrade | NewQuote | NewBar], event_bus: EventBus
    ) -> None:
        self._market_replay: Iterator[NewTrade | NewQuote | NewBar] = market_replay
        """
        Market data in the order it happened at the exchange.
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

        self._data_streams: set[
            tuple[
                InstrumentBase, type[NewTrade | NewQuote | NewBar], BarInterval | None
            ]
        ] = set()
        """
        Data streams our datafeed connector subscribed to, by instrument, type of market
        data and, for bars, bar interval.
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

    def run_simulation(self) -> None:
        """
        Runs the simulation until the market replay ends and nothing is in transit.

        It must be called after all system components have been created.
        It starts once the event bus is idle, so that requests sent at startup are in
        transit before the first replayed event.
        Each step handles either the next replayed event or the next arrival, whichever
        comes first.
        On a tie, the replayed event goes first.
        Trades with the same time usually come from one incoming order filling against
        several resting orders, which an order or cancel arriving at that time cannot
        take part in.
        This also keeps backtest fills on the pessimistic side.
        After each step, the exchange waits until the event bus is idle, and it stops
        early if the event bus is shutting down.
        Once the simulation has run to the end, it publishes `ShutdownDecided`.
        """
        self._event_bus.wait_until_idle_or_shutdown()
        replayed_event = next(self._market_replay, None)

        while replayed_event is not None or self._events_in_transit:
            if self._event_bus.is_shutting_down:
                return

            if replayed_event is None:
                self._on_arrival(self._events_in_transit.pop(0))
            elif not self._events_in_transit:
                self._on_replayed_event(replayed_event)
                replayed_event = next(self._market_replay, None)
            elif self._events_in_transit[0].arrival_time < self._event_time(
                replayed_event
            ):
                self._on_arrival(self._events_in_transit.pop(0))
            else:
                self._on_replayed_event(replayed_event)
                replayed_event = next(self._market_replay, None)

            self._event_bus.wait_until_idle_or_shutdown()

        self._event_bus.publish(
            ShutdownDecided(reason=Reason("The market replay has ended."))
        )

    def request_data_stream(self, request: DataStreamRequest) -> None:
        """
        Sends a data stream request to the data provider.

        Parameters:
            request:
                The data stream request to send.
        """
        self._deliver_after(request, self.DATA_PROVIDER_REQUEST_LATENCY)

    def stop_data_stream(self, request: StopDataStreamRequest) -> None:
        """
        Sends a stop data stream request to the data provider.

        Parameters:
            request:
                The stop data stream request to send.
        """
        self._deliver_after(request, self.DATA_PROVIDER_REQUEST_LATENCY)

    def submit_order(self, request: OrderRequest) -> None:
        """
        Sends an order request through the broker to the exchange.

        Parameters:
            request:
                The order request to send.
        """
        self._deliver_after(
            request,
            Latency(self.TICKVISE_TO_BROKER_LATENCY + self.BROKER_TO_EXCHANGE_LATENCY),
        )

    def cancel_order(self, request: CancellationRequest) -> None:
        """
        Sends a cancellation request through the broker to the exchange.

        Parameters:
            request:
                The cancellation request to send.
        """
        self._deliver_after(
            request,
            Latency(self.TICKVISE_TO_BROKER_LATENCY + self.BROKER_TO_EXCHANGE_LATENCY),
        )

    def request_account_state(self, request: AccountStateRequest) -> None:
        """
        Sends an account state request to the broker.

        Parameters:
            request:
                The account state request to send.
        """
        self._deliver_after(request, self.TICKVISE_TO_BROKER_LATENCY)

    def _deliver_after(self, event: EventMessageBase, latency: Latency) -> None:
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

    def _on_replayed_event(self, replayed_event: NewTrade | NewQuote | NewBar) -> None:
        """
        Handles a replayed event at the time it happens at the exchange.

        Parameters:
            replayed_event:
                The replayed event that happens.

        Raises:
            ValueError:
                If the replayed event happens earlier than the current exchange time.
        """
        if (event_time := self._event_time(replayed_event)) < self._now:
            raise ValueError(
                f"Replayed event at {event_time} is earlier than {self._now}."
            )

        self._now = event_time

        data_stream = (
            replayed_event.instrument,
            type(replayed_event),
            replayed_event.bar_interval if isinstance(replayed_event, NewBar) else None,
        )

        if data_stream in self._data_streams:
            self._deliver_after(replayed_event, self.MARKET_DATA_ARRIVAL_LATENCY)

    def _on_arrival(self, event_in_transit: _EventInTransit) -> None:
        """
        Handles an event in transit at the time it arrives at its destination.

        `ShutdownDecided` never travels, since shutdown decisions stay within TickVise.

        Parameters:
            event_in_transit:
                The event in transit that arrives.
        """
        self._now = event_in_transit.arrival_time

        match event := event_in_transit.event:
            # Requests reach the exchange, which acts on them.
            case OrderRequest():
                self._receive_order(event)

            case CancellationRequest():
                self._receive_cancellation(event)

            case DataStreamRequest():
                self._receive_data_stream_request(event)

            case StopDataStreamRequest():
                self._receive_stop_data_stream_request(event)

            case AccountStateRequest():
                self._receive_account_state_request(event)

            # Everything else is on its way to TickVise. Its latency has already passed,
            # so publishing it now delivers it on time.
            case _:
                self._event_bus.publish(event)

    def _receive_order(self, request: OrderRequest) -> None:
        """
        Puts an order into its book and reports back whether the exchange accepted it.

        Stop-limit orders go into the stop book, all other orders into the order book.

        Parameters:
            request:
                The order request message submitted to the exchange.
        """
        if (reason := self._order_entry_check_hook(request)) is not None:
            self._deliver_after(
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

        self._deliver_after(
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
            self._deliver_after(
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

        self._deliver_after(
            OrderCancelled(
                instrument=request.instrument,
                order_id=request.order_id,
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )

    def _receive_data_stream_request(self, request: DataStreamRequest) -> None:
        """
        Starts a data stream, or reports back why the data provider rejected it.

        Requests for historical data (`history_start` set) are always rejected, since
        the market replay only moves forward and cannot send what happened before.
        This is a limit of the simulation, so the check hook cannot lift it.

        Parameters:
            request:
                The data stream request sent to the data provider.
        """
        if request.history_start is not None:
            reason: Reason | None = Reason(
                "Historical data is not supported in simulation."
            )
        else:
            reason = self._data_stream_check_hook(request)

        if reason is not None:
            self._deliver_after(
                DataStreamRejected(
                    instrument=request.instrument,
                    source_request=request,
                    reason=reason,
                ),
                self.DATA_PROVIDER_RESPONSE_LATENCY,
            )
            return

        self._data_streams.add(
            (request.instrument, request.data_type, request.bar_interval)
        )

    def _receive_stop_data_stream_request(self, request: StopDataStreamRequest) -> None:
        """
        Stops a data stream.

        Does nothing if the data stream is not running.

        Parameters:
            request:
                The stop data stream request sent to the data provider.
        """
        self._data_streams.discard(
            (request.instrument, request.data_type, request.bar_interval)
        )

    def _receive_account_state_request(self, request: AccountStateRequest) -> None:
        """
        Reports back the account state in the instrument.

        For now, this is always the account state at the start of a simulation, with no
        position and no live orders, since orders are not matched yet.

        Parameters:
            request:
                The account state request sent to the broker.
        """
        self._deliver_after(
            AccountStateReported(
                instrument=request.instrument,
                signed_position_size=SignedPositionSize(0),
                position_cost_basis=None,
                live_orders=(),
            ),
            self.BROKER_TO_TICKVISE_LATENCY,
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

    def _data_stream_check_hook(self, request: DataStreamRequest) -> Reason | None:
        """
        Hook for the checks the data provider should run before starting a data stream.

        Override in a subclass to model the specific data provider rules to enforce.

        Accepts every data stream request unless overridden.

        Parameters:
            request:
                The data stream request to check.

        Returns:
            The reason to reject the data stream request, or `None` to accept it.
        """
        return None

    @staticmethod
    def _event_time(replayed_event: NewTrade | NewQuote | NewBar) -> EncodedTimestamp:
        """
        Gives the time a replayed event happens at the exchange.

        A bar happens at the end of its period, once it is complete.

        Parameters:
            replayed_event:
                The replayed event to time.

        Returns:
            The exchange time of the replayed event.
        """
        match replayed_event:
            case NewTrade() | NewQuote():
                return replayed_event.exchange_time
            case NewBar():
                period_start = TIMESTAMP_ENCODING.decode(replayed_event.period_start)
                return TIMESTAMP_ENCODING.encode(
                    period_start + replayed_event.bar_interval
                )
