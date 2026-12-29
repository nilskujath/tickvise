"""
Event bus that delivers event messages to system components.
"""

# fmt: off
from threading      import Condition, Lock
from typing         import Protocol
# fmt: on


# fmt: off
from .events        import EventMessageBase, InstrumentRelated, ShutdownDecided
from .instruments   import InstrumentBase
# fmt: on


class SubscriberLike(Protocol):
    """
    A system component that the event bus can deliver event messages to.
    """

    def receive(self, event_message: EventMessageBase) -> None:
        """
        Deliver an event message to this system component.

        To not block the event bus, `receive` should return as quickly as possible
        (e.g., after enqueueing the event message for processing on a different
        thread).
        """
        ...


class EventBus:
    """
    Delivers event messages to the system components that subscribed to them.

    Event messages are routed by their type and instrument.
    `ShutdownDecided` is the only event message not about an instrument, and it is
    delivered to every subscriber.
    """

    def __init__(self) -> None:
        self._subscribers: dict[
            tuple[type[EventMessageBase], InstrumentBase], tuple[SubscriberLike, ...]
        ] = {}
        """
        Dict mapping each event message type and instrument to its subscribers.
        """
        self._subscribers_to_all: tuple[SubscriberLike, ...] = ()
        """
        Subscribers that receive every event message (e.g., a recorder).
        """
        self._all_subscribers: tuple[SubscriberLike, ...] = ()
        """
        Every subscriber, in order of first subscription, for delivering
        `ShutdownDecided`.
        """
        self._idle_or_shutdown: Condition = Condition()
        """
        Condition for waking callers of `wait_until_idle_or_shutdown`.

        They are woken once all deliveries are processed (the system is idle) or once
        the system has decided to shut down.
        """
        self._delivery_lock: Lock = Lock()
        """
        Lets only one thread at a time deliver or subscribe.

        This way, all subscribers receive event messages in the same order.
        """
        self._unprocessed_deliveries: int = 0
        """
        Number of deliveries not yet processed by their subscriber.

        A delivery is one event message handed to one subscriber, so an event message
        with three subscribers counts as three deliveries.
        """
        self._shutting_down: bool = False
        """
        Whether the system has decided to shut down.
        """

    def subscribe(
        self,
        subscriber: SubscriberLike,
        *event_types: type[EventMessageBase],
        instruments: set[InstrumentBase],
    ) -> None:
        """
        Register a subscriber for event messages of the given types and instruments.

        Only event messages of exactly these types are delivered, not of their
        subclasses.
        Repeated subscriptions to the same type and instrument are ignored.
        Every subscriber also receives `ShutdownDecided`.
        """
        with self._delivery_lock:
            if subscriber not in self._all_subscribers:
                self._all_subscribers = (*self._all_subscribers, subscriber)

            for event_type in event_types:
                for instrument in instruments:
                    current = self._subscribers.get((event_type, instrument), ())

                    if subscriber in current:
                        continue

                    # Replace the tuple instead of changing it (a publisher may be
                    # iterating over the old one)
                    self._subscribers[event_type, instrument] = (*current, subscriber)

    def subscribe_to_all(self, subscriber: SubscriberLike) -> None:
        """
        Register a subscriber to receive every event message.

        Meant for components that observe the system (e.g., a recorder).
        Repeated subscriptions are ignored.
        """
        with self._delivery_lock:
            if subscriber not in self._all_subscribers:
                self._all_subscribers = (*self._all_subscribers, subscriber)

            if subscriber not in self._subscribers_to_all:
                self._subscribers_to_all = (*self._subscribers_to_all, subscriber)

    def publish(self, event_message: EventMessageBase) -> None:
        """
        Hand an event message to every subscriber of its type and instrument.

        After a `ShutdownDecided`, `wait_until_idle_or_shutdown` returns immediately,
        even if deliveries are still unprocessed.

        Raises:
            TypeError:
                If the event message is neither `ShutdownDecided` nor about an
                instrument.
        """
        match event_message:
            case ShutdownDecided():
                with self._idle_or_shutdown:
                    self._shutting_down = True
                    self._idle_or_shutdown.notify_all()
                subscribers = self._all_subscribers
            case InstrumentRelated():
                subscribers = self._subscribers_to_all + self._subscribers.get(
                    (type(event_message), event_message.instrument), ()
                )
            case _:
                raise TypeError(
                    f"{type(event_message).__name__} is not about an instrument"
                )

        self._deliver(event_message=event_message, subscribers=subscribers)

    def _deliver(
        self, event_message: EventMessageBase, subscribers: tuple[SubscriberLike, ...]
    ) -> None:
        """
        Hand an event message to exactly the given subscribers.

        Each delivery (one per subscriber) counts as unprocessed until
        `delivery_processed` is called for it.
        """
        with self._idle_or_shutdown:
            self._unprocessed_deliveries += len(subscribers)

        with self._delivery_lock:
            for subscriber in subscribers:
                subscriber.receive(event_message)

    def delivery_processed(self) -> None:
        """
        Report that a subscriber has processed one delivery.

        Must be called exactly once per delivery, and only after any follow-up event
        messages have been published, so that the system never appears idle while
        follow-up work is still pending.
        """
        with self._idle_or_shutdown:
            self._unprocessed_deliveries -= 1

            if self._unprocessed_deliveries == 0:
                self._idle_or_shutdown.notify_all()

    @property
    def is_shutting_down(self) -> bool:
        """
        Whether the system has decided to shut down.
        """
        return self._shutting_down

    def wait_until_idle_or_shutdown(self) -> None:
        """
        Wait until the system is idle or has decided to shut down.

        The system is idle once every delivery has been processed.
        After a shutdown decision, deliveries may never be processed, so waiting for
        idle alone could block forever.
        """
        with self._idle_or_shutdown:
            self._idle_or_shutdown.wait_for(
                lambda: self._shutting_down or self._unprocessed_deliveries == 0
            )
