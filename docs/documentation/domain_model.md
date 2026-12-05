# Domain Model

## Elementary Domain Concepts

The elementary concepts of the trading domain are modelled via Python's `NewType`s,
`Enum`s and `NamedTuple`s.

* `NewType`s are used to assign domain semantics to general-purpose Python types (e.g.,
an `int` framed as a
[`Quantity`](../reference/domain/types.md#tickvise.domain.types.Quantity)).
* `Enum`s are used for concepts whose possible values form a closed set (e.g., `BUY` and
`SELL` as the values of
[`TradeSide`](../reference/domain/types.md#tickvise.domain.types.TradeSide)).
* `NamedTuple`s are used for concepts composed of several values that only have meaning
if taken together (e.g., a
[`BarInterval`](../reference/domain/types.md#tickvise.domain.types.BarInterval) composed
of a [`TimeUnit`](../reference/domain/types.md#tickvise.domain.types.TimeUnit) and a
[`Multiplier`](../reference/domain/types.md#tickvise.domain.types.Multiplier)).

This allows type checkers to catch errors early and makes function signatures and
dataclass fields self-documenting.

[:material-link-variant: View `tickvise.domain.types`
reference](../reference/domain/types.md)


!!! note "Encodings"

    The values of some concepts exist in two forms (e.g.,
    [`Price`](../reference/domain/types.md#tickvise.domain.types.Price) and
    [`EncodedPrice`](../reference/domain/types.md#tickvise.domain.types.EncodedPrice)).
    For precision or speed, such values are encoded at the boundaries of the system
    (where users or external APIs supply them) and decoded again where they leave it
    (e.g., for display on a chart or when passed to an external API).
    Each form has its own `NewType`, so a type checker rejects a value in the wrong
    form.
    The conversions are implemented as encodings, which derive from the generic base
    class in [`tickvise.utils.encoding`](../reference/utils/encoding.md).


    Names follow this pattern throughout the codebase (a vendor prefix marks an
    external system's convention):

    | What           | Pattern                       | Example                 |
    |----------------|-------------------------------|-------------------------|
    | Decoded type   | `[Concept]`                   | [`Price`][1]            |
    | Encoded type   | `[Vendor]Encoded[Concept]`    | [`EncodedPrice`][2]     |
    | Encoding class | `[Vendor][Concept]Encoding`   | [`PriceEncoding`][3]    |
    | Encoding       | `[VENDOR_][CONCEPT]_ENCODING` | [`PRICE_ENCODING`][4]   |

    [1]: ../reference/domain/types.md#tickvise.domain.types.Price
    [2]: ../reference/domain/types.md#tickvise.domain.types.EncodedPrice
    [3]: ../reference/domain/encodings.md#tickvise.domain.encodings.PriceEncoding
    [4]: ../reference/domain/encodings.md#tickvise.domain.encodings.PRICE_ENCODING

    Each subpackage defines the types and encodings it needs in its own `types.py` and
    `encodings.py` modules.

    [:material-link-variant: View `tickvise.domain.encodings`
    reference](../reference/domain/encodings.md)


## Instruments

Each kind of instrument is specified as a frozen dataclass whose fields are elementary
domain concepts:

* [`Equity`](
../reference/domain/instruments.md#tickvise.domain.instruments.Instrument.Equity)
for equity securities (e.g., stocks and ETFs).
* [`Future`](
../reference/domain/instruments.md#tickvise.domain.instruments.Instrument.Future)
for futures contracts.

[:material-link-variant: View `tickvise.domain.instruments`
reference](../reference/domain/instruments.md)
