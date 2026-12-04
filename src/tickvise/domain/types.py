"""
Types for concepts of the trading domain.

Concepts represented by a single value are defined as `NewType`s, concepts with a closed
set of possible values as `Enum`s, and concepts made up of several values as
`NamedTuple`s.

In this way type checkers reject a value of one concept where another is expected (or a
value in the wrong form), and function signatures and dataclass fields are
self-documenting.
"""

from datetime import date, datetime
from enum import Enum
from typing import NamedTuple, NewType
from uuid import UUID

MonetaryAmount = NewType("MonetaryAmount", float)
"""
Monetary amount as supplied by users and external APIs.

The currency is not part of the value and must be known from context (e.g., the
currency of the instrument the amount relates to).

Encoded as
[`EncodedMonetaryAmount`](types.md#tickvise.domain.types.EncodedMonetaryAmount) via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.domain.encodings.MONETARY_AMOUNT_ENCODING).

Example:
    `MonetaryAmount(1.24)`
"""


EncodedMonetaryAmount = NewType("EncodedMonetaryAmount", int)
"""
Monetary amount in fixed-point representation, stored as an `int`.

Integer arithmetic keeps sums of amounts (e.g., PnL over many roundtrips minus their
costs) exact.

The currency is not part of the value and must be known from context (e.g., the
currency of the instrument the amount relates to).

Converted to and from a
[`MonetaryAmount`](types.md#tickvise.domain.types.MonetaryAmount) via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.domain.encodings.MONETARY_AMOUNT_ENCODING).

Example:
    `EncodedMonetaryAmount(1_240_000_000)` for a monetary amount of 1.24.
"""


Price = NewType("Price", float)
"""
Price as supplied by users and external APIs.

Encoded as [`EncodedPrice`](types.md#tickvise.domain.types.EncodedPrice) via
[`PRICE_ENCODING`](encodings.md#tickvise.domain.encodings.PRICE_ENCODING).

Example:
    `Price(20000.25)`
"""


EncodedPrice = NewType("EncodedPrice", int)
"""
Price in fixed-point representation, stored as an `int`.

Integer arithmetic is deterministic and avoids the rounding errors inherent to
floating-point representation of decimal prices.

Converted to and from a [`Price`](types.md#tickvise.domain.types.Price) via
[`PRICE_ENCODING`](encodings.md#tickvise.domain.encodings.PRICE_ENCODING).

Example:
    `EncodedPrice(20_000_250_000_000)` for a price of 20000.25.
"""


Timestamp = NewType("Timestamp", datetime)
"""
Point in time as a timezone-aware `datetime`.

Encoded as [`EncodedTimestamp`](types.md#tickvise.domain.types.EncodedTimestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.domain.encodings.TIMESTAMP_ENCODING).

Example:
    `Timestamp(datetime(2025, 9, 19, 13, 30, tzinfo=timezone.utc))`
"""


EncodedTimestamp = NewType("EncodedTimestamp", int)
"""
Nanoseconds since UTC Unix epoch stored as an `int`.

Converted to and from a [`Timestamp`](types.md#tickvise.domain.types.Timestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.domain.encodings.TIMESTAMP_ENCODING).

Example:
    `EncodedTimestamp(1_758_288_600_000_000_000)` for 2025-09-19 13:30 UTC.
"""


Multiplier = NewType("Multiplier", int)
"""
Positive integer scaling factor (e.g., bar period multiplier, contract point
multiplier).

Example:
    `Multiplier(2)` for the contract point multiplier of MNQ.
"""


Quantity = NewType("Quantity", int)
"""
Unsigned quantity assigned to an order request or fill confirmation.

`Quantity` is always a positive value; the direction is conveyed via the
[`TradeSide`](types.md#tickvise.domain.types.TradeSide) enum.

Example:
    `Quantity(3)` for three contracts.
"""


SignedPositionSize = NewType("SignedPositionSize", int)
"""
Position size represented by a (signed) `int`.

Positive sign corresponds to a net long position; negative sign to a net short
position; zero corresponds to a flattened (no) position.

Example:
    `SignedPositionSize(-2)` for a short position of two contracts.
"""


Volume = NewType("Volume", int)
"""
Number of contracts or shares traded during a bar or other aggregation period.

Example:
    `Volume(1_250)`
"""


BrokerFillId = NewType("BrokerFillId", str)
"""
Identifier of a fill assigned by the broker (e.g., the execution ID of Interactive
Brokers), kept for reconciliation with the broker's records.

Example:
    `BrokerFillId("0000e0d5.6578a1b2.01.01")` for an execution ID of Interactive
    Brokers.
"""


Currency = NewType("Currency", str)
"""
ISO 4217 currency code.

Example:
    `Currency("USD")`
"""


DataSource = NewType("DataSource", str)
"""
Identifier for the origin of market data (e.g., information about datafeed provider
and exchange).

Example:
    `DataSource("Databento")`
"""


