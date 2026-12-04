# Conventions

## Encodings

For precision or speed, certain values are encoded at the boundaries of the system
(where users or external APIs supply them) and decoded again at the boundaries where 
they leave the system (e.g., for display on a chart or passing them to an external API).

To keep track of which form (decoded or encoded) a value is in, each form has its own
type (defined via `NewType` so that mypy rejects inappropriate values and the user 
stays domain-concept-aware when supplying values).
Names follow this pattern throughout the codebase (a vendor prefix marks an external 
system's convention):

| What | Pattern | Example |
|---|---|---|
| Decoded type | `[Concept]` | [`Price`](../reference/domain/types.md#tickvise.domain.types.Price) |
| Encoded type | `[Vendor]Encoded[Concept]` | [`EncodedPrice`](../reference/domain/types.md#tickvise.domain.types.EncodedPrice) |
| Encoding class | `[Vendor][Concept]Encoding` | [`PriceEncoding`](../reference/domain/encodings.md#tickvise.domain.encodings.PriceEncoding) |
| Encoding | `[VENDOR_][CONCEPT]_ENCODING` | [`PRICE_ENCODING`](../reference/domain/encodings.md#tickvise.domain.encodings.PRICE_ENCODING) |

All encodings derive from the generic base class in
[`tickvise.utils.encoding`](../reference/utils/encoding.md).
Each subpackage defines the types and encodings it needs in its own `types.py` and
`encodings.py` modules, see for example the domain subpackage with
[`tickvise.domain.types`](../reference/domain/types.md) and
[`tickvise.domain.encodings`](../reference/domain/encodings.md).
