"""Plain-English signal text, generated in one place. States only, never advice."""


def _side(pct: float, days: int) -> str:
    where = "above" if pct >= 0 else "below"
    return f"Trading {where} its {days}-day average ({abs(pct):.1f}% {where})"


def signals(m: dict) -> list[str]:
    """State sentences for one metrics_latest row. Missing inputs produce no sentence."""
    out = []
    for days in (50, 200):
        pct = m.get(f"price_vs_sma_{days}_pct")
        if pct is not None:
            out.append(_side(pct, days) + ".")

    if m.get("golden_cross"):
        out.append("The 50-day average recently moved above the 200-day average.")
    if m.get("death_cross"):
        out.append("The 50-day average recently moved below the 200-day average.")

    rsi = m.get("rsi_14")
    if rsi is not None:
        zone = "in overbought territory" if rsi >= 70 else "in oversold territory"
        if 30 < rsi < 70:
            zone = "in the middle range"
        out.append(f"RSI (14) is {rsi:.0f}, {zone}.")

    if m.get("macd") is not None and m.get("macd_signal") is not None:
        side = "above" if m["macd"] > m["macd_signal"] else "below"
        out.append(f"The MACD line is {side} its signal line.")

    high, low = m.get("dist_high_52w_pct"), m.get("dist_low_52w_pct")
    if high is not None and high >= -2:
        out.append("Within 2% of its 52-week high.")
    if low is not None and low <= 5:
        out.append("Within 5% of its 52-week low.")

    spike = m.get("volume_spike_ratio")
    if spike is not None and spike >= 2:
        out.append(f"Volume is {spike:.1f} times its 20-day average.")
    return out
