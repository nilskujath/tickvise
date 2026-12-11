"""
Base classes for event-driven system components.
"""

# fmt: off
from abc            import ABC, ABCMeta, abstractmethod
from logging        import getLogger
from queue          import SimpleQueue
from threading      import Thread
from traceback      import format_exc
from typing         import Any, Self
# fmt: on


# fmt: off
from .eventbus  import EventBus
from .events    import EventMessageBase, ShutdownDecided
from .types     import Reason
# fmt: on


logger = getLogger(__name__)


class _PostInitHookMeta(ABCMeta):
    """
    Metaclass that calls `_post_init_hook` after the entire `__init__` chain.

    The hook runs once the instance is fully initialized, but before the constructor
    call returns it. This way, the caller only ever gets a finished instance (e.g., a
    component whose thread is already running) and needs no extra setup call.

    Classes using this metaclass are expected to implement a `_post_init_hook` method
    (see `HasPostInitHook` base class).
    """

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        """
        Override of the default class instantiation.

        If the `__init__` chain or `_post_init_hook` raises, `_on_init_failure` is
        called on the instance before the exception is re-raised.
        """
        # Instantiation is spelled out (instead of `super().__call__`), so that the
        # instance is at hand if `__init__` raises
        new_class: Any = (
            cls  # typed as `Any`: mypy reads `cls.__new__` as the metaclass's
        )

        instance = new_class.__new__(new_class, *args, **kwargs)

        try:
            instance.__init__(*args, **kwargs)
            instance._post_init_hook()
        except BaseException:
            instance._on_init_failure()
            raise

        return instance


class HasPostInitHook(ABC, metaclass=_PostInitHookMeta):
    """
    Base class for classes that need a hook called after the entire `__init__` chain.

    Subclasses must implement `_post_init_hook`.
    """

    @abstractmethod
    def _post_init_hook(self) -> None:
        """
        Run actions right after the instance is fully initialized.
        """
        ...

    def _on_init_failure(self) -> None:
        """
        Handle a failure of the `__init__` chain or of `_post_init_hook`.

        Called while the exception is being handled, before it propagates to the caller.
        Override in subclasses as needed.
        The default implementation is a no-op.
        """
        pass


class SubscriberBase(HasPostInitHook):
    """
    Abstract base class for system components that react to event messages.
    Implementation of the `SubscriberLike` protocol.

    Each component runs its own thread with an event loop that dequeues and processes
    event messages one at a time.
    Incoming event messages are enqueued via `.receive` (which returns immediately) and
    processed on the component's own thread via `._on_event`, which subclasses must
    implement.

    Subclasses must override the `SUBSCRIBE_TO` class variable to declare which event
    message types they want to receive.
    Every component is automatically subscribed to receive
    `ShutdownDecided` event messages.
    """

    SUBSCRIBE_TO: tuple[type[EventMessageBase], ...] = ()  # override to receive events
    """Override in subclasses to declare which event message types to receive."""

    _event_bus: EventBus

    def __new__(cls, event_bus: EventBus, *args: Any, **kwargs: Any) -> Self:
        """
        Create the instance with its event bus already set.

        This way, `_on_init_failure` can shut the system down even if an `__init__`
        raises before calling `super().__init__`.
        """
        instance = super().__new__(cls)
        instance._event_bus = event_bus
        return instance

    def __init__(self, event_bus: EventBus) -> None:
        """
        Subscribe to the event message types in `SUBSCRIBE_TO` on the given event bus.
        """
        self._queue: SimpleQueue[EventMessageBase] = SimpleQueue()
        self._event_loop_thread = Thread(target=self._run, name=type(self).__name__)
        self._event_bus.subscribe(self, *self.SUBSCRIBE_TO, ShutdownDecided)

    def _post_init_hook(self) -> None:
        """
        Start the event loop thread.
        """
        self._event_loop_thread.start()

    def _on_init_failure(self) -> None:
        """
        Shut the system down if constructing this component fails.

        Components constructed before this one have already started their threads,
        which would otherwise wait for event messages forever and keep the process
        from exiting.
        """
        self._event_bus.publish(
            ShutdownDecided(
                reason=Reason(
                    f"{type(self).__name__} failed to initialize:\n{format_exc()}"
                )
            )
        )

    def _run(self) -> None:
        """
        Target of this component's thread.

        Runs `._event_loop` and shuts the system down if it raises (e.g., in setup or
        teardown code around the loop, which `._on_event` exception handling doesn't
        cover).
        The exception is logged with its traceback.
        """
        try:
            self._event_loop()
        except BaseException:
            logger.exception("%s crashed outside _on_event", type(self).__name__)
            self.emit(
                ShutdownDecided(
                    reason=Reason(
                        f"{type(self).__name__} crashed outside `_on_event`:\n"
                        f"{format_exc()}"
                    )
                )
            )

    def receive(self, event_message: EventMessageBase) -> None:
        """
        Allows external callers to deliver event messages to this system component.

        Returns immediately; the event message is processed later on this component's
        own thread.
        """
        self._queue.put(event_message)

    def emit(self, event_message: EventMessageBase) -> None:
        """
        Publish an event message on this component's event bus.
        """
        self._event_bus.publish(event_message)

    def _event_loop(self) -> None:
        """
        Processes received event messages.

        Dequeues received event messages one at a time and tries to process them via
        `._on_event`. An unhandled exception in `._on_event` is logged with its
        traceback and causes the system to shut down.

        Each event message is reported to the event bus as processed once
        `._on_event` has returned (or raised).

        The reception of a `ShutdownDecided` event message stops the
        component from processing any further events even if they have already been
        received.
        """

        while True:
            event_message = self._queue.get()
            try:
                self._on_event(event_message)
            except Exception:
                logger.exception("%s crashed in _on_event", type(self).__name__)
                self.emit(ShutdownDecided(reason=Reason(format_exc())))
            self._event_bus.delivery_processed()

            if isinstance(event_message, ShutdownDecided):
                break

        self._teardown()

    def _teardown(self) -> None:
        """
        Hook for component-specific cleanup after the event loop exits.

        The cleanup behavior defined here will still run on the component's thread.
        Override in subclasses as needed.
        The default implementation is a no-op.
        """
        pass

    @abstractmethod
    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Process a single event message.

        Subclasses must implement this to define their event handling logic.
        """
        ...


class ConnectableSubscriberBase(SubscriberBase):
    """
    Abstract base class for system components that manage an external connection.

    Connects once the instance is fully initialized, before its thread starts, and
    disconnects after teardown.
    Subclasses must implement `._connect` and `._disconnect`.
    """

    def _post_init_hook(self) -> None:
        """
        Connect, then start the event loop thread.
        """
        self._connect()
        super()._post_init_hook()

    @abstractmethod
    def _connect(self) -> None:
        """
        Called to establish a connection to an external API.
        Subclasses must implement it.
        """
        ...

    @abstractmethod
    def _disconnect(self) -> None:
        """
        Close the connection to the external API.
        Subclasses must implement it.
        """
        ...

    def _event_loop(self) -> None:
        """
        Run the event loop, then call `._disconnect`, even if the event loop raised.
        """
        try:
            super()._event_loop()
        finally:
            self._disconnect()
