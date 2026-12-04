"""
Utilities for working with Databento data.
"""

import csv
import pickle
from pathlib import Path

from ..domain.events import DomainEvents
from ..domain.instruments import InstrumentBase
from ..domain.types import (
    BarInterval,
    DataSource,
    EncodedPrice,
    EncodedTimestamp,
    TimeUnit,
    Volume,
)

type DatabentoRtype = int
type DatabentoSymbol = str


def databento_csv_to_pkl(
    csv_path: Path,
    output_path: Path,
    instruments: dict[DatabentoSymbol, InstrumentBase],
) -> None:
    """
    Converts a Databento-format CSV export of aggregated bars (OHLCV schema) into a
    pickle file of serialized `DomainEvents.NewBar` event messages for replay by
    `SimulatedDatafeedConnector`.

    Each row whose `rtype` maps to a known `BarInterval` and whose `symbol` is a key of
    `instruments` produces one serialized `DomainEvents.NewBar` event.
    Rows that match neither are silently skipped.

    Parameters:
        csv_path:
            Path to the Databento-format CSV file.
        output_path:
            Path for the output `.pkl` file (created or overwritten).
        instruments:
            Mapping from Databento's raw symbol (the CSV `symbol` column, e.g.,
            `MNQZ4`) to the instrument it denotes.
    """
    rtype_to_barinterval: dict[DatabentoRtype, BarInterval] = {
        32: BarInterval(TimeUnit.SECOND),
        33: BarInterval(TimeUnit.MINUTE),
        34: BarInterval(TimeUnit.HOUR),
    }

    with open(csv_path, newline="") as f_in, open(output_path, "wb") as f_out:
        reader = csv.reader(f_in)
        header = next(reader)
        col = {name: i for i, name in enumerate(header)}

        # resolve column indices once
        c_rtype = col["rtype"]
        c_symbol = col["symbol"]
        c_ts = col["ts_event"]
        c_open = col["open"]
        c_high = col["high"]
        c_low = col["low"]
        c_close = col["close"]
        c_vol = col["volume"]

        for row in reader:
            interval = rtype_to_barinterval.get(int(row[c_rtype]))
            if interval is None:
                continue

            instrument = instruments.get(row[c_symbol])
            if instrument is None:
                continue

            pickle.dump(
                DomainEvents.NewBar(
                    instrument=instrument,
                    period_start=EncodedTimestamp(int(row[c_ts])),
                    bar_interval=interval,
                    open=EncodedPrice(int(row[c_open])),
                    high=EncodedPrice(int(row[c_high])),
                    low=EncodedPrice(int(row[c_low])),
                    close=EncodedPrice(int(row[c_close])),
                    volume=Volume(int(row[c_vol])),
                    data_source=DataSource("Databento"),
                ),
                f_out,
            )
