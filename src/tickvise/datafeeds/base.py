"""
Base class for datafeed connector components.
"""

from abc import abstractmethod
from typing import ClassVar

from ..core.events import (
    EventMessageBase,
    DataStreamRequest,
    StopDataStreamRequest,
)
from ..core.subscriber import ConnectableSubscriberBase


class DatafeedConnectorBase(ConnectableSubscriberBase):
    """
    Abstract base class for datafeed connector components.

    A datafeed connector connects to an external market data source (or simulates one
    for backtesting purposes) and streams market data onto the event bus.
    It subscribes to `DataStreamRequest` and `StopDataStreamRequest` events and emits
    market data events (`NewBar`, `NewTrade`, `NewQuote`) for every stream that has
    been requested and not stopped, or a `DataStreamRejected` event if the source
    refuses a stream.

    Subclasses must implement the following methods:

    - [`._connect`](../core/subscriber.md#tickvise.core.subscriber.ConnectableSubscriberBase._connect)
    - [`._disconnect`](../core/subscriber.md#tickvise.core.subscriber.ConnectableSubscriberBase._disconnect)
    - [`._on_data_stream_request`](base.md#tickvise.datafeeds.base.DatafeedConnectorBase._on_data_stream_request)
    - [`._on_stop_data_stream_request`](base.md#tickvise.datafeeds.base.DatafeedConnectorBase._on_stop_data_stream_request)
    """

    SUBSCRIBE_TO: ClassVar[tuple[type[EventMessageBase], ...]] = (
        DataStreamRequest,
        StopDataStreamRequest,
    )
    """
    All datafeed connectors subscribe to the two data stream request events.
    """

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Routes data stream requests to their handlers.

        Implementation of the parent class's `_on_event` abstract method.
        """
        match event_message:
            case DataStreamRequest():
                self._on_data_stream_request(event_message)
            case StopDataStreamRequest():
                self._on_stop_data_stream_request(event_message)

    @abstractmethod
    def _on_data_stream_request(self, event_message: DataStreamRequest) -> None:
        """
        Handles an incoming data stream request.

        Must request the stream from the market data source.
        The stream's market data events must then be emitted as they arrive, or a
        `DataStreamRejected` if the source refuses the stream.

        Parameters:
            event_message:
                The data stream request to process.
        """
        ...

    @abstractmethod
    def _on_stop_data_stream_request(
        self, event_message: StopDataStreamRequest
    ) -> None:
        """
        Handles an incoming request to stop a data stream.

        Must ask the market data source to stop the stream.
        No market data events of the stream may be emitted once the source has stopped
        it.

        Parameters:
            event_message:
                The stop data stream request to process.
        """
        ...
