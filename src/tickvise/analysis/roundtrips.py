"""
Extracts the roundtrips of a run and their statistics from the run's recorded stream of
event messages.
"""

from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum

from ..core.events import (
    EventMessageBase,
    Fill,
    CostReport,
    NewBar,
    PositionRestored,
)
from ..core.instruments import InstrumentBase
from ..core.types import FillId, Quantity, SignedPositionSize
from ..core.encodings import EncodedMonetaryAmount, EncodedPrice, EncodedTimestamp


class PositionSide(Enum):
    """
    Enumeration of the possible sides a position can take.

    A `LONG` position has a positive
    [`SignedPositionSize`](../core/types.md#tickvise.core.types.SignedPositionSize).
    A `SHORT` position has a negative
    [`SignedPositionSize`](../core/types.md#tickvise.core.types.SignedPositionSize).
    """

    LONG = "LONG"
    SHORT = "SHORT"


type RoundtripNumber = int
"""
Position of a roundtrip among all roundtrips of its instrument within one run, starting
at 1.
This number is only meaningful within the run it was extracted from.
"""


type BarCount = int
"""
Number of bars.
"""


@dataclass(frozen=True, kw_only=True)
class Roundtrip:
    """
    A completed roundtrip on one instrument, from the fill that opens a position to the
    fill that closes it or flips it to commence another roundtrip.

    Amounts are in the instrument's currency (i.e., price points times contracts times
    the instrument's contract multiplier); all of them except `net_pnl` are gross of
    costs.

    Parameters:
        instrument:
            The instrument the roundtrip was made in.
        number:
            Position of the roundtrip among all roundtrips of its instrument within the
                run (see `RoundtripNumber`).
        side:
            Side of the position held during the roundtrip.
        entry_period_start:
            Start of the aggregation period of the bar during which the position was
                opened, or `None` if it was opened after the last bar of the instrument.
        exit_period_start:
            Start of the aggregation period of the bar during which the position was
                closed, or `None` if it was closed after the last bar of the instrument.
        fills:
            The fills of the roundtrip from entry to exit.
            A fill that flips the position belongs to both the roundtrip it closes and
                the roundtrip it opens.
        restored_entry:
            The `PositionRestored` that opened the roundtrip, or `None` if a fill
                opened it.
            Its entry fills are not part of the event messages, so `fills` starts
                after the entry and the position's cost basis is its entry price.
        pnl:
            Realized PnL of the roundtrip.
        costs:
            Costs (commissions and fees) of the fills of the roundtrip, as reported by
                the broker.
            The costs of a fill that flips the position are split between the roundtrip
                it closes and the roundtrip it opens, in proportion to the contracts it
                closes and opens.
            A fill without a cost report counts as having no costs.
        net_pnl:
            PnL net of costs, i.e., `pnl` minus `costs`.
        mfe:
            Maximum favorable excursion: the highest PnL (realized plus unrealized) the
                roundtrip reached on any bar it was open, never below zero or `pnl`.
            The entry and exit bars are valued as if their high and low happened while
                the position was held, which may overstate the excursion.
        mae:
            Maximum adverse excursion: the lowest PnL (realized plus unrealized) the
                roundtrip reached on any bar it was open, never above zero or `pnl`.
            The entry and exit bars are valued as if their high and low happened while
                the position was held, which may overstate the excursion.
        holding_period_in_bars:
            Number of bars during which the position was open, including the entry and
                exit bars.
        max_position:
            Largest position size held during the roundtrip.
    """

    # fmt: off
    instrument:             InstrumentBase
    number:                 RoundtripNumber
    side:                   PositionSide
    entry_period_start:     EncodedTimestamp | None
    exit_period_start:      EncodedTimestamp | None
    fills:                  tuple[Fill, ...]
    restored_entry:         PositionRestored | None
    pnl:                    EncodedMonetaryAmount
    costs:                  EncodedMonetaryAmount
    net_pnl:                EncodedMonetaryAmount
    mfe:                    EncodedMonetaryAmount
    mae:                    EncodedMonetaryAmount
    holding_period_in_bars: BarCount
    max_position:           Quantity
    # fmt: on


