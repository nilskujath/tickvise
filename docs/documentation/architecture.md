# Architecture

TickVise is designed to run **multiple strategies** across markets and time
frames while being optimized for **low-latency** trading on **non-colocated retail
setups**.


## Event-driven Design

TickVise models the trading domain via the types of events that can occur in it,
such as a new price bar completing, a strategy requesting to place an order on the
market, or an order being filled.
Event messages about the occurrence of these events are exchanged between system 
components via a shared event bus. 
Each component subscribes to the types of event messages it wants to receive and 
publishes its own event messages to the event bus, which then delivers them to all 
subscribed components.
The events a component subscribes to and publishes define the scope of the component's 
functionality:

<div markdown="0">
--8<-- "docs/assets/components-flow.svg"
</div>

Because components communicate only through events, switching between backtesting
and live trading just swaps the datafeed and broker connectors, with the rest of the
infrastructure remaining mechanically identical.
The only reasons a simulation could diverge from live trading are thus the quality
of the historical data and the fidelity of the simulated broker's execution model.

??? abstract "Read the Code"

    The `tickvise.core` package implements the event-driven design described above.
    I recommend that you read the reference pages of the core modules in the following 
    order:

    [`types`](../reference/core/types.md) → 
    [`encodings`](../reference/core/encodings.md) →
    [`instruments`](../reference/core/instruments.md) →
    [`events`](../reference/core/events.md) →
    [`eventbus`](../reference/core/eventbus.md) →
    [`subscriber`](../reference/core/subscriber.md).





## Broker Connectors

A broker connector is a system component that receives requests from strategy 
components to submit or cancel orders on the market and reports the broker's responses
back to the concerned components.
Broker connectors are meant to serve as the interface between our system and an 
external broker API (e.g., Interactive Brokers via an IB Gateway instance), but they can 
also simulate such a broker connection internally, including order execution (for a 
default implementation of such a simulated broker connector, see [`tickvise.brokers.simulated`](../reference/brokers/simulated.md)).

Regardless of whether it connects to an external broker API or simulates one 
internally, every broker connector must take each order through the same lifecycle:

<div markdown="0">
--8<-- "docs/assets/order-lifecycle.svg"
</div>

When a strategy starts, the account may already hold positions and live orders (e.g.,
after a restart of the system).
The strategy therefore first requests the account state for each of its instruments with
an `AccountStateRequest`, and the broker connector answers with an
`AccountStateReported`, a snapshot of the position and the live orders in that
instrument.
The strategy does not trade an instrument before its account state has arrived.
If the broker rejects the request, the strategy shuts the system down.
TickVise does not persist positions or orders itself, which keeps the broker the single 
source of truth for the account state and the system simple and robust.

??? abstract "Read the Code"

    The [`tickvise.brokers.base`](../reference/brokers/base.md) module defines the base
    class every broker connector inherits from.
    I recommend that you read its reference page to understand the obligations it places
    on every broker connector.

## Datafeed Connectors

A datafeed connector is a system component that receives requests from strategy
components to start or stop streams of market data for an instrument, passes them on to
its connected data provider, and publishes the market data it receives from the data
provider as events to the event bus.
Datafeed connectors are meant to serve as the interface between our system and an
external data provider API (e.g., Databento), but they can also simulate a data provider
by replaying historical market data.

<div markdown="0">
--8<-- "docs/assets/datafeed-path.svg"
</div>

TickVise works with three kinds of market data.
Every trade becomes a `NewTrade` event, and an incoming order that trades against
several price levels results in one `NewTrade` per price level.
Every exchange event (everything the exchange reports as the result of one action
that can be taken at it) ends with one `NewQuote` event if the exchange event changed
the price or size of the best bid or ask.
A `NewBar` event summarizes the trades of a fixed interval (e.g., one minute) by their
open, high, low and close prices and their traded volume.

??? abstract "Read the Code"

    The [`tickvise.datafeeds.base`](../reference/datafeeds/base.md) module defines the
    base class every datafeed connector inherits from.
    I recommend that you read its reference page to understand the obligations it places
    on every datafeed connector.

## Strategy Components


## System Orchestration

A trading system is a plain Python script that creates an event bus and then the system
components on it.
What matters is that the strategy is only connected after both the broker and datafeed 
are already connected:

```python
event_bus = EventBus()
IBBrokerConnector(event_bus)
DatabentoDatafeedConnector(event_bus)
MyStrategy(event_bus, instruments={mnq})
```

In a simulation, both connectors talk to a simulated exchange that replays historical
market data.
What matters here is that the simulated exchange instance is created before the broker 
and datafeed are connected.
After the strategy (or strategies) have been initialized, the exchange's 
`run_simulation` needs to be called to start the backtest.

```python
event_bus = EventBus()
exchange = SimulatedExchange(read_dbn_mbp1(path, mnq), event_bus)
SimulatedBrokerConnector(event_bus, {mnq}, exchange)
SimulatedDatafeedConnector(event_bus, {mnq}, exchange)
MyStrategy(event_bus, instruments={mnq})
exchange.run_simulation()
```

## Simulated Trading

To simulate trading faithfully, we need to model the latencies present in live trading.
When an event occurs on the exchange, such as a trade, the strategy components only
learn about it after a delay, as the market data has to travel from the exchange via
the data provider to our server (see the market data latency path in the chart below).
A strategy component then needs time to compute its reaction, e.g., to decide to
submit an order (strategy latency path), and the resulting order request again needs
time to travel via the broker back to the exchange (request latency path).
By the time the order arrives, the order book has likely moved on, with new quotes
posted and further trades executed.
A faithful simulation must take these delays into account to model the order's
execution as accurately as possible.

## Charting and Analysis
