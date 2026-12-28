"""
Datafeed connector for backtests on a simulated exchange.
"""

from ..core.eventbus import EventBus
from ..core.events import DataStreamRequest, StopDataStreamRequest
from ..simulation.exchange import SimulatedExchange
from .base import DatafeedConnectorBase


class SimulatedDatafeedConnector(DatafeedConnectorBase):
    """
    Datafeed connector that passes data stream requests on to a simulated exchange.

    Unlike live datafeed connectors, it does not emit the market data events and
    `DataStreamRejected` events itself.
    The simulated exchange publishes them directly, which saves an indirection.
    """

    def __init__(self, event_bus: EventBus, exchange: SimulatedExchange) -> None:
        super().__init__(event_bus)
        self._exchange: SimulatedExchange = exchange

    def _connect(self) -> None:
        pass

    def _disconnect(self) -> None:
        pass

    def _on_data_stream_request(self, event_message: DataStreamRequest) -> None:
        self._exchange.request_data_stream(event_message)

    def _on_stop_data_stream_request(
        self, event_message: StopDataStreamRequest
    ) -> None:
        self._exchange.stop_data_stream(event_message)