@dataclass(kw_only=True)
class _RoundtripInProgress:
    """
    Data collected to build a `Roundtrip`, from the fill that opens the position until
    its exit bar is complete and the cost reports of all its fills have arrived, or the
    stream of event messages has ended.

    The `Roundtrip` can be built from the collected data at any point after the exit
    fill by calling the `.completed` method.

    Parameters:
        instrument:
            Same as in `Roundtrip`.
        number:
            Same as in `Roundtrip`.
        side:
            Same as in `Roundtrip`.
        size:
            Not part of `Roundtrip`.
            Signed position size after the last processed fill of the roundtrip,
                not counting its exit fill.
        cash_flow:
            Not part of `Roundtrip`.
            Net amount of money paid (negative) and received (positive) through the
                fills of the roundtrip processed so far, not counting its exit fill.
            Together with `size`, it gives the PnL at any price (see `pnl_at`): the
                cash flow so far plus the cash flow of closing the position at that
                price.
        max_position:
            Same as in `Roundtrip`, up to the last processed fill.
        fills:
            Differs from `Roundtrip`: the fills of the roundtrip processed so far, as a
                list; calling `.completed` copies them into a tuple for use within
                `Roundtrip`.
        restored_entry:
            Same as in `Roundtrip`.
        pnl:
            Differs from `Roundtrip`: `None` while the position is open and set only
                once, by the exit fill, to the PnL of the whole roundtrip (the cash flow
                plus the cash flow of closing the position at the exit price).
            Partial exits before that do not change it; the PnL they realize is
                contained in `cash_flow`.
        mfe:
            Differs from `Roundtrip`: the highest PnL at the high or low of any bar
                processed so far, never below zero.
            The entry and exit bars are valued as if their high and low happened while
                the position was held, which may overstate the excursion.
        mae:
            Differs from `Roundtrip`: the lowest PnL at the high or low of any bar
                processed so far, never above zero.
            The entry and exit bars are valued as if their high and low happened while
                the position was held, which may overstate the excursion.
        holding_period_in_bars:
            Same as in `Roundtrip`, up to the last processed bar.
        entry_period_start:
            Same as in `Roundtrip`, but `None` until the first bar of the roundtrip is
                complete.
        exit_period_start:
            Same as in `Roundtrip`, but `None` until the exit bar is complete.
    """

    # fmt: off
    instrument:             InstrumentBase
    number:                 RoundtripNumber
    side:                   PositionSide
    size:                   SignedPositionSize
    cash_flow:              EncodedMonetaryAmount
    max_position:           Quantity
    fills:                  list[Fill]
    restored_entry:         PositionRestored | None = None
    pnl:                    EncodedMonetaryAmount | None = None
    mfe:                    EncodedMonetaryAmount = EncodedMonetaryAmount(0)
    mae:                    EncodedMonetaryAmount = EncodedMonetaryAmount(0)
    holding_period_in_bars: BarCount = 0
    entry_period_start:     EncodedTimestamp | None = None
    exit_period_start:      EncodedTimestamp | None = None
    # fmt: on

    def pnl_at(self, price: EncodedPrice) -> EncodedMonetaryAmount:
        """
        Return the PnL (realized plus unrealized) of the roundtrip with its position
        valued at the given price.

        Parameters:
            price:
                Price at which the position is valued.

        Returns:
            The cash flow so far plus the cash flow of closing the position at `price`.
        """
        return EncodedMonetaryAmount(
            self.cash_flow + round(self.size * price * self.instrument.multiplier)
        )

    def has_all_cost_reports(
        self, reported_costs: dict[FillId, EncodedMonetaryAmount]
    ) -> bool:
        """
        Return whether the cost reports of all fills processed so far have arrived.

        Parameters:
            reported_costs:
                Costs reported so far, by the ID of the fill they were charged for.
        """
        return all(fill.fill_id in reported_costs for fill in self.fills)

    def completed(
        self, reported_costs: dict[FillId, EncodedMonetaryAmount]
    ) -> Roundtrip:
        """
        Return the roundtrip built from the data collected so far.

        Must only be called after the exit fill has set `pnl`.
        The exit price is a point on the roundtrip's path, so the excursions include
        `pnl`.

        Parameters:
            reported_costs:
                Costs reported so far, by the ID of the fill they were charged for;
                    fills missing from it count as having no costs.

        Returns:
            The `Roundtrip` built from the collected data.
        """
        assert self.pnl is not None, "The exit fill has not been processed yet."

        # The costs of a flipping entry or exit fill are split in proportion to the
        # contracts it opens and closes (from flat, all of them are opened; to flat,
        # all of them are closed); the remainder of the integer division goes to the
        # closing part, so the two parts add up to the reported costs exactly; a
        # roundtrip opened by a restored position has no entry fill
        entry_fill = self.fills[0] if self.restored_entry is None else None
        costs = 0
        for fill in self.fills:
            cost = reported_costs.get(fill.fill_id)
            if cost is None:
                continue
            opening_cost = cost * abs(fill.signed_position_size) // fill.filled_qty
            if fill is entry_fill:
                costs += opening_cost
            elif fill is self.fills[-1]:
                costs += cost - opening_cost
            else:
                costs += cost

        return Roundtrip(
            instrument=self.instrument,
            number=self.number,
            side=self.side,
            entry_period_start=self.entry_period_start,
            exit_period_start=self.exit_period_start,
            fills=tuple(self.fills),
            restored_entry=self.restored_entry,
            pnl=self.pnl,
            costs=EncodedMonetaryAmount(costs),
            net_pnl=EncodedMonetaryAmount(self.pnl - costs),
            mfe=max(self.mfe, self.pnl),
            mae=min(self.mae, self.pnl),
            holding_period_in_bars=self.holding_period_in_bars,
            max_position=self.max_position,
        )


