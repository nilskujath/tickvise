"""
Generates price charts from event messages (e.g., as recorded by `PickleRecorder`).
"""

import math

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from itertools import count
from typing import Any

from matplotlib.axes import Axes
import matplotlib.dates as mdates
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
from matplotlib.path import Path as MplPath

from ..core.types import TradeSide
from ..core.encodings import PRICE_ENCODING, TIMESTAMP_ENCODING
from ..core.events import (
    EventMessageBase,
    InstrumentRelated,
    Fill,
    NewBar,
    PositionRestored,
)
from ..core.instruments import InstrumentBase
from ..indicators.base import IndicatorBase, IndicatorName
from .config import (
    POSITION_PANEL_PLOT_GROUP,
    BarStyle,
    ChartConfig,
    Color,
    HexColor,
    IndicatorPlotConfig,
    PlotGroup,
    PlotStyle,
)

NS_PER_DAY: int = 86_400_000_000_000
"""
Number of nanoseconds in a day.

Used to convert `EncodedTimestamp` values to matplotlib dates, which count days since
1970-01-01.
"""

ONE_DAY: timedelta = timedelta(days=1)
"""
Length of a day, the unit of matplotlib's date axis.

Bar intervals divided by it give x-axis widths and offsets.
"""

LINESTYLES: dict[PlotStyle, str] = {
    PlotStyle.SOLID: "-",
    PlotStyle.DASHED: "--",
    PlotStyle.DOTTED: ":",
    PlotStyle.DASHDOT: "-.",
}
"""
Matplotlib line style for each line-based `PlotStyle` (`PlotStyle.HISTOGRAM` is drawn
as bars and has no line style).
"""

PALETTE: list[Color] = list(Color)
"""
Colors assigned to indicators by default, cycled through in the order of the
indicators passed to the chart.
"""

BUY_MARKER: MplPath = MplPath(
    [(0, 0), (-1, -2), (1, -2), (0, 0)],
    [MplPath.MOVETO, MplPath.LINETO, MplPath.LINETO, MplPath.CLOSEPOLY],
)
"""
Upward-pointing triangle marking buy fills.

Its tip is at the origin, which matplotlib anchors to the data point, so the tip
points exactly at the fill price.
"""

SELL_MARKER: MplPath = MplPath(
    [(0, 0), (-1, 2), (1, 2), (0, 0)],
    [MplPath.MOVETO, MplPath.LINETO, MplPath.LINETO, MplPath.CLOSEPOLY],
)
"""
Downward-pointing triangle marking sell fills.

Its tip is at the origin, which matplotlib anchors to the data point, so the tip
points exactly at the fill price.
"""


@dataclass(frozen=True, kw_only=True)
class _ResolvedIndicatorPlotConfig:
    """
    Plot configuration for a single indicator, with the fields the user left at None
    filled in with their defaults, so that no field is None.

    Parameters:
        plot_group:
            Panel assignment for the indicator (see `PlotGroup`).
        style:
            Rendering style for the indicator.
        color:
            Color for the indicator.
        hidden:
            If True, the indicator is excluded from the chart.
    """

    plot_group: PlotGroup
    style: PlotStyle
    color: Color | HexColor
    hidden: bool


def indicator_values(
    bar: NewBar, indicators: tuple[IndicatorBase, ...]
) -> dict[IndicatorName, float]:
    """
    Update the indicators with the bar and return their decoded values after it.

    Parameters:
        bar:
            The bar to feed into the indicators.
        indicators:
            The indicators to update.

    Returns:
        Mapping of each indicator's name to its value (`NaN` during warmup).
    """
    values: dict[IndicatorName, float] = {}
    for indicator in indicators:
        indicator.update(bar)
        value = indicator[bar.instrument, bar.bar_interval, -1]
        values[indicator.name] = value
    return values


