"""
Base class for broker connector components.
"""

from abc import abstractmethod
from typing import ClassVar

from ..core.events import (
    EventMessageBase,
    OrderRequest,
    CancellationRequest,
)
from ..core.subscriber import ConnectableSubscriberBase


class BrokerConnectorBase(ConnectableSubscriberBase):
    """
    Abstract base class for broker connector components.

    A broker connector connects to an external broker API (or simulates one for
    backtesting purposes) and handles order submission, cancellation, and fill
    reporting.
    It subscribes to `OrderRequest` and `CancellationRequest` events and emits broker
    response events (`OrderSubmitted`, `OrderRejected`, `OrderCancelled`,
    `CancellationRejected`, `Fill`, `OrderExpired`).
    After every fill, it emits exactly one `CostReport`, even if no costs were charged.

    On initialization (after connecting), `_emit_account_state` is called to emit
    `PositionRestored` and `OrderRestored` events that restore the system's view of
    existing positions and live orders at the broker.

    Subclasses must implement `._connect`, `._disconnect`, `._emit_account_state`,
    `._on_order_request`, and `._on_cancellation_request`.

    ??? danger

        Strategies must be constructed before broker connectors so that they
        are already subscribed to the event bus when `_emit_account_state`
        emits its events during initialization.
        Otherwise, strategies will miss the initial position and live order state.
    """

    SUBSCRIBE_TO: ClassVar[tuple[type[EventMessageBase], ...]] = (
        OrderRequest,
        CancellationRequest,
    )
    """
    All broker connectors subscribe to `OrderRequest` and `CancellationRequest` events.
    """

    def _post_init_hook(self) -> None:
        """
        Emits the account state after the parent's hook has run.
        """
        super()._post_init_hook()
        self._emit_account_state()

    @abstractmethod
    def _emit_account_state(self) -> None:
        """
        Emits the events that restore the system's view of the broker account.

        Must emit a `PositionRestored` for each open position and an `OrderRestored`
        for each live order.
        """
        ...

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Routes `OrderRequest` and `CancellationRequest` events to their handlers.

        Implementation of the parent class's `_on_event` abstract method.
        """
        match event_message:
            case OrderRequest():
                self._on_order_request(event_message)
            case CancellationRequest():
                self._on_cancellation_request(event_message)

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