def extract_roundtrips(events: Iterable[EventMessageBase]) -> Iterator[Roundtrip]:
    """
    Extract all completed roundtrips from a stream of event messages in a single pass.

    A roundtrip is yielded as soon as its exit bar is complete and the cost reports of
    all its fills have arrived.
    The roundtrips of each instrument are yielded in the order of their numbers, so a
    roundtrip waiting for a cost report also holds back the later roundtrips of its
    instrument.
    Roundtrips closed after the last bar of their instrument, and roundtrips whose cost
    reports never arrive, are yielded at the end of the event messages.
    Roundtrips still open at the end of the event messages are not yielded, since they
    have no PnL yet.

    Only the roundtrips in progress or waiting for cost reports, and the cost reports
    they need, are held in memory, so `events` can be a lazily read recording of any
    length.

    Parameters:
        events:
            Event messages in the order they were recorded.

    Yields:
        Each completed roundtrip.

    Implementation Note:
        A fill counts towards the next `NewBar` of its instrument: a bar is only
        completed once its aggregation period has ended, so the fills that happened
        during the period are recorded before its `NewBar`.
        Timestamps cannot be used instead, since in backtests they are unrelated to the
        bars' aggregation periods.
        Each instrument is assumed to have bars of a single bar interval only.
        In live trading, a fill recorded after its bar has completed but before the
        bar's `NewBar` counts towards the previous bar.

        A `PositionRestored` that opens a roundtrip restores a position whose entry
        fills are not part of the event messages, so the position's cost basis is used
        as its entry price.

        A cost report may arrive after the exit bar of its roundtrip, since Interactive
        Brokers reports the costs of an execution separately from the execution itself.
        Roundtrips therefore wait for their cost reports instead of being yielded with
        incomplete costs.
        In backtests, a cost report is recorded right after its fill, so no roundtrip
        waits beyond its exit bar.
    """

    open_roundtrips: dict[InstrumentBase, _RoundtripInProgress] = {}
    closed_this_bar: dict[InstrumentBase, list[_RoundtripInProgress]] = defaultdict(
        list
    )
    roundtrip_count: dict[InstrumentBase, RoundtripNumber] = defaultdict(int)
    awaiting_cost_reports: dict[InstrumentBase, deque[_RoundtripInProgress]] = (
        defaultdict(deque)
    )
    reported_costs: dict[FillId, EncodedMonetaryAmount] = {}

    for event in events:
        match event:
            case Fill() as fill:
                instrument = fill.instrument
                size_after = fill.signed_position_size
                open_roundtrip = open_roundtrips.get(instrument)

                if (
                    open_roundtrip is not None
                    and size_after != 0
                    and (size_after > 0) == (open_roundtrip.size > 0)
                ):
                    # Adding to or reducing the position
                    open_roundtrip.fills.append(fill)
                    open_roundtrip.cash_flow = EncodedMonetaryAmount(
                        open_roundtrip.cash_flow
                        - round(
                            (size_after - open_roundtrip.size)
                            * fill.fill_price
                            * instrument.multiplier
                        )
                    )
                    open_roundtrip.size = size_after
                    open_roundtrip.max_position = Quantity(
                        max(open_roundtrip.max_position, abs(size_after))
                    )
                    continue

                if open_roundtrip is not None:
                    # Closing or flipping: the closing part of the fill sets the PnL;
                    # size and cash flow are kept so the exit bar is evaluated with the
                    # position held before the exit
                    open_roundtrip.fills.append(fill)
                    open_roundtrip.pnl = open_roundtrip.pnl_at(fill.fill_price)
                    closed_this_bar[instrument].append(open_roundtrips.pop(instrument))

                if size_after != 0:
                    # Opening a position (from flat or through a flip)
                    side = PositionSide.LONG if size_after > 0 else PositionSide.SHORT
                    roundtrip_count[instrument] += 1
                    open_roundtrips[instrument] = _RoundtripInProgress(
                        instrument=instrument,
                        number=roundtrip_count[instrument],
                        side=side,
                        size=size_after,
                        cash_flow=EncodedMonetaryAmount(
                            round(-size_after * fill.fill_price * instrument.multiplier)
                        ),
                        max_position=Quantity(abs(size_after)),
                        fills=[fill],
                    )

            case PositionRestored() as restored:
                # Opening a position whose entry fills are not part of the events
                instrument = restored.instrument
                size_after = restored.signed_position_size
                roundtrip_count[instrument] += 1
                open_roundtrips[instrument] = _RoundtripInProgress(
                    instrument=instrument,
                    number=roundtrip_count[instrument],
                    side=PositionSide.LONG if size_after > 0 else PositionSide.SHORT,
                    size=size_after,
                    cash_flow=EncodedMonetaryAmount(
                        round(
                            -size_after
                            * restored.position_cost_basis
                            * instrument.multiplier
                        )
                    ),
                    max_position=Quantity(abs(size_after)),
                    fills=[],
                    restored_entry=restored,
                )

            case NewBar() as bar:
                instrument = bar.instrument

                holding = list(closed_this_bar[instrument])
                if instrument in open_roundtrips:
                    holding.append(open_roundtrips[instrument])

                for roundtrip in holding:
                    if roundtrip.entry_period_start is None:
                        roundtrip.entry_period_start = bar.period_start
                    roundtrip.holding_period_in_bars += 1
                    pnl_at_high = roundtrip.pnl_at(bar.high)
                    pnl_at_low = roundtrip.pnl_at(bar.low)
                    roundtrip.mfe = max(roundtrip.mfe, pnl_at_high, pnl_at_low)
                    roundtrip.mae = min(roundtrip.mae, pnl_at_high, pnl_at_low)

                for roundtrip in closed_this_bar.pop(instrument, []):
                    roundtrip.exit_period_start = bar.period_start
                    awaiting_cost_reports[instrument].append(roundtrip)

            case CostReport() as cost_report:
                instrument = cost_report.instrument
                reported_costs[cost_report.fill_id] = cost_report.cost

            case _:
                continue

        # Yield the roundtrips of the instrument whose exit bar is complete and whose
        # cost reports have all arrived, in the order of their numbers
        awaiting = awaiting_cost_reports[instrument]
        while awaiting and awaiting[0].has_all_cost_reports(reported_costs):
            roundtrip = awaiting.popleft()
            yield roundtrip.completed(reported_costs)

            # Release the cost reports no longer needed; a flipping exit fill also
            # belongs to the next roundtrip, which releases it as its entry fill
            exit_fill = roundtrip.fills[-1]
            for fill in roundtrip.fills:
                if fill is not exit_fill or exit_fill.signed_position_size == 0:
                    reported_costs.pop(fill.fill_id, None)

    # Nothing arrives after the end of the event messages: roundtrips closed after the
    # last bar of their instrument join the ones still waiting, and all are yielded
    for instrument, roundtrips in closed_this_bar.items():
        awaiting_cost_reports[instrument].extend(roundtrips)
    for awaiting in awaiting_cost_reports.values():
        for roundtrip in awaiting:
            yield roundtrip.completed(reported_costs)