def generate_price_charts(
    events: Iterable[EventMessageBase],
    config: ChartConfig | None = None,
    indicators: Iterable[IndicatorBase] = (),
) -> dict[InstrumentBase, Figure]:
    """
    Generate one price chart per instrument from a list of event messages.

    Events are grouped by the instrument they relate to; events not related to an
    instrument (e.g., `ShutdownDecided`) are ignored.
    Every instrument gets a figure, even one without bars (e.g., with only a fill from
    a position restored on reconnect), so that no instrument activity goes unnoticed.

    Each figure consists of the following panels, from top to bottom: the position
    panel (signed position size), panels for indicators with negative plot groups, the
    price panel (price bars, indicators with plot group 0, fill markers, and profit and
    loss shading around the cost basis while a position is open), and panels for
    indicators with positive plot groups.
    The background of all panels is shaded while a position is open.
    If the event messages start with a position open (e.g., the event messages around
    a roundtrip), the position panel and the background shading show it from the
    first bar on; the profit and loss shading starts at the first fill, since the
    cost basis before it is unknown.

    Bars are taken from `NewBar` events, and indicator values are computed by feeding
    these bars to `indicators`; fills and position data are taken from `Fill` events.

    Indicator plot configs are resolved per instrument (because of the possibility of
    multi-strategy runs): by default, indicators on the price scale are drawn on the
    price panel and all others each on their own panel below it, with colors assigned
    from the `Color` palette.
    Fields set in `config` override these defaults; fields left at None keep them.

    Parameters:
        events:
            Event messages to chart (e.g., all events recorded by `PickleRecorder`, or
                a pre-filtered slice of them).
        config:
            Chart configuration. If None, all defaults are used.
        indicators:
            Fresh (not yet updated) instances of the indicators to draw (e.g., the same
                ones the strategy registered: `[SMA(10, Close()), SMA(20, Close())]`).

    Returns:
        Mapping of each instrument found in `events` to its figure.

    Implementation Note:
        Each fill is drawn on the bar it happened in, which is the next bar of its
        instrument in recording order: a bar is only completed once its aggregation
        period has ended, so the fills that happened during the period are recorded
        before its `NewBar` (as for the extraction of roundtrips).
        Timestamps cannot be used instead, since in backtests they are wall-clock times
        unrelated to the bars' aggregation periods.
        Instruments without bars have no market time at all, so their fills are drawn
        at their own timestamps.

        Figures are created via `Figure` instead of `pyplot`, so they are not kept
        alive in pyplot's global figure registry, which matters when generating many
        charts (e.g., one per roundtrip).
    """

    indicators = tuple(indicators)
    events = list(events)
    values = {
        event: indicator_values(event, indicators)
        for event in events
        if isinstance(event, NewBar)
    }
    return price_charts_from_values(events, indicators, values, config)


