import bisect
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NewType
from uuid import uuid4

from ..core.encodings import (
    TIMESTAMP_ENCODING,
    EncodedMonetaryAmount,
    EncodedPrice,
    EncodedTimestamp,
)
from ..core.eventbus import EventBus
from ..core.events import (
    AccountStateReported,
    AccountStateRequest,
    CancellationRejected,
    CancellationRequest,
    CostReport,
    DataStreamRejected,
    DataStreamRequest,
    EventMessageBase,
    Fill,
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
from ..core.types import (
    BarInterval,
    FillId,
    OrderId,
    Quantity,
    Reason,
    SignedPositionSize,
    TradeSide,
)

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

        def is_reached_by(self, trade: NewTrade) -> bool:
            """
            Whether a trade reaches the stop price.
            """
            assert self.request.stop_price is not None
            if trade.instrument != self.request.instrument:
                return False
            match self.request.trade_side:
                case TradeSide.BUY:
                    return trade.price >= self.request.stop_price
                case TradeSide.SELL:
                    return trade.price <= self.request.stop_price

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

        def is_reached_by(self, trade: NewTrade) -> bool:
            """
            Whether a trade goes through the limit price.
            """
            if trade.instrument != self.request.instrument:
                return False
            match self.request.trade_side:
                case TradeSide.BUY:
                    return trade.price < self.request.limit_price
                case TradeSide.SELL:
                    return trade.price > self.request.limit_price

        def crossing_price(self, quote: NewQuote | None) -> EncodedPrice | None:
            """
            Price of the side of a quote that reaches the limit price, if any.

            Returns `None` if there is no quote yet or if the quote does not reach it.
            """
            if quote is None or quote.instrument != self.request.instrument:
                return None
            match self.request.trade_side:
                case TradeSide.BUY if (
                    quote.ask_price is not None
                    and quote.ask_price <= self.request.limit_price
                ):
                    return quote.ask_price
                case TradeSide.SELL if (
                    quote.bid_price is not None
                    and quote.bid_price >= self.request.limit_price
                ):
                    return quote.bid_price
            return None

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
        self._triggered_stop_orders: dict[OrderId, SimulatedExchange._OwnLimitOrder] = (
            {}
        )
        """
        Our triggered stop-limit orders waiting to enter the order book, by order ID.

        They enter once the exchange event of their triggering trade has ended.
        """
        self._last_quotes: dict[InstrumentBase, NewQuote] = {}
        """
        Last replayed quote by instrument, which is the current top of the book.
        """
        self._last_fills: dict[InstrumentBase, Fill] = {}
        """
        Our last fill by instrument, which carries our position after it.
        """
        self._last_book_activity: dict[InstrumentBase, EncodedTimestamp] = {}
        """
        Time of the last replayed trade or quote, by instrument.

        Bars of a period with trades or quotes do no matching, since those already did.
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

        Fills and triggers our orders against it, then delivers it if its data stream
        is subscribed.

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

        # A later replayed event means the exchange events before it have ended
        for order_id, triggered_order in list(self._triggered_stop_orders.items()):
            if triggered_order.live_since < self._now:
                self._enter_order_book(self._triggered_stop_orders.pop(order_id))

        match replayed_event:
            case NewTrade():
                self._last_book_activity[replayed_event.instrument] = self._now
                self._on_trade(replayed_event)

            case NewQuote():
                self._last_book_activity[replayed_event.instrument] = self._now
                self._on_quote(replayed_event)

            # A bar only acts on our orders if no trade or quote of its instrument was
            # replayed during its period, since otherwise those have already done so
            case NewBar() if (
                self._last_book_activity.get(replayed_event.instrument, -1)
                < replayed_event.period_start
            ):
                self._on_bar(replayed_event)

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

        Stop-limit orders go into the stop book, all other orders enter the order book.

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

        self._deliver_after(
            OrderSubmitted(
                instrument=request.instrument,
                order_id=request.order_id,
                source_request=request,
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )

        match request.stop_price:
            case None:
                self._enter_order_book(
                    self._OwnLimitOrder(
                        request=request, live_since=self._now, remaining_qty=request.qty
                    )
                )
            case _:
                self._own_stop_orders[request.order_id] = self._OwnStopOrder(
                    request=request, live_since=self._now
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
                and self._triggered_stop_orders.pop(request.order_id, None) is None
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
        Reports back our position and live orders in the instrument.

        Parameters:
            request:
                The account state request sent to the broker.
        """
        last_fill = self._last_fills.get(request.instrument)
        self._deliver_after(
            AccountStateReported(
                instrument=request.instrument,
                signed_position_size=(
                    last_fill.signed_position_size
                    if last_fill is not None
                    else SignedPositionSize(0)
                ),
                position_cost_basis=(
                    last_fill.position_cost_basis if last_fill is not None else None
                ),
                live_orders=tuple(
                    live_order
                    for live_order in [
                        *(own.request for own in self._own_stop_orders.values()),
                        *(own.request for own in self._own_limit_orders.values()),
                        *(own.request for own in self._triggered_stop_orders.values()),
                    ]
                    if live_order.instrument == request.instrument
                ),
            ),
            self.BROKER_TO_TICKVISE_LATENCY,
        )

    def _on_trade(self, trade: NewTrade) -> None:
        """
        Handles a replayed trade by filling our resting orders and triggering our stops.

        Parameters:
            trade:
                The replayed trade.
        """
        # Limits before stops, so a trade never fills the order it triggers
        self._fill_limits_reached_by(trade)
        self._trigger_stops_reached_by(trade)

    def _fill_limits_reached_by(self, trade: NewTrade) -> None:
        """
        Fills our limit orders that a trade reaches.

        The fill is naive.
        A trade through the limit price fills the whole remaining quantity.

        Parameters:
            trade:
                The replayed trade.
        """
        for order_id, limit_order in list(self._own_limit_orders.items()):
            if limit_order.is_reached_by(trade):
                del self._own_limit_orders[order_id]
                self._fill(limit_order, limit_order.request.limit_price)

    def _trigger_stops_reached_by(self, trade: NewTrade) -> None:
        """
        Triggers our stop orders that a trade reaches.

        Parameters:
            trade:
                The replayed trade.
        """
        for order_id, stop_order in list(self._own_stop_orders.items()):
            if stop_order.is_reached_by(trade):
                self._triggered_stop_orders[order_id] = self._OwnLimitOrder(
                    request=(request := self._own_stop_orders.pop(order_id).request),
                    live_since=self._now,
                    remaining_qty=request.qty,
                )

    def _fill(self, limit_order: _OwnLimitOrder, fill_price: EncodedPrice) -> None:
        """
        Fills the remaining quantity of a limit order.

        The fill and its zero cost report travel back via the broker.

        Parameters:
            limit_order:
                The limit order taken out of the order book.
            fill_price:
                The execution price.
        """
        request = limit_order.request
        position_change: int
        match request.trade_side:
            case TradeSide.BUY:
                position_change = limit_order.remaining_qty
            case TradeSide.SELL:
                position_change = -limit_order.remaining_qty
        last_fill = self._last_fills.get(request.instrument)
        size_before = last_fill.signed_position_size if last_fill is not None else 0
        basis_before = last_fill.position_cost_basis if last_fill is not None else None
        size_after = size_before + position_change
        basis_after: EncodedPrice | None

        # Case: fill opens a position (the cost basis is None while flat)
        if basis_before is None:
            basis_after = fill_price

        # Case: fill adds to the position
        elif size_before * position_change > 0:
            basis_after = EncodedPrice(
                (size_before * basis_before + position_change * fill_price)
                // size_after
            )

        # Case: fill flips the position
        elif size_before * size_after < 0:
            basis_after = fill_price

        # Case: fill flattens the position
        elif size_after == 0:
            basis_after = None

        # Case: fill reduces the position
        else:
            basis_after = basis_before

        self._deliver_after(
            fill := Fill(
                instrument=request.instrument,
                order_id=request.order_id,
                fill_id=FillId(uuid4()),
                trade_side=request.trade_side,
                filled_qty=limit_order.remaining_qty,
                remaining_qty=Quantity(0),
                fill_price=fill_price,
                signed_position_size=SignedPositionSize(size_after),
                position_cost_basis=basis_after,
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )
        self._deliver_after(
            CostReport(
                instrument=request.instrument,
                order_id=request.order_id,
                fill_id=fill.fill_id,
                cost=EncodedMonetaryAmount(0),
            ),
            Latency(self.EXCHANGE_TO_BROKER_LATENCY + self.BROKER_TO_TICKVISE_LATENCY),
        )
        self._last_fills[request.instrument] = fill

    def _enter_order_book(self, limit_order: _OwnLimitOrder) -> None:
        """
        Enters a limit order into the order book.

        A limit order that is marketable fills at once at the top of the book.
        Any other limit order rests in the order book.

        Parameters:
            limit_order:
                The limit order entering the order book.
        """
        match limit_order.crossing_price(
            self._last_quotes.get(limit_order.request.instrument)
        ):
            case None:
                self._own_limit_orders[limit_order.request.order_id] = limit_order
            case crossing_price:
                self._fill(limit_order, crossing_price)

    def _on_quote(self, quote: NewQuote) -> None:
        """
        Handles a replayed quote by filling our resting orders it crosses.

        It also ends the exchange event of the trades before it, so our stop-limit
        orders those trades triggered enter the order book.

        Parameters:
            quote:
                The replayed top of the book.
        """
        self._last_quotes[quote.instrument] = quote
        self._fill_limits_crossed_by(quote)
        for order_id, triggered_order in list(self._triggered_stop_orders.items()):
            if triggered_order.request.instrument == quote.instrument:
                self._enter_order_book(self._triggered_stop_orders.pop(order_id))

    def _fill_limits_crossed_by(self, quote: NewQuote) -> None:
        """
        Fills our resting limit orders that a quote crosses.

        Someone quoting at or through our limit price would have traded with us, so
        the fill is at our limit price.
        The fill is naive.
        It fills the whole remaining quantity.

        Parameters:
            quote:
                The replayed top of the book.
        """
        for order_id, limit_order in list(self._own_limit_orders.items()):
            if limit_order.crossing_price(quote) is not None:
                del self._own_limit_orders[order_id]
                self._fill(limit_order, limit_order.request.limit_price)

    def _on_bar(self, bar: NewBar) -> None:
        """
        Handles a replayed bar by filling and triggering our orders from its range.

        Parameters:
            bar:
                The replayed bar.
        """
        pass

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
