from datetime import date, datetime
from unittest.mock import Mock

import pytest
from yfinance.exceptions import YFPricesMissingError, YFRateLimitError

from opentickertx.source import Bar, HistoryRateLimitError
from opentickertx.yahoo_shares import yahoo_share_bars


def test_share_history_keeps_yahoos_prices_and_defaults_missing_volume_to_zero():
    values = {"Open": 8.125, "High": 9.5, "Low": 8.0, "Close": 9.125}
    ticker = Mock()
    ticker.return_value.history.return_value.iterrows.return_value = [
        (datetime(2024, 1, 2), values),
        (datetime(2024, 1, 3), values | {"Volume": 1000}),
        (datetime(2024, 1, 4), values),
    ]

    assert yahoo_share_bars("AAA", date(2024, 1, 2), date(2024, 1, 3), ticker) == [
        Bar("AAA", date(2024, 1, 2), 8.125, 9.5, 8.0, 9.125, None, 0, source="yahoo"),
        Bar("AAA", date(2024, 1, 3), 8.125, 9.5, 8.0, 9.125, None, 1000, source="yahoo"),
    ]
    ticker.assert_called_once_with("AAA.NS")
    ticker.return_value.history.assert_called_once_with(
        start="2024-01-02", end="2024-01-04", auto_adjust=False, raise_errors=True
    )


@pytest.mark.parametrize(
    "reason",
    [
        "No data found, symbol may be delisted",
        "Data doesn't exist for startDate = 1, endDate = 2",
    ],
)
def test_a_range_yahoo_has_no_data_for_is_an_empty_answer_not_a_failure(reason):
    ticker = Mock()
    ticker.return_value.history.side_effect = YFPricesMissingError("AAA.NS", "", reason)

    assert yahoo_share_bars("AAA", date(2024, 1, 1), date(2024, 1, 2), ticker) == []


def test_share_history_translates_yahoo_rate_limit():
    ticker = Mock()
    ticker.return_value.history.side_effect = YFRateLimitError()

    with pytest.raises(HistoryRateLimitError):
        yahoo_share_bars("AAA", date(2024, 1, 1), date(2024, 1, 2), ticker)


@pytest.mark.parametrize(
    ("debug_info", "reason"),
    [("(Yahoo status_code = 500)", None), ("", None), ("", "Internal Server Error")],
)
def test_a_yahoo_error_body_is_a_failure_not_an_empty_answer(debug_info, reason):
    ticker = Mock()
    ticker.return_value.history.side_effect = YFPricesMissingError("AAA.NS", debug_info, reason)

    with pytest.raises(YFPricesMissingError):
        yahoo_share_bars("AAA", date(2024, 1, 1), date(2024, 1, 2), ticker)
