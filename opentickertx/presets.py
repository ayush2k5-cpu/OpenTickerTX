import json
from dataclasses import asdict
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from opentickertx.screener import ScreenDefinition


class Preset(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str
    description: str
    definition: ScreenDefinition


PRESETS: list[Preset] = [
    Preset(
        name="Rocket Fuel",
        description="High momentum stocks with 3-month return above 20% and trading above 50 and 200-day averages.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "return_3m", "op": "gt", "value": 20.0},
                {"field": "price_vs_sma_50_pct", "op": "gt", "value": 0.0},
                {"field": "price_vs_sma_200_pct", "op": "gt", "value": 0.0},
            ],
        ),
    ),
    Preset(
        name="Breakout Squad",
        description="Stocks knocking on the door of their 52-week high, within 2 percent of the peak.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "dist_high_52w_pct", "op": "lt", "value": 2.0},
            ],
        ),
    ),
    Preset(
        name="Volume Bomb",
        description="Unusual trading activity with latest volume surging to more than 3 times the 20-day average.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "volume_spike_ratio", "op": "gt", "value": 3.0},
            ],
        ),
    ),
    Preset(
        name="Comeback Kids",
        description="Oversold stocks near 52-week lows looking for a turnaround, with RSI below 35 and within 10 percent of low.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "rsi_14", "op": "lt", "value": 35.0},
                {"field": "dist_low_52w_pct", "op": "lt", "value": 10.0},
            ],
        ),
    ),
    Preset(
        name="Steady Stackers",
        description="Low volatility uptrending stocks trading above their 200-day average with positive 1-year returns.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "price_vs_sma_200_pct", "op": "gt", "value": 0.0},
                {"field": "volatility_20d", "op": "lt", "value": 25.0},
                {"field": "return_1y", "op": "gt", "value": 0.0},
            ],
        ),
    ),
]
