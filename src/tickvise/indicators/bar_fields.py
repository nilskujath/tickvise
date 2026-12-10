"""
Provides the `Open`, `High`, `Low`, `Close`, and `Volume` indicator classes, each
extracting the corresponding field from a `NewBar` event.
"""

from ..core.encodings import PRICE_ENCODING
from ..core.events import NewBar
from .base import IndicatorName, IndicatorValue
from .base import IndicatorBase


class Open(IndicatorBase):
    """The open price of each bar."""

    @property
    def name(self) -> IndicatorName:
        return IndicatorName("Open")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        return IndicatorValue(PRICE_ENCODING.decode(bar.open))


class High(IndicatorBase):
    """The high price of each bar."""

    @property
    def name(self) -> IndicatorName:
        return IndicatorName("High")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        return IndicatorValue(PRICE_ENCODING.decode(bar.high))


class Low(IndicatorBase):
    """The low price of each bar."""

    @property
    def name(self) -> IndicatorName:
        return IndicatorName("Low")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        return IndicatorValue(PRICE_ENCODING.decode(bar.low))


class Close(IndicatorBase):
    """The close price of each bar."""

    @property
    def name(self) -> IndicatorName:
        return IndicatorName("Close")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        return IndicatorValue(PRICE_ENCODING.decode(bar.close))


class Volume(IndicatorBase):
    """The volume of each bar."""

    ON_PRICE_SCALE = False

    @property
    def name(self) -> IndicatorName:
        return IndicatorName("Volume")

    def _compute(self, bar: NewBar) -> IndicatorValue:
        return IndicatorValue(bar.volume)
