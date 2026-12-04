"""
Types for concepts of the trading domain.

Concepts represented by a single value are defined via `NewType`; concepts made up of
several values are implemented as `NamedTuple`s.

In this way mypy rejects a value of one concept (or of the other form of an encoded
concept) where another is expected, and function signatures and dataclass fields are
self-documenting.
"""

from datetime import date, datetime
from typing import NamedTuple, NewType
from uuid import UUID

from .enums import TimeUnit

MonetaryAmount = NewType("MonetaryAmount", float)
"""
Monetary amount as supplied by users and external APIs (e.g., `MonetaryAmount(1.24)`).

The currency is not part of the value and must be known from context (e.g., the
currency of the instrument the amount relates to).

Encoded as
[`EncodedMonetaryAmount`](types.md#tickvise.domain.types.EncodedMonetaryAmount) via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.domain.encodings.MONETARY_AMOUNT_ENCODING).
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
"""


Price = NewType("Price", float)
"""
Price as supplied by users and external APIs (e.g., `Price(20000.25)`).

Encoded as [`EncodedPrice`](types.md#tickvise.domain.types.EncodedPrice) via
[`PRICE_ENCODING`](encodings.md#tickvise.domain.encodings.PRICE_ENCODING).
"""


EncodedPrice = NewType("EncodedPrice", int)
"""
Price in fixed-point representation, stored as an `int`.

Integer arithmetic is deterministic and avoids the rounding errors inherent to
floating-point representation of decimal prices.

Converted to and from a [`Price`](types.md#tickvise.domain.types.Price) via
[`PRICE_ENCODING`](encodings.md#tickvise.domain.encodings.PRICE_ENCODING).
"""


Timestamp = NewType("Timestamp", datetime)
"""
Point in time as a timezone-aware `datetime`.

Encoded as [`EncodedTimestamp`](types.md#tickvise.domain.types.EncodedTimestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.domain.encodings.TIMESTAMP_ENCODING).
"""


EncodedTimestamp = NewType("EncodedTimestamp", int)
"""
Nanoseconds since UTC Unix epoch stored as an `int`.

Converted to and from a [`Timestamp`](types.md#tickvise.domain.types.Timestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.domain.encodings.TIMESTAMP_ENCODING).
"""


Multiplier = NewType("Multiplier", int)
"""
Positive integer scaling factor (e.g., bar period multiplier, contract point
multiplier).
"""


Quantity = NewType("Quantity", int)
"""
Unsigned quantity assigned to an order request or fill confirmation.

`Quantity` is always a positive value; the direction is conveyed via the
[`TradeSide`](enums.md#tickvise.domain.enums.TradeSide) enum.
"""


SignedPositionSize = NewType("SignedPositionSize", int)
"""
Position size represented by a (signed) `int`.

Positive sign corresponds to a net long position; negative sign to a net short
position; zero corresponds to a flattened (no) position.
"""


Volume = NewType("Volume", int)
"""
Number of contracts or shares traded during a bar or other aggregation period.
"""


BrokerFillId = NewType("BrokerFillId", str)
"""
Identifier of a fill assigned by the broker (e.g., the execution ID of Interactive
Brokers), kept for reconciliation with the broker's records.
"""


Currency = NewType("Currency", str)
"""
ISO 4217 currency code (e.g., `"USD"`, `"EUR"`).
"""


DataSource = NewType("DataSource", str)
"""
Identifier for the origin of market data (e.g., information about datafeed provider
and exchange).
"""


Exchange = NewType("Exchange", str)
"""
Identifier for an exchange or trading venue (e.g., `"CME"`, `"NASDAQ"`, `"SMART"`).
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
"""


OrderId = NewType("OrderId", UUID)
"""
Unique system-internal identifier for an order.
"""


Ticker = NewType("Ticker", str)
"""
Exchange-assigned short code for a tradable instrument (e.g., `"MNQ"`, `"AAPL"`).
"""


IndicatorName = NewType("IndicatorName", str)
"""
Unique identifier for an indicator instance, ideally including its configuration
parameters.
Used as a dictionary key for indicator registration and lookup (e.g., `"SMA(20)"`,
`"RSI(14)"`, `"BollingerUpper(20, 2.0)"`).
"""


IndicatorValue = NewType("IndicatorValue", float)
"""
Scalar result of an indicator computation for a single bar of market data.
"""


Reason = NewType("Reason", str)
"""
Human-readable explanation for a system action that is delivered via an event message.
"""


class BarInterval(NamedTuple):
    """
    Value type that represents a bar aggregation period as a time unit and a multiplier
    (e.g., 5-minute bars would be represented as `BarInterval(TimeUnit.MINUTE, 5)`).

    Parameters:
        time_unit:
            The time unit of the aggregation period.
        multiplier:
            Number of time units per bar.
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

    # fmt: off
    size:       SignedPositionSize
    cost_basis: EncodedPrice
    # fmt: on
