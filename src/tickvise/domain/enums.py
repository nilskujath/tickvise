"""
Enumerations for concepts of the trading domain.
"""

from enum import Enum


class TradeSide(Enum):
    """
    Enumeration of possible trade directions.

    `TradeSide` specifies the direction of change applied to the (net)
    [`SignedPositionSize`](types.md#tickvise.domain.types.SignedPositionSize) from the
    perspective of the trading account.
    """

    BUY = "BUY"
    SELL = "SELL"


class PositionSide(Enum):
    """
    Enumeration of the possible sides (long vs. short) of a position.

    A `LONG` position has a positive
    [`SignedPositionSize`](types.md#tickvise.domain.types.SignedPositionSize).

    A `SHORT` position has a negative
    [`SignedPositionSize`](types.md#tickvise.domain.types.SignedPositionSize).
    """

    LONG = "LONG"
    SHORT = "SHORT"


class TimeUnit(Enum):
    """
    Enumeration of time units recognized by the system (primarily used to define bar
    aggregation period units).
    """

    SECOND = "SECOND"
    MINUTE = "MINUTE"
    HOUR = "HOUR"


class OptionRight(Enum):
    """
    Enumeration of option contract rights.

    A `CALL` gives the buyer the right to buy the underlying at the strike price,
    and obliges the seller to sell at that price if exercised.

    A `PUT` gives the buyer the right to sell the underlying at the strike price,
    and obliges the seller to buy at that price if exercised.
    """

    CALL = "CALL"
    PUT = "PUT"
