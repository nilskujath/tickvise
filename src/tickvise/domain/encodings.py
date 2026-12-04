"""
Encodings for concepts of the trading domain.
"""

from datetime import datetime, timedelta, timezone
from typing import Final

from ..utils.encoding import EncodingBase
from .types import (
    EncodedMonetaryAmount,
    EncodedPrice,
    EncodedTimestamp,
    MonetaryAmount,
    Price,
    Timestamp,
)

SCALING_FACTOR: Final[int] = 1_000_000_000
"""
Fixed-point scaling factor for `EncodedPrice` and `EncodedMonetaryAmount` values.

Prices and monetary amounts are stored as integers by multiplying the decimal value by
this factor.
Matches Databento's `FIXED_PRICE_SCALE` (1e9).
"""


class PriceEncoding(EncodingBase[Price, EncodedPrice]):
    """
    Encoding of prices as fixed-point integers (see
    [`SCALING_FACTOR`](encodings.md#tickvise.domain.encodings.SCALING_FACTOR)).
    """

    def encode(self, decoded: Price) -> EncodedPrice:
        """
        Return the price multiplied by `SCALING_FACTOR`, rounded to the nearest integer.

        Parameters:
            decoded:
                The price in its decoded form.

        Returns:
            The price in its encoded form.
        """
        return EncodedPrice(round(decoded * SCALING_FACTOR))

    def decode(self, encoded: EncodedPrice) -> Price:
        """
        Return the encoded price divided by `SCALING_FACTOR`.

        Parameters:
            encoded:
                The price in its encoded form.

        Returns:
            The price in its decoded form.
        """
        return Price(encoded / SCALING_FACTOR)


PRICE_ENCODING: Final[PriceEncoding] = PriceEncoding()
"""
Instance of
[`PriceEncoding`](encodings.md#tickvise.domain.encodings.PriceEncoding) used
throughout the codebase to convert prices between their decoded and their encoded form
(e.g., `PRICE_ENCODING.encode(Price(20000.25))` returns `20_000_250_000_000`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
"""


class MonetaryAmountEncoding(EncodingBase[MonetaryAmount, EncodedMonetaryAmount]):
    """
    Encoding of monetary amounts as fixed-point integers (see
    [`SCALING_FACTOR`](encodings.md#tickvise.domain.encodings.SCALING_FACTOR)).
    """

    def encode(self, decoded: MonetaryAmount) -> EncodedMonetaryAmount:
        """
        Return the monetary amount multiplied by `SCALING_FACTOR`, rounded to the
        nearest integer.

        Parameters:
            decoded:
                The monetary amount in its decoded form.

        Returns:
            The monetary amount in its encoded form.
        """
        return EncodedMonetaryAmount(round(decoded * SCALING_FACTOR))

    def decode(self, encoded: EncodedMonetaryAmount) -> MonetaryAmount:
        """
        Return the encoded monetary amount divided by `SCALING_FACTOR`.

        Parameters:
            encoded:
                The monetary amount in its encoded form.

        Returns:
            The monetary amount in its decoded form.
        """
        return MonetaryAmount(encoded / SCALING_FACTOR)


MONETARY_AMOUNT_ENCODING: Final[MonetaryAmountEncoding] = MonetaryAmountEncoding()
"""
Instance of
[`MonetaryAmountEncoding`](encodings.md#tickvise.domain.encodings.MonetaryAmountEncoding)
used throughout the codebase to convert monetary amounts between their decoded and
their encoded form (e.g., `MONETARY_AMOUNT_ENCODING.encode(MonetaryAmount(1.24))`
returns `1_240_000_000`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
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

        Parameters:
            decoded:
                The point in time.

        Returns:
            The nanoseconds since the Unix epoch.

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

        Parameters:
            encoded:
                The nanoseconds since the Unix epoch.

        Returns:
            The point in time (timezone-aware, in UTC).
        """
        return self._EPOCH + timedelta(microseconds=encoded // 1_000)


TIMESTAMP_ENCODING: Final[TimestampEncoding] = TimestampEncoding()
"""
Instance of
[`TimestampEncoding`](encodings.md#tickvise.domain.encodings.TimestampEncoding) used
throughout the codebase to convert points in time between their decoded and their
encoded form (e.g., `TIMESTAMP_ENCODING.decode(EncodedTimestamp(0))` returns
`1970-01-01 00:00:00+00:00`).

Annotated as `Final` so that mypy rejects any assignment of a different value to this
name; at runtime the annotation has no effect.
"""
