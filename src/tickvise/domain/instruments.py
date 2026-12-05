"""
Data structures for specifying tradable instruments.
"""

from dataclasses import dataclass, field

from .types import (
    Ticker,
    Exchange,
    Currency,
    Multiplier,
    ExpirationDate,
)


@dataclass(frozen=True, kw_only=True)
class InstrumentBase:
    """
    Base class for all data structures used to specify tradable instruments.

    Two specifications are equal (and have the same hash) if their identifying fields
    are equal. `currency` and `multiplier` are not identifying, since they follow from
    the instrument, and are therefore excluded from comparison and hashing.

    Parameters:
        ticker:
            Exchange-assigned short code for the instrument.
        exchange:
            Exchange or trading venue the instrument is listed on.
        currency:
            Currency the instrument is denominated in.
        multiplier:
            How much one point of price movement of one unit of the instrument is
                worth in the instrument's currency.
    """

    # fmt: off
    ticker:     Ticker
    exchange:   Exchange
    currency:   Currency   = field(compare=False)
    multiplier: Multiplier = field(compare=False)
    # fmt: on

    @property
    def label(self) -> str:
        """
        Short human-readable name of the instrument (e.g., for chart titles), made up of
        its identifying fields; by default, its ticker and exchange.
        """
        return f"{self.ticker} {self.exchange}"


class Instrument:
    """
    Namespace class for concrete instrument types.
    """

    @dataclass(frozen=True, kw_only=True)
    class Equity(InstrumentBase):
        """
        An equity instrument (e.g., common stock, preferred stock, ETFs, ADRs, REITs,
        et cetera).

        Parameters:
            ticker:
                Exchange-assigned short code for the equity security.
            exchange:
                Primary exchange the equity security is listed on (not the venue orders
                    are routed to).
            currency:
                Currency the equity security is denominated in.

        Attributes:
            multiplier:
                How much one point of price movement of one share is worth in its
                    currency.
                Always 1, since the price is quoted per share; therefore not a
                    constructor parameter.

        Example:
            ```python
            Instrument.Equity(
                ticker=Ticker("SPY"),
                exchange=Exchange("ARCA"),
                currency=Currency("USD"),
            )
            ```
        """

        multiplier: Multiplier = field(default=Multiplier(1), init=False, compare=False)

    @dataclass(frozen=True, kw_only=True)
    class Future(InstrumentBase):
        """
        A futures contract.

        Parameters:
            ticker:
                Exchange-assigned short code for the futures product (e.g., `MNQ`), not
                    for a single contract; the contract is identified together with
                    `exchange` and `expiry`.
            exchange:
                Exchange the futures contract is listed on.
            currency:
                Currency the futures contract is denominated in.
            expiry:
                The futures contract's expiration date.
            multiplier:
                How much one point of price movement of one futures contract is worth
                    in its currency.
                Set by the contract specification (e.g., 2 for MNQ, 50 for ES).

        Example:
            ```python
            Instrument.Future(
                ticker=Ticker("MNQ"),
                exchange=Exchange("CME"),
                currency=Currency("USD"),
                expiry=ExpirationDate(date(2024, 12, 20)),
                multiplier=Multiplier(2),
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
