"""
Provides a generic base class for encodings.

Concrete encodings are defined in the packages that use them.
"""

from abc import ABC, abstractmethod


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

        Parameters:
            decoded:
                The value in its decoded form.

        Returns:
            The value in its encoded form.
        """
        ...

    @abstractmethod
    def decode(self, encoded: EncodedValueType) -> DecodedValueType:
        """
        Return the decoded form of a value given its encoded form.

        Parameters:
            encoded:
                The value in its encoded form.

        Returns:
            The value in its decoded form.
        """
        ...
