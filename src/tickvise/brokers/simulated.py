"""
Broker connector for backtests on a simulated exchange.
"""

from ..core.eventbus import EventBus
from ..core.events import AccountStateRequest, CancellationRequest, OrderRequest
from ..core.instruments import InstrumentBase
from ..simulation.exchange import SimulatedExchange
from .base import BrokerConnectorBase


class SimulatedBrokerConnector(BrokerConnectorBase):
    """
    Broker connector that passes broker requests on to a simulated exchange.

    Unlike live broker connectors, it does not emit the broker response events itself.
    The simulated exchange publishes them directly, which saves an indirection.
    """

    def __init__(
        self,
        event_bus: EventBus,
        instruments: set[InstrumentBase],
        exchange: SimulatedExchange,
    ) -> None:
        super().__init__(event_bus, instruments)
        self._exchange: SimulatedExchange = exchange

    def _connect(self) -> None:
        pass

    def _disconnect(self) -> None:
        pass

    def _on_order_request(self, event_message: OrderRequest) -> None:
        self._exchange.submit_order(event_message)

    def _on_cancellation_request(self, event_message: CancellationRequest) -> None:
        self._exchange.cancel_order(event_message)

    def _on_account_state_request(self, event_message: AccountStateRequest) -> None:
        self._exchange.request_account_state(event_message)
