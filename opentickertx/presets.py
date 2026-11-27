from pydantic import BaseModel, ConfigDict

from opentickertx.screener import ScreenDefinition


class Preset(BaseModel):
    model_config = ConfigDict(strict=True)

    name: str
    description: str
    definition: ScreenDefinition


PRESETS: list[Preset] = [
    Preset(
        name="Rocket Fuel",
        description="Strong momentum: 3-month return above 20%, above 50 and 200-day averages.",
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
        description="Knocking on the door of the 52-week high, within 2 percent of it.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "dist_high_52w_pct", "op": "gt", "value": -2.0},
            ],
        ),
    ),
    Preset(
        name="Volume Bomb",
        description="Unusual activity: latest volume more than 3 times the 20-day average.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "volume_spike_ratio", "op": "gt", "value": 3.0},
            ],
        ),
    ),
    Preset(
        name="Comeback Kids",
        description="Oversold bounce hunters: RSI below 35, within 10 percent of 52-week low.",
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
        description="Calm uptrends: above 200-day average, volatility below 25%, 1-year gain.",
        definition=ScreenDefinition(
            universe="all",
            conditions=[
                {"field": "price_vs_sma_200_pct", "op": "gt", "value": 0.0},
                {"field": "volatility_20d", "op": "lt", "value": 25.0},
                {"field": "return_1y", "op": "gt", "value": 0.0},
            ],
        ),
    ),
    Preset(
        name="Cash Machines",
        description="Serious earners: ROE above 20%, net margin above 15%, debt below equity.",
        definition=ScreenDefinition(
            universe="nifty500",
            conditions=[
                {"field": "roe", "op": "gt", "value": 20.0},
                {"field": "net_margin", "op": "gt", "value": 15.0},
                {"field": "debt_to_equity", "op": "lt", "value": 1.0},
            ],
        ),
    ),
    Preset(
        name="Growth Rockets",
        description="Fast growers: revenue and EPS both up more than 20% a year over 3 years.",
        definition=ScreenDefinition(
            universe="nifty500",
            conditions=[
                {"field": "revenue_cagr_3y", "op": "gt", "value": 20.0},
                {"field": "eps_cagr_3y", "op": "gt", "value": 20.0},
            ],
        ),
    ),
    Preset(
        name="Bargain Bin",
        description="Cheap and still profitable: P/E under 15, P/B under 2, ROE above 12%.",
        definition=ScreenDefinition(
            universe="nifty500",
            conditions=[
                {"field": "pe", "op": "lt", "value": 15.0},
                {"field": "pb", "op": "lt", "value": 2.0},
                {"field": "roe", "op": "gt", "value": 12.0},
            ],
        ),
    ),
]
