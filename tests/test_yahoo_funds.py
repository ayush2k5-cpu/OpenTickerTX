from types import SimpleNamespace

import pytest

from opentickertx.yahoo_funds import yahoo_is_fund


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        ({"longName": "Acme Gold ETF"}, True),
        ({"longName": "Acme Nifty 50 BeES"}, True),
        ({"longName": "Acme Bond Exchange Traded Fund, April 2031"}, True),
        ({"shortName": "ACMEAMC - ACMENIFTY"}, True),
        ({"longName": "NIFTY50 VALUE 20", "quoteType": "INDEX"}, True),
        ({"longName": "Acme Gold Fund", "quoteType": "ETF", "sector": "Financial Services"}, True),
        ({"longName": "Acme Fashions Limited", "quoteType": "EQUITY"}, False),
        ({"longName": "Brainbees Solutions Limited", "sector": "Consumer Cyclical"}, False),
        ({"longName": "Acme Mutual Fund Services Limited", "sector": "Financial Services"}, False),
        ({"longName": "Acme Fashions Limited"}, False),
        ({}, None),
        (None, None),
    ],
)
def test_funds_are_named_as_funds_and_have_no_sector(info, expected):
    asked = []

    def ticker(symbol):
        asked.append(symbol)
        return SimpleNamespace(info=info)

    assert yahoo_is_fund("ACME", ticker) is expected
    assert asked == ["ACME"]
