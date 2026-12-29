"""
Base class for datafeed connector components.
"""

from abc import abstractmethod
from collections import Counter
from typing import ClassVar

from ..core.eventbus import EventBus
from ..core.events import (
    EventMessageBase,
    NewBar,
    NewQuote,
    NewTrade,
    DataStreamRequest,
    StopDataStreamRequest,
)
from ..core.instruments import InstrumentBase
from ..core.subscriber import ConnectableSubscriberBase
from ..core.types import BarInterval


class DatafeedConnectorBase(ConnectableSubscriberBase):
    """
    Abstract base class for datafeed connector components.

    A datafeed connector connects to an external market data source (or simulates one
    for backtesting purposes) and streams market data onto the event bus.
    It subscribes to `DataStreamRequest` and `StopDataStreamRequest` events and emits
    market data events (`NewBar`, `NewTrade`, `NewQuote`) for every stream that has
    been requested and not stopped, or a `DataStreamRejected` event if the source
    refuses a stream.
    Several components may request the same stream.
    The source is asked for a stream on its first request and asked to stop it on the
    stop request of its last requester.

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

    def __init__(self, event_bus: EventBus, instruments: set[InstrumentBase]) -> None:
        """
        Initialize the connector with no data streams requested.

        Parameters:
            event_bus:
                Event bus instance this component subscribes to and publishes through.
            instruments:
                Instruments whose data stream requests to receive.
        """
        # Number of components that requested each data stream and have not stopped it
        self._requester_counts: Counter[
            tuple[
                InstrumentBase, type[NewTrade | NewQuote | NewBar], BarInterval | None
            ]
        ] = Counter()
        super().__init__(event_bus, instruments)

    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Routes data stream requests to their handlers.

        Implementation of the parent class's `_on_event` abstract method.
        """
        match event_message:
            case DataStreamRequest():
                data_stream = (
                    event_message.instrument,
                    event_message.data_type,
                    event_message.bar_interval,
                )
                self._requester_counts[data_stream] += 1
                if self._requester_counts[data_stream] == 1:
                    self._on_data_stream_request(event_message)
            case StopDataStreamRequest():
                data_stream = (
                    event_message.instrument,
                    event_message.data_type,
                    event_message.bar_interval,
                )
                match self._requester_counts[data_stream]:
                    case 0:
                        pass  # Nobody requested the stream, so there is nothing to stop
                    case 1:
                        del self._requester_counts[data_stream]
                        self._on_stop_data_stream_request(event_message)
                    case _:
                        self._requester_counts[data_stream] -= 1

    @abstractmethod
    def _on_data_stream_request(self, event_message: DataStreamRequest) -> None:
        """
        Handles the first request of a data stream.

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
        Handles the stop request of a data stream's last requester.

        Must ask the market data source to stop the stream.
        No market data events of the stream may be emitted once the source has stopped
        it.

        Parameters:
            event_message:
                The stop data stream request to process.
        """
        ...