Exchange = NewType("Exchange", str)
"""
Identifier for an exchange or trading venue.

Example:
    `Exchange("CME")`
"""


ExpirationDate = NewType("ExpirationDate", date)
"""
Expiration or last trade date of a derivative contract.

Example:
    `ExpirationDate(date(2025, 9, 19))` for September 19, 2025.
"""


FillId = NewType("FillId", UUID)
"""
Unique system-internal identifier for a fill.

Example:
    `FillId(uuid4())`
"""


OrderId = NewType("OrderId", UUID)
"""
Unique system-internal identifier for an order.

Example:
    `OrderId(uuid4())`
"""


Ticker = NewType("Ticker", str)
"""
Exchange-assigned short code for a tradable instrument.

Example:
    `Ticker("AAPL")`
"""


IndicatorName = NewType("IndicatorName", str)
"""
Unique identifier for an indicator instance, ideally including its configuration
parameters.
Used as a dictionary key for indicator registration and lookup.

Example:
    `IndicatorName("SMA (20, Close)")`
"""


IndicatorValue = NewType("IndicatorValue", float)
"""
Scalar result of an indicator computation for a single bar of market data.

Example:
    `IndicatorValue(54.2)`
"""


Reason = NewType("Reason", str)
"""
Human-readable explanation for a system action that is delivered via an event message.

Example:
    `Reason("end of historical data (600 bars emitted)")`
"""


class TradeSide(Enum):
    """
    Enumeration of possible trade directions.

    `TradeSide` specifies the direction of change applied to the (net)
    [`SignedPositionSize`](types.md#tickvise.domain.types.SignedPositionSize) from the
    perspective of the trading account.

    Example:
        `TradeSide.SELL` for an order that reduces a long position or opens or adds to a
        short position.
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

    Example:
        `PositionSide.SHORT` for a position with a
        [`SignedPositionSize`](types.md#tickvise.domain.types.SignedPositionSize) of -2.
    """

    LONG = "LONG"
    SHORT = "SHORT"


class TimeUnit(Enum):
    """
    Enumeration of time units recognized by the system (primarily used to define bar
    aggregation period units).

    Example:
        `TimeUnit.MINUTE` as the time unit of 5-minute bars.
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

    Example:
        `OptionRight.CALL` for a call option on MNQ futures.
    """

    CALL = "CALL"
    PUT = "PUT"


class BarInterval(NamedTuple):
    """
    Value type that represents a bar aggregation period as a time unit and a multiplier.

    Parameters:
        time_unit:
            The time unit of the aggregation period.
        multiplier:
            Number of time units per bar.

    Example:
        `BarInterval(TimeUnit.MINUTE, Multiplier(5))` for 5-minute bars.
    """

    time_unit: TimeUnit
    multiplier: Multiplier = Multiplier(1)


class IndicatorReading(NamedTuple):
    """
    A single indicator computation result paired with its scale information.

    Parameters:
        value:
            The computed indicator value.
        is_scaled:
            `True` if the value is in the same scale as price data.

    Example:
        `IndicatorReading(IndicatorValue(54.2), is_scaled=False)`
    """

    value: IndicatorValue
    is_scaled: bool


class Position(NamedTuple):
    """
    A value type that represents a non-flat position.

    The cost basis follows weighted average accounting: each fill's price is weighted
    by its quantity to produce a single blended entry price for the position.
    The alternative would have been to use FIFO (first-in-first-out) accounting, where
    each unit retains its original entry price and partial exits close the oldest units
    first.
    Weighted average was chosen because it requires only a single value instead of a
    queue of individual lots, it matches how most brokers report cost basis,
    and it is sufficient for strategies that only need to know the aggregate position's
    breakeven price rather than the profitability of individual lots (which might be
    important for strategies that work with partial exits).

    Parameters:
        size:
            Signed position size; positive for long, negative for short.
        cost_basis:
            Weighted average entry price per unit of the position.

    Example:
        `Position(SignedPositionSize(-2), PRICE_ENCODING.encode(Price(20000.25)))`
        for a short position of two contracts at a cost basis of 20000.25.

    Implementation Note:
        A flat position (no position held) is represented by the absence of an entry,
        not by a position with a size of 0 in the parts of the system concerned with
        positions.

        Strategies that require lot-level accounting (e.g., for selective partial exits
        or FIFO-based PnL attribution) can build their own lot tracking from the
        individual
        [`Fill`](events.md#tickvise.domain.events.DomainEvents.Fill)
        events they receive.

        However, lot-level state is not restored on reconnect in our system:
        While broker APIs may offer recent fill history, this history is usually
        limited in time range and cannot reliably cover positions held across days or
        weeks.
        Rather than providing lot-level state that is silently incomplete, the system
        restores only the aggregate position, which is always correct and complete.
        Strategies that rely on lot-level tracking should persist and restore
        that state independently, taking into account that this makes the system more
        fragile.
    """

    size: SignedPositionSize
    cost_basis: EncodedPrice
