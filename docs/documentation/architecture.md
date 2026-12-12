# Architecture

TickVise is designed to run **multiple strategies** across markets and time
frames while being optimized for **low-latency** trading on **non-colocated retail
setups**.

<div markdown="0">
--8<-- "docs/assets/architecture-v9.svg"
</div>

This page is meant to give you the big picture of TickVise while also providing a
guided tour through the codebase (see the "Read the Code" boxes).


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

### Overview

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

When a broker connector connects to its broker, the account may already hold positions
and live orders (e.g., after a restart of the system).
The broker connector therefore first reports the existing account state by publishing a
`PositionRestored` event for each open position and an `OrderRestored` event for each
live order.
Strategy components use these events to restore their view of the account before any
new order requests are made.
TickVise does not persist positions or orders itself, which keeps the broker the single 
source of truth for the account state and the system simple and robust.

??? abstract "Read the Code"

    The [`tickvise.brokers.base`](../reference/brokers/base.md) module defines the base
    class every broker connector inherits from.
    I recommend that you read its reference page to understand the obligations it places
    on every broker connector.


## Strategy Components


## Datafeed Connectors


## Recorder Components


## Charting and Analysis


## System Orchestration
