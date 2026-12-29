"""
Encoded forms of the types of the trading domain and the encodings that convert between
the decoded and encoded forms.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Final, NewType, cast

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
    Unix epoch).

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


class FixedPointEncoding[DecodedValueType: float, EncodedValueType: int](
    EncodingBase[DecodedValueType, EncodedValueType]
):
    """
    Encoding of decimal values as integers.

    To encode a value, it is multiplied by `_SCALING_FACTOR` (`1e9`) and rounded to an
    integer; nine decimal places are kept. To decode, the integer is divided by
    `_SCALING_FACTOR` again.
    Integers are used because calculations with them are exact, whereas calculations
    with floats accumulate small rounding errors.
    """

    _SCALING_FACTOR: Final[int] = 1_000_000_000
    """
    Factor by which decimal values are multiplied to encode them.
    """

    def encode(self, decoded: DecodedValueType) -> EncodedValueType:
        """
        Return the value multiplied by `_SCALING_FACTOR`, rounded to an integer.
        """
        return cast(EncodedValueType, round(decoded * self._SCALING_FACTOR))

    def decode(self, encoded: EncodedValueType) -> DecodedValueType:
        """
        Return the encoded value divided by `_SCALING_FACTOR`.
        """
        return cast(DecodedValueType, encoded / self._SCALING_FACTOR)


class TimestampEncoding[DecodedValueType: datetime, EncodedValueType: int](
    EncodingBase[DecodedValueType, EncodedValueType]
):
    """
    Encoding of points in time as integers counting nanoseconds since the Unix epoch.
    """

    _EPOCH: Final[datetime] = datetime(1970, 1, 1, tzinfo=timezone.utc)
    """
    Point in time from which encoded timestamps count (the Unix epoch).
    """

    def encode(self, decoded: DecodedValueType) -> EncodedValueType:
        """
        Return the nanoseconds since the Unix epoch of a timezone-aware point in time.

        Raises:
            ValueError:
                If the point in time is naive (i.e., has no timezone).
        """
        if decoded.tzinfo is None:
            raise ValueError(f"cannot encode naive datetime {decoded!r}")

        # Upcast `decoded` to a plain datetime, since datetime's type hints only allow
        # subtracting a datetime of the same type (`decoded` is a `DecodedValueType`,
        # e.g., a `Timestamp`, which mypy treats as a subclass of datetime, while
        # `_EPOCH` is a plain datetime; a subclass can always be treated as its parent,
        # since every `Timestamp` is a datetime, but not the other way around)
        point_in_time: datetime = decoded
        return cast(
            EncodedValueType,
            (point_in_time - self._EPOCH) // timedelta(microseconds=1) * 1_000,
        )

    def decode(self, encoded: EncodedValueType) -> DecodedValueType:
        """
        Return the point in time (in UTC) of the given nanoseconds since the Unix epoch.

        It is rounded down to whole microseconds, so up to 999 nanoseconds are lost and
        re-encoding it may not give back the exact same time as the original encoded
        time.
        """
        return cast(
            DecodedValueType, self._EPOCH + timedelta(microseconds=encoded // 1_000)
        )


EncodedPrice = NewType("EncodedPrice", int)
"""
Price in fixed-point representation, stored as an `int`.

Converted to and from a [`Price`](types.md#tickvise.core.types.Price) via
[`PRICE_ENCODING`](encodings.md#tickvise.core.encodings.PRICE_ENCODING).
"""


EncodedMonetaryAmount = NewType("EncodedMonetaryAmount", int)
"""
Monetary amount in fixed-point representation, stored as an `int`.

Converted to and from a
[`MonetaryAmount`](types.md#tickvise.core.types.MonetaryAmount) via
[`MONETARY_AMOUNT_ENCODING`](encodings.md#tickvise.core.encodings.MONETARY_AMOUNT_ENCODING).
"""


EncodedTimestamp = NewType("EncodedTimestamp", int)
"""
Nanoseconds since the Unix epoch, stored as an `int`.

Converted to and from a [`Timestamp`](types.md#tickvise.core.types.Timestamp) via
[`TIMESTAMP_ENCODING`](encodings.md#tickvise.core.encodings.TIMESTAMP_ENCODING).
"""


PRICE_ENCODING: Final = FixedPointEncoding[Price, EncodedPrice]()
"""
Encoding used throughout the codebase to convert prices between their decoded and their
encoded form (e.g., `PRICE_ENCODING.encode(Price(20000.25))` returns
`20_000_250_000_000`).
"""


def price(encoded_price: EncodedPrice) -> Price:
    """
    Return the decoded form of an encoded price.

    Shorthand for
    [`PRICE_ENCODING.decode`](encodings.md#tickvise.core.encodings.PRICE_ENCODING)
    (e.g., `price(EncodedPrice(20_000_250_000_000))` returns `20000.25`).

    Parameters:
        encoded_price:
            The price in its encoded form.

    Returns:
        The price in its decoded form.
    """
    return PRICE_ENCODING.decode(encoded_price)


MONETARY_AMOUNT_ENCODING: Final = FixedPointEncoding[
    MonetaryAmount, EncodedMonetaryAmount
]()
"""
Encoding used throughout the codebase to convert monetary amounts between their decoded
and their encoded form (e.g., `MONETARY_AMOUNT_ENCODING.encode(MonetaryAmount(1.24))`
returns `1_240_000_000`).
"""


TIMESTAMP_ENCODING: Final = TimestampEncoding[Timestamp, EncodedTimestamp]()
"""
Encoding used throughout the codebase to convert points in time between their decoded
and their encoded form (e.g., `TIMESTAMP_ENCODING.decode(EncodedTimestamp(0))` returns
`datetime(1970, 1, 1, tzinfo=timezone.utc)`).
"""
