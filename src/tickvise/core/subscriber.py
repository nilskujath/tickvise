"""
Base classes for event-driven system components.
"""

# fmt: off
from abc            import ABC, ABCMeta, abstractmethod
from logging        import getLogger
from queue          import SimpleQueue
from threading      import Thread
from traceback      import format_exc
from typing         import Any
# fmt: on


# fmt: off
from .eventbus  import EventBus
from .events    import EventMessageBase, ShutdownDecided
from .types     import Reason
# fmt: on


logger = getLogger(__name__)


class _PostInitHookMeta(ABCMeta):
    """
    Metaclass that, upon instantiation of a class that uses it, calls `_post_init_hook`
    on the newly created instance after the entire `__init__` chain has completed.

    Classes using this metaclass are expected to implement a `_post_init_hook` method
    (see `HasPostInitHook` base class).
    A `TypeError` is raised at instantiation time if the method is missing.
    """

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        """
        Override of the default class instantiation.

        Runs the entire `__init__` chain, then calls `_post_init_hook` before
        returning the fully initialized instance.

        If the `__init__` chain raises, `_on_init_failure` is called on the partially
        initialized instance before the exception is re-raised.
        """
        # Instantiation is spelled out (instead of `super().__call__`), so that the
        # instance is at hand if `__init__` raises
        new_class: Any = (
            cls  # typed as `Any`: mypy reads `cls.__new__` as the metaclass's
        )
        instance = new_class.__new__(new_class, *args, **kwargs)
        try:
            instance.__init__(*args, **kwargs)
        except BaseException:
            on_init_failure = getattr(instance, "_on_init_failure", None)
            if on_init_failure is not None:
                on_init_failure()
            raise
        hook = getattr(instance, "_post_init_hook", None)
        if hook is None:
            raise TypeError(
                f"{cls.__name__} uses PostInitHookMeta but does not implement a "
                f"_post_init_hook method. Consider inheriting from HasPostInitHook, "
                f"which enforces this via @abstractmethod."
            )
        hook()
        return instance


class HasPostInitHook(ABC, metaclass=_PostInitHookMeta):
    """
    Base class for classes that need a hook called after the entire `__init__`
    chain has completed.
    Subclasses must implement `_post_init_hook`.

    Uses `PostInitHookMeta` as its metaclass to automatically call the hook after
    the entire `__init__` chain has completed.
    """

    @abstractmethod
    def _post_init_hook(self) -> None:
        """
        Abstract method that must be implemented by subclasses to define any actions
        that should happen directly after the class instance is fully initialized.

        Called automatically by the metaclass `PostInitHookMeta` after the entire
        `__init__` chain has completed.
        """
        ...

    def _on_init_failure(self) -> None:
        """
        Hook called on the partially initialized instance if its `__init__` chain
        raises, before the exception propagates to the caller.

        Called from within the `except` block, so `traceback.format_exc()` returns the
        traceback of the exception.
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

    def __init__(self, event_bus: EventBus) -> None:
        """
        Subscribes to the event message types set via `SUBSCRIBE_TO` with the event bus
        instance given as an argument.

        Every component is automatically subscribed to receive
        `ShutdownDecided` event messages.
        """
        self._event_bus: EventBus = event_bus
        self._queue: SimpleQueue[EventMessageBase] = SimpleQueue()
        self._event_loop_thread = Thread(target=self._run, name=type(self).__name__)
        self._event_bus.subscribe(self, *self.SUBSCRIBE_TO, ShutdownDecided)

    def _post_init_hook(self) -> None:
        """
        Start the event loop thread after the full `__init__` chain has completed.
        """
        self._event_loop_thread.start()

    def _on_init_failure(self) -> None:
        """
        Shut the system down if this component's `__init__` chain raises.

        Components constructed before this one have already started their threads,
        which would otherwise wait for event messages forever and keep the process
        from exiting.
        """
        event_bus: EventBus | None = getattr(self, "_event_bus", None)
        if event_bus is None:  # failed before subscribing to an event bus
            return
        event_bus.publish(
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
        Implementation of the `SubscriberLike` `.receive` protocol method.

        The caller is only blocked for the duration of a `SimpleQueue.put` call.
        The actual processing happens on this component's own thread via the
        `._event_loop`.
        """
        self._queue.put(event_message)

    def emit(self, event_message: EventMessageBase) -> None:
        """
        Convenience wrapper for publishing an event message through the same event
        bus instance this component subscribes to for receiving event messages.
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
        Hook for component-specific cleanup after the event loop in the `._event_loop`
        method exits.

        The cleanup behavior defined here will still run on the component's thread.
        Override in subclasses as needed.
        The default implementation is a no-op.
        """
        pass

    @abstractmethod
    def _on_event(self, event_message: EventMessageBase) -> None:
        """
        Called to process a single event message. Subclasses must implement this
        to define their event handling logic.

        The recommended pattern for implementing this method is to use a match-case
        statement that routes each event message type to a dedicated handler method,
        such that this method only serves as a clean dispatch hub to keep code
        maintainable.
        """
        ...


class ConnectableSubscriberBase(SubscriberBase):
    """
    Abstract base class for system components that react to event messages and
    manage an external connection.

    Connects during initialization (after subscribing to the event bus) and disconnects
    during teardown.
    Subclasses must implement `._connect` and `._disconnect`.
    """

    def __init__(self, event_bus: EventBus) -> None:
        """
        Subscribe to the event bus, then establish the external connection.
        """
        super().__init__(event_bus)
        self._connect()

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
        Wraps the parent event loop in a `try/finally` to guarantee that `._disconnect`
        is called after the event loop exits, even if it terminates due to an unhandled
        exception.
        """
        try:
            super()._event_loop()
        finally:
            self._disconnect()
