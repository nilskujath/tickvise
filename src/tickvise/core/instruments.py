"""
Dataclasses that represent tradable instruments.
"""

from dataclasses import dataclass, field

from .types import (
    Ticker,
    Exchange,
    Currency,
    ContractMultiplier,
    ExpirationDate,
    Price,
)


@dataclass(frozen=True, kw_only=True)
class InstrumentBase:
    """
    Base class for all dataclasses that represent tradable instruments.

    Instruments are compared and hashed by their identifying fields only, since they
    serve as dict keys and set members (e.g., positions per instrument); `currency`,
    `multiplier` and `tick_size` describe an instrument but don't identify it, so they
    are left out.
    """

    # fmt: off
    ticker:     Ticker
    exchange:   Exchange
    currency:   Currency           = field(compare=False)
    multiplier: ContractMultiplier = field(compare=False)
    tick_size:  Price              = field(compare=False)
    """
    Minimum distance between two prices of the instrument (e.g., 0.25 for MNQ).
    """
    # fmt: on

    def __str__(self) -> str:
        """
        Return the short human-readable name of the instrument (e.g., for chart titles).

        Made up of its identifying fields; by default, its ticker and exchange.
        """
        return f"{self.ticker} {self.exchange}"


@dataclass(frozen=True, kw_only=True)
class Equity(InstrumentBase):
    """
    An equity instrument (e.g., a stock, ETF, ADR, or REIT).

    `exchange` is the primary exchange the equity security is listed on, not the venue
    orders are routed to.

    ??? example

        ```python
        from tickvise.core.instruments import Equity
        from tickvise.core.types import Currency, Exchange, Price, Ticker

        Equity(
            ticker=Ticker("SPY"),
            exchange=Exchange("ARCA"),
            currency=Currency("USD"),
            tick_size=Price(0.01),
        )
        ```
    """

    multiplier: ContractMultiplier = field(
        default=ContractMultiplier(1), init=False, compare=False
    )
    """
    Always 1, since the price is quoted per share; not a constructor parameter.
    """


@dataclass(frozen=True, kw_only=True)
class Future(InstrumentBase):
    """
    A futures contract.

    `ticker` is the short code of the futures product (e.g., `MNQ`), not of a single
    contract; the contract is identified together with `exchange` and `expiry`.

    ??? example

        ```python
        from datetime import date

        from tickvise.core.instruments import Future
        from tickvise.core.types import (
            ContractMultiplier,
            Currency,
            Exchange,
            ExpirationDate,
            Price,
            Ticker,
        )

        Future(
            ticker=Ticker("MNQ"),
            exchange=Exchange("CME"),
            currency=Currency("USD"),
            expiry=ExpirationDate(date(2024, 12, 20)),
            multiplier=ContractMultiplier(2),
            tick_size=Price(0.25),
        )
        ```
    """

    expiry: ExpirationDate

    def __str__(self) -> str:
        """
        Return the short human-readable name of the contract (e.g., for chart titles).

        Made up of its identifying fields: its ticker, its exchange, and its expiration
        date in ISO 8601 format.
        """
        return f"{super().__str__()} {self.expiry.isoformat()}"
