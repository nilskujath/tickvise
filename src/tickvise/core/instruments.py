"""
Data structures for specifying tradable instruments.
"""

from dataclasses import dataclass, field

from .types import (
    Ticker,
    Exchange,
    Currency,
    ContractMultiplier,
    ExpirationDate,
)


@dataclass(frozen=True, kw_only=True)
class InstrumentBase:
    """
    Base class for all data structures used to specify tradable instruments.

    Two specifications are equal (and have the same hash) if their identifying fields
    are equal. `currency` and `multiplier` are not identifying, since they follow from
    the instrument, and are therefore excluded from comparison and hashing.
    """

    # fmt: off
    ticker:     Ticker
    exchange:   Exchange
    currency:   Currency   = field(compare=False)
    multiplier: ContractMultiplier = field(compare=False)
    # fmt: on

    @property
    def label(self) -> str:
        """
        Short human-readable name of the instrument (e.g., for chart titles), made up of
        its identifying fields; by default, its ticker and exchange.
        """
        return f"{self.ticker} {self.exchange}"


@dataclass(frozen=True, kw_only=True)
class Equity(InstrumentBase):
    """
    An equity instrument (e.g., common stock, preferred stock, ETFs, ADRs, REITs,
    et cetera).

    `exchange` is the primary exchange the equity security is listed on, not the venue
    orders are routed to.
    `multiplier` is always 1, since the price is quoted per share, and is therefore not
    a constructor parameter.

    Example:
        ```python
        Equity(
            ticker=Ticker("SPY"),
            exchange=Exchange("ARCA"),
            currency=Currency("USD"),
        )
        ```
    """

    multiplier: ContractMultiplier = field(
        default=ContractMultiplier(1), init=False, compare=False
    )


@dataclass(frozen=True, kw_only=True)
class Future(InstrumentBase):
    """
    A futures contract.

    `ticker` is the short code of the futures product (e.g., `MNQ`), not of a single
    contract; the contract is identified together with `exchange` and `expiry`.

    Example:
        ```python
        Future(
            ticker=Ticker("MNQ"),
            exchange=Exchange("CME"),
            currency=Currency("USD"),
            expiry=ExpirationDate(date(2024, 12, 20)),
            multiplier=ContractMultiplier(2),
        )
        ```
    """

    expiry: ExpirationDate

    @property
    def label(self) -> str:
        """
        Short human-readable name of the futures contract (e.g., for chart titles),
        made up of its identifying fields: its ticker, its exchange, and its
        expiration date in ISO 8601 format.
        """
        return f"{super().label} {self.expiry.isoformat()}"