def price_charts_from_values(
    events: list[EventMessageBase],
    indicators: tuple[IndicatorBase, ...],
    values: dict[NewBar, dict[IndicatorName, float]],
    config: ChartConfig | None = None,
) -> dict[InstrumentBase, Figure]:
    """
    Generate one price chart per instrument (see `generate_price_charts`) from event
    messages and indicator values computed beforehand (e.g., over more bars than are
    charted, so that the charted indicators are warmed up).

    Parameters:
        events:
            Event messages to chart.
        indicators:
            The indicators whose values to draw.
        values:
            Values of the indicators after each bar in `events`.
        config:
            Chart configuration. If None, all defaults are used.

    Returns:
        Mapping of each instrument found in `events` to its figure.
    """
    figures: dict[InstrumentBase, Figure] = {}
    chart_config = config or ChartConfig()

    # ——————————————————————————————————————————————————————————————————————————————————
    # Group events by the instrument they are associated to and their type
    events_by_instrument_and_type: dict[InstrumentBase, dict[type, list[Any]]] = (
        defaultdict(lambda: defaultdict(list))
    )

    # Index of the bar each fill happened in: the number of bars of its instrument
    # recorded before it (see the implementation note of `generate_price_charts`)
    bars_recorded: dict[InstrumentBase, int] = defaultdict(int)
    fill_bar_indices: dict[InstrumentBase, list[int]] = defaultdict(list)
    # Event messages that report a position (fills and restored positions), each with
    # the index of its bar
    position_reports: dict[
        InstrumentBase, list[tuple[int, Fill | PositionRestored]]
    ] = defaultdict(list)

    for event in events:
        if isinstance(event, InstrumentRelated):
            events_by_instrument_and_type[event.instrument][type(event)].append(event)
            if isinstance(event, NewBar):
                bars_recorded[event.instrument] += 1
            elif isinstance(event, Fill):
                fill_bar_indices[event.instrument].append(
                    bars_recorded[event.instrument]
                )
            if isinstance(event, (Fill, PositionRestored)):
                position_reports[event.instrument].append(
                    (bars_recorded[event.instrument], event)
                )

    # ——————————————————————————————————————————————————————————————————————————————————
    # Construct the figure for each instrument
    for instrument, events_by_type_dict in events_by_instrument_and_type.items():
        bars: list[NewBar] = events_by_type_dict[NewBar]

        # ——————————————————————————————————————————————————————————————————————————————
        # Resolve each indicator's plot config (overwrite defaults with user config)

        # Defaults: price-scale indicators on the price panel, all others each on
        # their own panel, solid lines, and colors from the palette; only the fields
        # the user set (not None) override them
        auto_plot_groups = count(1)
        plot_configs: dict[IndicatorName, _ResolvedIndicatorPlotConfig] = {}
        for i, indicator in enumerate(indicators if bars else ()):
            default_plot_group = (
                0 if indicator.ON_PRICE_SCALE else next(auto_plot_groups)
            )
            user = chart_config.indicators.get(indicator.name, IndicatorPlotConfig())
            plot_configs[indicator.name] = _ResolvedIndicatorPlotConfig(
                plot_group=(
                    user.plot_group
                    if user.plot_group is not None
                    else default_plot_group
                ),
                style=user.style or PlotStyle.SOLID,
                color=user.color or PALETTE[i % len(PALETTE)],
                hidden=user.hidden,
            )

        # ——————————————————————————————————————————————————————————————————————————————
        # Create an empty figure with the necessary panels (resolved via plot groups)

        # Determine which panels are needed (position panel + price panel + one panel
        # per distinct plot group)
        plot_groups: set[int] = {POSITION_PANEL_PLOT_GROUP, 0}  # always needed plots
        for plot_config in plot_configs.values():
            if not plot_config.hidden:
                plot_groups.add(plot_config.plot_group)
        panel_order: list[int] = sorted(plot_groups)

        # Determine panel heights; height_ratios[i] is the height of panel_order[i]
        height_ratios: list[int] = []
        for plot_group in panel_order:
            if plot_group == POSITION_PANEL_PLOT_GROUP:
                height_ratios.append(2)
            elif plot_group == 0:
                height_ratios.append(9)
            else:
                height_ratios.append(3)

        # Create the figure; axes[i] is the panel of panel_order[i]
        figure: Figure = Figure(figsize=(16, sum(height_ratios)))
        axes = figure.subplots(
            nrows=len(panel_order),
            sharex=True,
            gridspec_kw={"height_ratios": height_ratios},
        )
        axes_by_plot_group: dict[int, Axes] = dict(zip(panel_order, axes))

        # ——————————————————————————————————————————————————————————————————————————————
        # Draw the price bars onto the price panel

        price_axes = axes_by_plot_group[0]

        for bar in bars:
            # Matplotlib dates are days since 1970-01-01, like Unix time
            x = bar.period_start / NS_PER_DAY
            interval_days = bar.bar_interval / ONE_DAY
            bar_open = PRICE_ENCODING.decode(bar.open)
            bar_high = PRICE_ENCODING.decode(bar.high)
            bar_low = PRICE_ENCODING.decode(bar.low)
            bar_close = PRICE_ENCODING.decode(bar.close)

            match chart_config.bar_style:
                case BarStyle.CANDLESTICK:
                    candle_width = interval_days * 0.8
                    body_bottom = min(bar_open, bar_close)
                    body_top = max(bar_open, bar_close)
                    price_axes.add_patch(
                        FancyBboxPatch(
                            (x - candle_width / 2, body_bottom),
                            candle_width,
                            (body_top - body_bottom) or (bar_high - bar_low) * 0.01,
                            boxstyle="square,pad=0",
                            facecolor="white" if bar_close > bar_open else "black",
                            edgecolor="black",
                            lw=0.5,
                            alpha=0.7,
                        )
                    )
                    if body_bottom > bar_low:
                        price_axes.plot(
                            [x, x],
                            [bar_low, body_bottom],
                            color="black",
                            lw=0.8,
                            alpha=0.7,
                        )
                    if body_top < bar_high:
                        price_axes.plot(
                            [x, x],
                            [body_top, bar_high],
                            color="black",
                            lw=0.8,
                            alpha=0.7,
                        )

                case BarStyle.HL_BAR:
                    price_axes.plot(
                        [x, x],
                        [bar_low, bar_high],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )

                case BarStyle.HLC_BAR:
                    tick_width = interval_days * 0.3
                    price_axes.plot(
                        [x, x],
                        [bar_low, bar_high],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )
                    price_axes.plot(
                        [x, x + tick_width],
                        [bar_close, bar_close],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )

                case BarStyle.OHLC_BAR:
                    tick_width = interval_days * 0.3
                    price_axes.plot(
                        [x, x],
                        [bar_low, bar_high],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )
                    price_axes.plot(
                        [x - tick_width, x],
                        [bar_open, bar_open],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )
                    price_axes.plot(
                        [x, x + tick_width],
                        [bar_close, bar_close],
                        color="black",
                        lw=0.8,
                        alpha=0.7,
                    )

        # ——————————————————————————————————————————————————————————————————————————————
        # Draw the indicators onto their panels

        for name, plot_config in plot_configs.items():
            if plot_config.hidden:
                continue

            # Collect the indicator's values over time (skipping NaNs from warmup)
            indicator_x: list[float] = []
            indicator_y: list[float] = []
            for bar in bars:
                value = values[bar][name]
                if math.isnan(value):
                    continue
                indicator_x.append(bar.period_start / NS_PER_DAY)
                indicator_y.append(value)

            indicator_axes = axes_by_plot_group[plot_config.plot_group]
            color = plot_config.color

            match plot_config.style:
                case PlotStyle.HISTOGRAM:
                    bar_interval = bars[0].bar_interval
                    indicator_axes.bar(
                        indicator_x,
                        indicator_y,
                        width=bar_interval / ONE_DAY * 0.8,
                        color=color,
                        alpha=0.7,
                        label=name,
                    )
                case _:
                    indicator_axes.plot(
                        indicator_x,
                        indicator_y,
                        lw=1.2,
                        color=color,
                        linestyle=LINESTYLES[plot_config.style],
                        label=name,
                    )

        # Add a legend to every panel that has labeled plots
        for panel_axes in axes_by_plot_group.values():
            if panel_axes.get_legend_handles_labels()[1]:
                panel_axes.legend(loc="upper left", fontsize=8)

        # ——————————————————————————————————————————————————————————————————————————————
        # Draw the fill markers onto the price panel

        # Each fill is drawn on the bar it happened in (the first bar completing at or
        # after the fill); fills after the last bar go one interval past it, and fills
        # of instruments without bars are drawn at their own timestamp
        fill_xs: list[float] = []  # x position of each fill, reused for the cost basis
        for fill, k in zip(events_by_type_dict[Fill], fill_bar_indices[instrument]):
            if k < len(bars):
                # Fill happened during the k-th bar
                bar = bars[k]
                x = bar.period_start / NS_PER_DAY
            elif bars:
                # Fill happened after the last bar: draw it one interval past it
                bar = bars[-1]
                x = bar.period_start / NS_PER_DAY + bar.bar_interval / ONE_DAY
            else:
                # No bars (fills-only instrument): only the fill's own time exists
                x = fill.timestamp / NS_PER_DAY
            fill_xs.append(x)

            is_buy = fill.trade_side is TradeSide.BUY
            price_axes.scatter(
                x,
                PRICE_ENCODING.decode(fill.fill_price),
                marker=BUY_MARKER if is_buy else SELL_MARKER,
                color="green" if is_buy else "red",
                edgecolors="green" if is_buy else "red",
                s=80,
                lw=0.5,
                zorder=5,
            )

        # ——————————————————————————————————————————————————————————————————————————————
        # Shade profit and loss zones around the cost basis while a position is open

        # Split the fills into one segment per position (entry to exit, or to a flip
        # between long and short); each segment is a step line of the cost basis
        segments: list[tuple[list[float], list[float], bool]] = []
        segment_x: list[float] = []
        segment_y: list[float] = []
        segment_is_long = True

        for fill, x in zip(events_by_type_dict[Fill], fill_xs):
            is_flat = fill.position_cost_basis is None
            is_flip = not is_flat and (fill.signed_position_size > 0) != segment_is_long
            if segment_y and (is_flat or is_flip):
                segment_x.append(x)
                segment_y.append(segment_y[-1])
                segments.append((segment_x, segment_y, segment_is_long))
                segment_x, segment_y = [], []
            if not is_flat:
                segment_x.append(x)
                segment_y.append(PRICE_ENCODING.decode(fill.position_cost_basis))
                segment_is_long = fill.signed_position_size > 0

        # A position still open at the end of the data runs to the last bar
        if segment_y:
            if bars:
                last_bar = bars[-1]
                segment_x.append(max(last_bar.period_start / NS_PER_DAY, segment_x[-1]))
            else:
                segment_x.append(segment_x[-1])
            segment_y.append(segment_y[-1])
            segments.append((segment_x, segment_y, segment_is_long))

        # Shade above and below each segment (extended by half a bar on both ends);
        # the y-limits are fixed first so the shading doesn't stretch the price axis
        if bars:
            first_bar = bars[0]
            half_bar = first_bar.bar_interval / ONE_DAY / 2
        else:
            half_bar = 0
        y_min, y_max = price_axes.get_ylim()

        for segment_x, segment_y, is_long in segments:
            shade_x = (
                [segment_x[0] - half_bar] + segment_x[1:] + [segment_x[-1] + half_bar]
            )
            shade_y = segment_y + [segment_y[-1]]
            price_axes.fill_between(
                shade_x,
                shade_y,
                y_max,
                step="post",
                color="green" if is_long else "red",
                alpha=0.08,
                zorder=0,
            )
            price_axes.fill_between(
                shade_x,
                y_min,
                shade_y,
                step="post",
                color="red" if is_long else "green",
                alpha=0.08,
                zorder=0,
            )
        price_axes.set_ylim(y_min, y_max)

        # ——————————————————————————————————————————————————————————————————————————————
        # Draw the position size onto the position panel

        position_axes = axes_by_plot_group[POSITION_PANEL_PLOT_GROUP]

        # The position before the first fill, which is not flat if the events start
        # with a position open (e.g., the events around a roundtrip)
        position_before_first_fill = 0
        first_report = next(iter(position_reports[instrument]), None)
        if first_report is not None and isinstance(first_report[1], Fill):
            first_fill = first_report[1]
            position_before_first_fill = first_fill.signed_position_size - (
                first_fill.filled_qty
                if first_fill.trade_side is TradeSide.BUY
                else -first_fill.filled_qty
            )

        # Position after the last fill or restored position of each bar, keyed by bar
        # index
        position_after_bar: dict[int, int] = {}
        for k, report in position_reports[instrument]:
            position_after_bar[k] = report.signed_position_size

        # One position bar per bar interval from the first to the last bar; each shows
        # the larger of the positions before and after it (so entry and exit bars show
        # the position), and gaps without bars carry the position forward
        position_x: list[float] = []
        position_size: list[int] = []
        if bars:
            first_bar, last_bar = bars[0], bars[-1]
            interval_days = first_bar.bar_interval / ONE_DAY
            interval_ns = round(interval_days * NS_PER_DAY)
            bar_index_by_period_start: dict[int, int] = {
                bar.period_start: k for k, bar in enumerate(bars)
            }

            position = position_before_first_fill
            for period_start in range(
                first_bar.period_start, last_bar.period_start + interval_ns, interval_ns
            ):
                bar_index = bar_index_by_period_start.get(period_start)
                if bar_index is None:
                    shown = position
                else:
                    position_before = position
                    position = position_after_bar.get(bar_index, position)
                    shown = (
                        position
                        if abs(position) >= abs(position_before)
                        else position_before
                    )
                if shown != 0:
                    position_x.append(period_start / NS_PER_DAY)
                    position_size.append(shown)

            if position_x:
                position_axes.bar(
                    position_x,
                    position_size,
                    width=interval_days * 0.8,
                    color="black",
                    alpha=0.5,
                    label="Position Size",
                )
                position_axes.legend(loc="upper left", fontsize=8)

        position_axes.axhline(y=0, color="gray", lw=0.5, ls="-")

        # ——————————————————————————————————————————————————————————————————————————————
        # Shade the background of all panels while a position is open

        # One span per position, from its entry bar to its exit bar (both included);
        # flips keep the position open, a position open at the start of the data runs
        # from the first bar, and a position still open at the end of the data runs to
        # the last bar
        position_spans: list[tuple[float, float]] = []
        entry_x: float | None = None
        if position_before_first_fill != 0:
            entry_x = fill_xs[0]  # without bars, the first fill is the earliest point
            if bars:
                entry_x = bars[0].period_start / NS_PER_DAY
        for fill, x in zip(events_by_type_dict[Fill], fill_xs):
            if fill.position_cost_basis is not None and entry_x is None:
                entry_x = x
            elif fill.position_cost_basis is None and entry_x is not None:
                position_spans.append((entry_x, x))
                entry_x = None
        if entry_x is not None:
            if bars:
                last_bar = bars[-1]
                position_spans.append(
                    (entry_x, max(last_bar.period_start / NS_PER_DAY, entry_x))
                )
            else:
                position_spans.append((entry_x, fill_xs[-1]))

        for start_x, end_x in position_spans:
            for panel_axes in axes_by_plot_group.values():
                panel_axes.axvspan(
                    start_x - half_bar,
                    end_x + half_bar,
                    color="lightgray",
                    alpha=0.1,
                    zorder=0,
                )

        # ——————————————————————————————————————————————————————————————————————————————
        # Style the figure (x-range, date axis, title, panel spacing)

        bottom_axes = axes_by_plot_group[panel_order[-1]]

        if bars:
            first_bar, last_bar = bars[0], bars[-1]
            bar_interval = first_bar.bar_interval
            interval_days = bar_interval / ONE_DAY

            # One bar interval of padding on both sides (on the right, past the last
            # bar or the last fill, whichever is later)
            bottom_axes.set_xlim(
                first_bar.period_start / NS_PER_DAY - interval_days,
                max([last_bar.period_start / NS_PER_DAY, *fill_xs]) + interval_days,
            )

            tick_locator: mdates.DateLocator
            if bar_interval < timedelta(minutes=1):
                tick_locator = mdates.SecondLocator(bysecond=range(0, 60, 10))
            elif bar_interval < timedelta(hours=1):
                tick_locator = mdates.MinuteLocator(byminute=range(0, 60, 10))
            else:
                tick_locator = mdates.HourLocator(byhour=range(0, 24, 8))
            bottom_axes.xaxis.set_major_locator(tick_locator)

            start_ns, end_ns = first_bar.period_start, last_bar.period_start
            seconds = int(bar_interval.total_seconds())
            if seconds % 3_600 == 0:
                interval_text = f"  {seconds // 3_600} HOUR"
            elif seconds % 60 == 0:
                interval_text = f"  {seconds // 60} MINUTE"
            else:
                interval_text = f"  {seconds} SECOND"
        else:
            # No bars: the time range comes from the instrument's own events
            timestamps = [
                e.timestamp for es in events_by_type_dict.values() for e in es
            ]
            start_ns, end_ns = min(timestamps), max(timestamps)
            bottom_axes.set_xlim(
                start_ns / NS_PER_DAY - timedelta(minutes=1) / ONE_DAY,
                end_ns / NS_PER_DAY + timedelta(minutes=1) / ONE_DAY,
            )
            interval_text = ""

        bottom_axes.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d %H:%M:%S"))
        bottom_axes.tick_params(axis="x", labelrotation=90, labelsize=8)

        # Title: instrument, bar interval, and time range
        start_text, end_text = (
            TIMESTAMP_ENCODING.decode(ns).strftime("%Y-%m-%d %H:%M:%S")
            for ns in (start_ns, end_ns)
        )
        figure.suptitle(
            f"{instrument}{interval_text}  {start_text} to {end_text}",
            fontsize=10,
        )

        # Tighten the panel spacing and margins, leaving 0.2 inches for the title
        figure.tight_layout(rect=(0, 0, 1, 1 - 0.2 / figure.get_figheight()))

        figures[instrument] = figure

    return figures
