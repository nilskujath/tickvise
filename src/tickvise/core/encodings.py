"""
Encoded forms of the types of the trading domain and the encodings that convert between
the decoded and encoded forms.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Final, NewType

from .types import MonetaryAmount, Price, Timestamp


class EncodingBase[DecodedValueType, EncodedValueType](ABC):
    """
    Abstract base class for encodings.

    Encodings are correspondences between two representations of the same underlying
    value, which are called the decoded and the encoded form of this value.
    The decoded form of a value is interpreted by the general conventions of its type,
    whereas interpreting the encoded form requires an additional convention that its
    type does not express (e.g., a `datetime` object vs. an integer that is only read
    as a point in time under the convention that it counts the nanoseconds since the
    UTC Unix epoch).

    Subclasses must ensure that converting a value from either form to the other and
    back gives the same value, up to the precision of the less precise of the two forms.

    The base class is generic in the types of the two forms so that every concrete
    encoding declares them (e.g., `EncodingBase[datetime, int]`), which lets type
    checkers verify that its `encode` and `decode` take and return values of these
    types.
    Without type parameters, both methods would have to be annotated with `object`, and
    subclasses could not narrow them to the types they actually handle.

    Type Parameters:
        DecodedValueType:
            The type of the decoded form.
        EncodedValueType:
            The type of the encoded form.
    """

    @abstractmethod
    def encode(self, decoded: DecodedValueType) -> EncodedValueType:
        """
        Return the encoded form of a value given its decoded form.
        """
        ...

    @abstractmethod
    def decode(self, encoded: EncodedValueType) -> DecodedValueType:
        """
        Return the decoded form of a value given its encoded form.
        """
        ...


SCALING_FACTOR: Final[int] = 1_000_000_000
"""
Fixed-point scaling factor for `EncodedPrice` and `EncodedMonetaryAmount` values.

Prices and monetary amounts are stored as integers by multiplying the decimal value by
this factor.
Matches Databento's `FIXED_PRICE_SCALE` (1e9).
"""


EncodedPrice = NewType("EncodedPrice", int)
"""
Price in fixed-point representation, stored as an `int`.

Integer arithmetic is deterministic and avoids the rounding errors inherent to
floating-point representation of decimal prices.

Converted to and from a [`Price`](types.md#tickvise.core.types.Price) via
[`PRICE_ENCODING`](encodings.md#tickvise.core.encodings.PRICE_ENCODING).
"""


class PriceEncoding(EncodingBase[Price, EncodedPrice]):
    """
    Encoding of prices as fixed-point integers (see
    [`SCALING_FACTOR`](encodings.md#tickvise.core.encodings.SCALING_FACTOR)).
    """

    def encode(self, decoded: Price) -> EncodedPrice:
        """
        Return the price multiplied by `SCALING_FACTOR`, rounded to the nearest integer.
        """
        return EncodedPrice(round(decoded * SCALING_FACTOR))

    def decode(self, encoded: EncodedPrice) -> Price:
        """
        Return the encoded price divided by `SCALING_FACTOR`.
        """
        return Price(encoded / SCALING_FACTOR)


PRICE_ENCODING: Final[PriceEncoding] = PriceEncoding()
"""
Instance of
[`PriceEncoding`](encodings.md#tickvise.core.encodings.PriceEncoding) used
throughout the codebase to convert prices between their decoded and their encoded form
(e.g., `PRICE_ENCODING.encode(Price(20000.25))` returns `20_000_250_000_000`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
"""


EncodedMonetaryAmount = NewType("EncodedMonetaryAmount", int)
"""
Monetary amount in fixed-point representation, stored as an `int`.

Integer arithmetic keeps sums of amounts (e.g., PnL over many roundtrips minus their
costs) exact.

The currency is not part of the value and must be known from context (e.g., the
currency of the instrument the amount relates to).

Converted to and from a
[`MonetaryAmount`](types.md#tickvise.core.types.MonetaryAmount) via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.core.encodings.MONETARY_AMOUNT_ENCODING).
"""


class MonetaryAmountEncoding(EncodingBase[MonetaryAmount, EncodedMonetaryAmount]):
    """
    Encoding of monetary amounts as fixed-point integers (see
    [`SCALING_FACTOR`](encodings.md#tickvise.core.encodings.SCALING_FACTOR)).
    """

    def encode(self, decoded: MonetaryAmount) -> EncodedMonetaryAmount:
        """
        Return the monetary amount multiplied by `SCALING_FACTOR`, rounded to the
        nearest integer.
        """
        return EncodedMonetaryAmount(round(decoded * SCALING_FACTOR))

    def decode(self, encoded: EncodedMonetaryAmount) -> MonetaryAmount:
        """
        Return the encoded monetary amount divided by `SCALING_FACTOR`.
        """
        return MonetaryAmount(encoded / SCALING_FACTOR)


MONETARY_AMOUNT_ENCODING: Final[MonetaryAmountEncoding] = MonetaryAmountEncoding()
"""
Instance of
[`MonetaryAmountEncoding`](encodings.md#tickvise.core.encodings.MonetaryAmountEncoding)
used throughout the codebase to convert monetary amounts between their decoded and
their encoded form (e.g., `MONETARY_AMOUNT_ENCODING.encode(MonetaryAmount(1.24))`
returns `1_240_000_000`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
"""


EncodedTimestamp = NewType("EncodedTimestamp", int)
"""
Nanoseconds since UTC Unix epoch stored as an `int`.

Converted to and from a [`Timestamp`](types.md#tickvise.core.types.Timestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.core.encodings.TIMESTAMP_ENCODING).
"""


class TimestampEncoding(EncodingBase[Timestamp, EncodedTimestamp]):
    """
    Encoding of points in time as integers counting the nanoseconds since the Unix
    epoch.

    The conversion uses integer arithmetic only, so no precision is lost to floating
    point.
    """

    _EPOCH: Final[Timestamp] = Timestamp(datetime(1970, 1, 1, tzinfo=timezone.utc))
    """
    The Unix epoch (1970-01-01 00:00 UTC).
    """

    def encode(self, decoded: Timestamp) -> EncodedTimestamp:
        """
        Return the nanoseconds since the Unix epoch of a timezone-aware point in time.

        Raises:
            ValueError:
                If the point in time is naive (i.e., has no timezone).
        """
        if decoded.tzinfo is None:
            raise ValueError(f"cannot encode naive datetime {decoded!r}")
        return EncodedTimestamp(
            (decoded - self._EPOCH) // timedelta(microseconds=1) * 1_000
        )

    def decode(self, encoded: EncodedTimestamp) -> Timestamp:
        """
        Return the point in time (in UTC) of the given nanoseconds since the Unix epoch,
        rounded down to whole microseconds (the resolution of `datetime`).
        """
        return self._EPOCH + timedelta(microseconds=encoded // 1_000)


TIMESTAMP_ENCODING: Final[TimestampEncoding] = TimestampEncoding()
"""
Instance of
[`TimestampEncoding`](encodings.md#tickvise.core.encodings.TimestampEncoding) used
throughout the codebase to convert points in time between their decoded and their
encoded form (e.g., `TIMESTAMP_ENCODING.decode(EncodedTimestamp(0))` returns
`1970-01-01 00:00:00+00:00`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
"""
