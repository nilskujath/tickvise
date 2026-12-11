"""
Event bus that delivers event messages to system components.
"""

# fmt: off
from threading      import Condition, Lock
from typing         import Protocol
# fmt: on


# fmt: off
from .events    import EventMessageBase, ShutdownDecided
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
    """

    def __init__(self) -> None:
        self._subscribers_by_event_type: dict[
            type[EventMessageBase], tuple[SubscriberLike, ...]
        ] = {}
        """
        Dict mapping each event message type to its subscribers.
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
        self, subscriber: SubscriberLike, *event_types: type[EventMessageBase]
    ) -> None:
        """
        Register a subscriber to receive event messages of the given types.

        Only event messages of exactly these types are delivered, not of their
        subclasses.
        Repeated subscriptions to the same type are ignored.
        """
        with self._delivery_lock:
            for event_type in event_types:
                current = self._subscribers_by_event_type.get(event_type, ())

                if subscriber in current:
                    continue

                # Replace the tuple instead of changing it (a publisher may be iterating
                # over the old one)
                self._subscribers_by_event_type[event_type] = (*current, subscriber)

    def publish(self, event_message: EventMessageBase) -> None:
        """
        Hand an event message to every subscriber of its type.

        After a `ShutdownDecided`, `wait_until_idle_or_shutdown` returns immediately,
        even if deliveries are still unprocessed.
        """
        if isinstance(event_message, ShutdownDecided):
            with self._idle_or_shutdown:
                self._shutting_down = True
                self._idle_or_shutdown.notify_all()

        self._deliver(
            event_message=event_message,
            subscribers=self._subscribers_by_event_type.get(type(event_message), ()),
        )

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
