# Introduction

TickVise is designed to run **multiple strategies** across markets and time 
frames while being optimized for **low-latency** trading on **non-colocated retail 
setups**.

## Core Architecture

<div markdown="0">
--8<-- "docs/assets/architecture-v9.svg"
</div>

TickVise models the trading domain via the types of events that can occur in it.
These domain events fall into five categories:

**Market Data Events**

* `NewQuote`: The best bid or best ask has changed in price or size for a given 
instrument.
* `NewTrade`: A new trade has happened for a given instrument.
* `NewBar`: A new OHLCV price bar has completed for a given instrument and clock-based 
bar aggregation interval.

**Datafeed Request Events**

* `DataStreamRequest`: A strategy requests the datafeed connector to start streaming a 
given type of market data for a given instrument.
* `StopDataStreamRequest`: A strategy requests the datafeed connector to stop streaming 
a given type of market data for a given instrument.

**Broker Request Events**

* `OrderRequest`: A strategy requests to submit an order for a given instrument.
* `CancellationRequest`: A strategy requests to cancel a previously submitted order.

**Broker Response Events**

* `OrderSubmitted`: An order has been accepted by the broker and is now live on the 
market.
* `OrderRejected`: An order has been rejected by the broker.
* `OrderCancelled`: An order has been cancelled successfully by the broker and is thus 
no longer live in the market.
* `CancellationRejected`: A cancellation request has been rejected by the broker; the 
order should be assumed to be still live on the market.
* `Fill`: An order has been (partially or fully) filled.
* `CostReport`: The broker has charged commissions and fees for a fill.
* `OrderExpired`: An order has expired and is no longer live on the market.

**Broker Account Restoration Events**

* `PositionRestored`: The broker reports a position the account already holds in a 
given instrument when the broker connector connects.
* `OrderRestored`: The broker reports an order that is already live on the market for 
the account when the broker connector connects.

Besides these, any component can publish `ShutdownDecided` to shut the system down;
every component stops once it receives it.

These events are exchanged between system components via a shared event bus.
Each component subscribes to the types of event messages it wants to receive and also 
publishes its own event messages back to the event bus, which then delivers them to all 
subscribed components.
The following system components make up the core of a TickVise-powered trading system:

<div markdown="0">
--8<-- "docs/assets/components-table.html"
</div>

Switching between backtesting and live trading only swaps the datafeed and broker
connectors, with the rest of the infrastructure remaining mechanically identical. 
The only reasons a simulation could diverge from live trading are thus the quality
of the historical data and the fidelity of the simulated brokers execution model.
