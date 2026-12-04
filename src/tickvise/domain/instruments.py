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
        Short human-readable name of the instrument (e.g., for chart titles).

        Example:
            `"SPY"` for an equity with the ticker `SPY`.
        """
        return self.ticker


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
                Exchange the equity security is listed on.
            currency:
                Currency the equity security is denominated in.
            multiplier:
                How much one point of price movement of one share is worth in its
                    currency.
                Always 1, since the price is quoted per share; not a constructor
                    parameter.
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
        """

        expiry: ExpirationDate

        @property
        def label(self) -> str:
            """
            Short human-readable name of the futures contract (e.g., for chart titles).

            Example:
                `"MNQ 2024-12-20"` for the MNQ contract expiring on December 20, 2024.
            """
            return f"{self.ticker} {self.expiry.isoformat()}"
