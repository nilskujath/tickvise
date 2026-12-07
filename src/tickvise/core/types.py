"""
Types for concepts of the trading domain.

Concepts represented by a single value are defined as `NewType`s and concepts with a
closed set of possible values as `Enum`s.

In this way type checkers reject a value of one concept where another is expected (or a
value in the wrong form), and function signatures and dataclass fields are
self-documenting.
"""

from datetime import date, datetime, timedelta
from enum import Enum
from typing import NewType
from uuid import UUID

MonetaryAmount = NewType("MonetaryAmount", float)
"""
Monetary amount as supplied by users and external APIs.

The currency is not part of the value and must be known from context (e.g., the
currency of the instrument the amount relates to).

Encoded as
[`EncodedMonetaryAmount`](encodings.md#tickvise.core.encodings.EncodedMonetaryAmount)
via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.core.encodings.MONETARY_AMOUNT_ENCODING).
"""


Price = NewType("Price", float)
"""
Price as supplied by users and external APIs.

Encoded as [`EncodedPrice`](encodings.md#tickvise.core.encodings.EncodedPrice) via
[`PRICE_ENCODING`](encodings.md#tickvise.core.encodings.PRICE_ENCODING).
"""


Timestamp = NewType("Timestamp", datetime)
"""
Point in time as a timezone-aware `datetime`.

Encoded as
[`EncodedTimestamp`](encodings.md#tickvise.core.encodings.EncodedTimestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.core.encodings.TIMESTAMP_ENCODING).
"""


Multiplier = NewType("Multiplier", int)
"""
How much one point of price movement of one unit of an instrument is worth in the
instrument's currency (e.g., 2 for MNQ, 50 for ES).
"""


BarInterval = NewType("BarInterval", timedelta)
"""
Length of the aggregation period of a bar.
"""


Quantity = NewType("Quantity", int)
"""
Unsigned quantity assigned to an order request or fill confirmation.

`Quantity` is always a positive value; the direction is conveyed via the
[`TradeSide`](types.md#tickvise.core.types.TradeSide) enum.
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


TradeSize = NewType("TradeSize", int)
"""
Number of contracts or shares exchanged in a single trade.
"""


BidSize = NewType("BidSize", int)
"""
Number of contracts or shares displayed at the best bid, summed over all resting buy
orders at that price.

Hidden quantities (e.g., the undisplayed part of an iceberg order) are not included.
"""


AskSize = NewType("AskSize", int)
"""
Number of contracts or shares displayed at the best ask, summed over all resting sell
orders at that price.

Hidden quantities (e.g., the undisplayed part of an iceberg order) are not included.
"""


BrokerFillId = NewType("BrokerFillId", str)
"""
Identifier of a fill assigned by the broker (e.g., the execution ID of Interactive
Brokers), kept for reconciliation with the broker's records.
"""


Currency = NewType("Currency", str)
"""
ISO 4217 currency code.
"""


DataSource = NewType("DataSource", str)
"""
Identifier for the origin of market data (e.g., information about datafeed provider
and exchange).
"""


Exchange = NewType("Exchange", str)
"""
Identifier for an exchange or trading venue.
"""


ExpirationDate = NewType("ExpirationDate", date)
"""
Expiration or last trade date of a derivative contract.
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
Exchange-assigned short code for a tradable instrument.
"""


IndicatorName = NewType("IndicatorName", str)
"""
Unique identifier for an indicator instance, ideally including its configuration
parameters.
Used as a dictionary key for indicator registration and lookup.
"""


IndicatorValue = NewType("IndicatorValue", float)
"""
Scalar result of an indicator computation for a single bar of market data.
"""


Reason = NewType("Reason", str)
"""
Human-readable explanation for a system action that is delivered via an event message.
"""


class TradeSide(Enum):
    """
    Enumeration of possible trade directions.

    `TradeSide` specifies the direction of change applied to the (net)
    [`SignedPositionSize`](types.md#tickvise.core.types.SignedPositionSize) from the
    perspective of the trading account.
    """

    BUY = "BUY"
    SELL = "SELL"


class AggressorSide(Enum):
    """
    Enumeration of the possible sides of the incoming order that initiated a trade.

    Unlike [`TradeSide`](types.md#tickvise.core.types.TradeSide), `AggressorSide`
    describes the market, not the trading account.
    """

    BUY = "BUY"
    SELL = "SELL"


class PositionSide(Enum):
    """
    Enumeration of the possible sides (long vs. short) of a position.

    A `LONG` position has a positive
    [`SignedPositionSize`](types.md#tickvise.core.types.SignedPositionSize).

    A `SHORT` position has a negative
    [`SignedPositionSize`](types.md#tickvise.core.types.SignedPositionSize).
    """

    LONG = "LONG"
    SHORT = "SHORT"


class MarketDataType(Enum):
    """
    Enumeration of the market data event types a datafeed can stream.
    """

    BAR = "BAR"
    TRADE = "TRADE"
    QUOTE = "QUOTE"
