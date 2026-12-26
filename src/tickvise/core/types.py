"""
Types for concepts of the trading domain.

`Enum`s define types with a closed set of possible values, `NewType`s define types which
accept any value of their underlying (aliased) type but keep it semantically distinct
from other concepts using the same underlying built-in type.
"""

from datetime import date, datetime, timedelta
from enum import Enum
from typing import NewType
from uuid import UUID


class TradeSide(Enum):
    """
    Possible sides of an order or fill.

    `TradeSide` specifies the direction of change applied to a (net)
    [`SignedPositionSize`](types.md#tickvise.core.types.SignedPositionSize) from the
    perspective of the trading account.
    """

    BUY = "BUY"
    SELL = "SELL"


class AggressorSide(Enum):
    """
    Possible sides of the liquidity-taking order for trades on the market.

    Every trade has a buyer and a seller; the aggressor is the one whose incoming order
    crossed the spread and matched a resting order. `BUY` means an incoming buy order
    took a resting offer, `SELL` means an incoming sell order hit a resting bid.
    This is useful information for differentiating buying vs. selling pressure when
    looking at trades.
    """

    BUY = "BUY"
    SELL = "SELL"


MonetaryAmount = NewType("MonetaryAmount", float)
"""
Amount of money (e.g., commission, cost, PnL) as supplied by users and external APIs.

Its currency is given by context, e.g., the instrument it belongs to.

Encoded as
[`EncodedMonetaryAmount`](encodings.md#tickvise.core.encodings.EncodedMonetaryAmount)
via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.core.encodings.MONETARY_AMOUNT_ENCODING).
"""


Price = NewType("Price", float)
"""
Price of an instrument as supplied by users and external APIs.

A price is not an amount of money.
It is instead quoted on the instrument's own scale (e.g., index points for MNQ), and
the instrument's multiplier states the monetary value of one unit.

Encoded as
[`EncodedPrice`](encodings.md#tickvise.core.encodings.EncodedPrice) via
[`PRICE_ENCODING`](encodings.md#tickvise.core.encodings.PRICE_ENCODING).
"""


Timestamp = NewType("Timestamp", datetime)
"""
Point in time as a timezone-aware `datetime`.

`datetime` resolves microseconds at most. This suffices for user-facing display and
input (e.g., replaying bars between two timestamps, stopping trading at a given time in
a strategy, etc.); internally, timestamps are encoded as
[`EncodedTimestamp`](encodings.md#tickvise.core.encodings.EncodedTimestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.core.encodings.TIMESTAMP_ENCODING), which
keeps nanosecond precision.

??? example

    ```python
    Timestamp(datetime(2024, 12, 20, 14, 30, 5, 123456, tzinfo=timezone.utc))
    #                                         s  µs
    Timestamp(datetime(2024, 12, 20, 8, 30, tzinfo=ZoneInfo("America/Chicago")))
    ```
"""


ContractMultiplier = NewType("ContractMultiplier", float)
"""
Contract point multiplier of an instrument.

How much one point of price movement of one unit of an instrument is worth in the
instrument's currency.
"""


TickSize = NewType("TickSize", float)
"""
Minimum price increment of an instrument.

Quoted on the instrument's own price scale (e.g., 0.25 index points for MNQ).
"""


BarInterval = NewType("BarInterval", timedelta)
"""
Length of the aggregation period of a bar.

??? example

    ```python
    BarInterval(timedelta(minutes=5))
    ```
"""


Quantity = NewType("Quantity", int)
"""
Number of contracts or shares of an order request or fill confirmation.

Never negative; the direction is conveyed by
[`TradeSide`](types.md#tickvise.core.types.TradeSide).
"""


SignedPositionSize = NewType("SignedPositionSize", int)
"""
Net position size of the trading account in an instrument.

Positive for a net long position, negative for a net short position, zero for no
position.
"""


Volume = NewType("Volume", int)
"""
Number of contracts or shares traded in the market during an aggregation period.
"""


TradeSize = NewType("TradeSize", int)
"""
Number of contracts or shares exchanged in a single trade in the market.
"""


BidSize = NewType("BidSize", int)
"""
Number of contracts or shares displayed at the best bid.

Summed over all resting buy orders at that price. Hidden quantities (e.g., the
undisplayed part of an iceberg order) are not included.
"""


AskSize = NewType("AskSize", int)
"""
Number of contracts or shares displayed at the best ask.

Summed over all resting sell orders at that price. Hidden quantities (e.g., the
undisplayed part of an iceberg order) are not included.
"""


BrokerFillId = NewType("BrokerFillId", str)
"""
Identifier the broker assigns to a fill (e.g., the execution ID of Interactive Brokers).

Kept for reconciliation with the broker's records.
"""


Currency = NewType("Currency", str)
"""
ISO 4217 currency code (e.g., `"USD"`).
"""


DataSource = NewType("DataSource", str)
"""
Provider that delivered a market data event (e.g., `"DATABENTO"`).
"""


Exchange = NewType("Exchange", str)
"""
Identifier for an exchange or trading venue (e.g., `"CME"`).
"""


ExpirationDate = NewType("ExpirationDate", date)
"""
Last trading day of a derivative contract.

??? example

    ```python
    ExpirationDate(date(2024, 12, 20))
    ```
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
Exchange-assigned short code for a tradable instrument (e.g., `"SPY"`).

For futures, the ticker is the product root (e.g., `"MNQ"`), not the code of an
individual contract (e.g., `"MNQZ4"`).
"""


Reason = NewType("Reason", str)
"""
Human-readable explanation for a system action that is delivered via an event message.
"""
