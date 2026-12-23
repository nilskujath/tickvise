"""
Base class for broker connector components.
"""

from abc import abstractmethod
from typing import ClassVar

from ..core.events import (
    EventMessageBase,
    OrderRequest,
    CancellationRequest,
    AccountStateRequest,
)
from ..core.subscriber import ConnectableSubscriberBase


class BrokerConnectorBase(ConnectableSubscriberBase):
    """
    Abstract base class for broker connector components.

    A broker connector connects to an external broker API (or simulates one for
    backtesting purposes) and handles orders, cancellations and account state requests.
    It subscribes to the broker request events and emits the broker response events.
    After every fill, it emits exactly one `CostReport`, even if no costs were charged.

    The broker request events are the following:

    - `OrderRequest`
    - `CancellationRequest`
    - `AccountStateRequest`

    The broker response events are the following:

    - `OrderSubmitted`
    - `OrderRejected`
    - `OrderCancelled`
    - `CancellationRejected`
    - `Fill`
    - `CostReport`
    - `OrderExpired`
    - `AccountStateReported`
    - `AccountStateRejected`

    Subclasses must implement the following methods:

    - [`._connect`](../core/subscriber.md#tickvise.core.subscriber.ConnectableSubscriberBase._connect)
    - [`._disconnect`](../core/subscriber.md#tickvise.core.subscriber.ConnectableSubscriberBase._disconnect)
    - [`._on_order_request`](base.md#tickvise.brokers.base.BrokerConnectorBase._on_order_request)
    - [`._on_cancellation_request`](base.md#tickvise.brokers.base.BrokerConnectorBase._on_cancellation_request)
    - [`._on_account_state_request`](base.md#tickvise.brokers.base.BrokerConnectorBase._on_account_state_request)
    """

    SUBSCRIBE_TO: ClassVar[tuple[type[EventMessageBase], ...]] = (
        OrderRequest,
        CancellationRequest,
        AccountStateRequest,
    )
    """
    All broker connectors subscribe to the three broker request events.
    """

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Routes broker request events to their handlers.

        Implementation of the parent class's `_on_event` abstract method.
        """
        match event_message:
            case OrderRequest():
                self._on_order_request(event_message)
            case CancellationRequest():
                self._on_cancellation_request(event_message)
            case AccountStateRequest():
                self._on_account_state_request(event_message)

    @abstractmethod
    def _on_order_request(self, event_message: OrderRequest) -> None:
        """
        Handles an incoming order request.

        Must submit the order through the broker's API.
        The broker response events for this order (`OrderSubmitted`, `OrderRejected`,
        `Fill`, `OrderExpired`) must then be emitted as they occur, with exactly one
        `CostReport` after every `Fill`.

        Parameters:
            event_message:
                The order request to process.
        """
        ...

    @abstractmethod
    def _on_cancellation_request(self, event_message: CancellationRequest) -> None:
        """
        Handles an incoming cancellation request.

        Must submit the cancellation through the broker's API.
        `OrderCancelled` or `CancellationRejected` must then be emitted as the broker
        responds.

        Parameters:
            event_message:
                The cancellation request to process.
        """
        ...

    @abstractmethod
    def _on_account_state_request(self, event_message: AccountStateRequest) -> None:
        """
        Handles an incoming account state request.

        Must request the position and the live orders in the instrument from the
        broker.
        One `AccountStateReported` must then be emitted once the broker has reported
        both, or an `AccountStateRejected` if the broker refuses the request.

        Parameters:
            event_message:
                The account state request to process.
        """
        ...
