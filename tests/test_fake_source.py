from datetime import date
from pathlib import Path

from opentickertx.fake_source import FakeMarketSource

FIXTURES = Path(__file__).parent / "fixtures"


def test_fake_source_reads_fixtures_and_filters_by_range():
    source = FakeMarketSource(FIXTURES)

    assert [i.symbol for i in source.list_instruments()] == ["AAA", "NIFTY 50"]
    bars = source.fetch_bars("AAA", date(2026, 11, 19), date(2026, 11, 19))
    assert [b.close for b in bars] == [105.0]
    assert source.fetch_quotes(["AAA"]) == []
    assert source.fetch_index_constituents("NIFTY 50") == []
