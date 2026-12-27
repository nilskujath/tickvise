"""
Market replays for the simulated exchange.
"""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import databento_dbn as dbn

from ..core.encodings import EncodedPrice, EncodedTimestamp
from ..core.events import NewBar, NewQuote, NewTrade
from ..core.instruments import InstrumentBase
from ..core.types import (
    AggressorSide,
    AskSize,
    BarInterval,
    BidSize,
    DataSource,
    TradeSize,
    Volume,
)
from .bar_decomposers import BarDecomposerBase

_AGGRESSOR_SIDES: dict[dbn.Side | str, AggressorSide] = {
    dbn.Side.BID: AggressorSide.BUY,
    dbn.Side.ASK: AggressorSide.SELL,
}
"""
Aggressor side of a DBN trade record by its side (`N` has no aggressor side).
"""

_BAR_INTERVALS: dict[dbn.RType | int, BarInterval] = {
    dbn.RType.OHLCV_1S: BarInterval(timedelta(seconds=1)),
    dbn.RType.OHLCV_1M: BarInterval(timedelta(minutes=1)),
    dbn.RType.OHLCV_1H: BarInterval(timedelta(hours=1)),
    dbn.RType.OHLCV_1D: BarInterval(timedelta(days=1)),
}
"""
Bar interval of a DBN OHLCV record by its record type.
"""


def dbn_mbp1_market_replay(
    path: Path, instrument: InstrumentBase
) -> Iterator[NewTrade | NewQuote]:
    """
    Replays an MBP-1 file in Databento's DBN format as `NewTrades` and `NewQuotes`.

    Every trade record becomes a `NewTrade`.
    The last record of each exchange event (flagged `F_LAST`) becomes a `NewQuote` if
    the price or size of the best bid or ask differs from the previous `NewQuote`.
    All other records are skipped.

    Parameters:
        path:
            Path of the uncompressed DBN file, which must hold MBP-1 records of the
            instrument only.
        instrument:
            Instrument the records belong to.

    Returns:
        The trades and quotes in the order they happened at the exchange.

    Raises:
        ValueError:
            If the file is not an MBP-1 file, holds records of more than one
            instrument, flags a possible gap in the book, or ends in an incomplete
            record.
    """
    decoder = dbn.DBNDecoder()
    instrument_id: int | None = None
    previous_top: tuple[int, int, int, int] | None = None

    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            decoder.write(chunk)

            for record in decoder.decode():
                if (
                    isinstance(record, dbn.Metadata)
                    and record.schema != dbn.Schema.MBP_1
                ):
                    raise ValueError(f"{path} is not an MBP-1 file.")

                if not isinstance(record, dbn.MBP1Msg):
                    continue

                if record.flags & dbn.F_MAYBE_BAD_BOOK:
                    raise ValueError(f"{path} flags a possible gap in the book.")

                if instrument_id is None:
                    instrument_id = record.instrument_id
                elif record.instrument_id != instrument_id:
                    raise ValueError(f"{path} holds more than one instrument.")

                if record.action == dbn.Action.TRADE:
                    yield NewTrade(
                        instrument=instrument,
                        exchange_time=EncodedTimestamp(record.ts_event),
                        provider_receipt_time=EncodedTimestamp(record.ts_recv),
                        price=EncodedPrice(record.price),
                        size=TradeSize(record.size),
                        aggressor_side=_AGGRESSOR_SIDES.get(record.side),
                        data_source=DataSource("DATABENTO"),
                    )

                if not record.flags & dbn.F_LAST:
                    continue

                top = record.levels[0]
                current_top = (top.bid_px, top.bid_sz, top.ask_px, top.ask_sz)
                if current_top == previous_top:
                    continue

                previous_top = current_top
                bid_empty = top.bid_px == dbn.UNDEF_PRICE
                ask_empty = top.ask_px == dbn.UNDEF_PRICE

                yield NewQuote(
                    instrument=instrument,
                    exchange_time=EncodedTimestamp(record.ts_event),
                    provider_receipt_time=EncodedTimestamp(record.ts_recv),
                    bid_price=None if bid_empty else EncodedPrice(top.bid_px),
                    bid_size=None if bid_empty else BidSize(top.bid_sz),
                    ask_price=None if ask_empty else EncodedPrice(top.ask_px),
                    ask_size=None if ask_empty else AskSize(top.ask_sz),
                    data_source=DataSource("DATABENTO"),
                )

    if decoder.buffer():
        raise ValueError(f"{path} ends in an incomplete record.")


def dbn_ohlcv_market_replay(
    path: Path, instrument: InstrumentBase, decomposer: BarDecomposerBase
) -> Iterator[NewTrade | NewQuote]:
    """
    Replays an OHLCV file in Databento's DBN format as `NewTrades` and `NewQuotes`.

    The decomposer turns each bar into the trades and quotes that may have formed it.

    Parameters:
        path:
            Path of the uncompressed DBN file, which must hold OHLCV records of the
            instrument only.
        instrument:
            Instrument the records belong to.
        decomposer:
            Bar decomposer that turns the bars into trades and quotes.

    Returns:
        The trades and quotes of all bars, in chronological order.

    Raises:
        ValueError:
            If the file holds anything other than OHLCV records with a fixed bar
            interval, holds records of more than one instrument, or ends in an
            incomplete record, or if the decomposer cannot decompose a bar.
    """
    return decomposer.decompose(_dbn_ohlcv_bars(path, instrument))


def _dbn_ohlcv_bars(path: Path, instrument: InstrumentBase) -> Iterator[NewBar]:
    """
    Reads the bars of an OHLCV file in Databento's DBN format.

    Parameters:
        path:
            Path of the uncompressed DBN file, which must hold OHLCV records of the
            instrument only.
        instrument:
            Instrument the records belong to.

    Returns:
        The bars in the order of their period start.

    Raises:
        ValueError:
            If the file holds anything other than OHLCV records with a fixed bar
            interval, holds records of more than one instrument, or ends in an
            incomplete record.
    """
    decoder = dbn.DBNDecoder()
    instrument_id: int | None = None

    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            decoder.write(chunk)

            for record in decoder.decode():
                if isinstance(record, dbn.Metadata):
                    continue

                if not isinstance(record, dbn.OHLCVMsg):
                    raise ValueError(f"{path} is not an OHLCV file.")

                if record.rtype not in _BAR_INTERVALS:
                    raise ValueError(f"{path} has no fixed bar interval.")

                if instrument_id is None:
                    instrument_id = record.instrument_id
                elif record.instrument_id != instrument_id:
                    raise ValueError(f"{path} holds more than one instrument.")

                yield NewBar(
                    instrument=instrument,
                    period_start=EncodedTimestamp(record.ts_event),
                    bar_interval=_BAR_INTERVALS[record.rtype],
                    open=EncodedPrice(record.open),
                    high=EncodedPrice(record.high),
                    low=EncodedPrice(record.low),
                    close=EncodedPrice(record.close),
                    volume=Volume(record.volume),
                    data_source=DataSource("DATABENTO"),
                )

    if decoder.buffer():
        raise ValueError(f"{path} ends in an incomplete record.")
