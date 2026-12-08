from datetime import date
from urllib.error import URLError
from urllib.request import Request

import pytest

from opentickertx.amfi import CACHE_SECONDS, Amfi, AmfiError, _SameHostRedirects, parse

HEADER = (
    "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;"
    "Net Asset Value;Date"
)
SAMPLE = f"""Open Ended Schemes(Equity Scheme - Large Cap Fund)
{HEADER}

Made Up Mutual House
100001;INF000000001;-;Example Large Cap Fund;Direct Plan;Growth;110.5;04-Dec-2026
100002;INF000000002;INF000000003;Sample Bond Fund;;Payout;10.25;04-Dec-2026
100003;-;-;No Isin Fund;;;10;04-Dec-2026
100004;INF000000004;-;Bad Nav Fund;;;N.A.;04-Dec-2026
100005;INF000000005;-;Zero Nav Fund;;;0;04-Dec-2026
100006;INF000000006;-;Bad Date Fund;;;5;32-Foo-2026
"""


def test_parse_skips_headings_blanks_and_bad_rows_and_reads_both_isins():
    schemes = parse(SAMPLE)

    assert sorted(schemes) == ["INF000000001", "INF000000002", "INF000000003"]
    assert schemes["INF000000001"].name == "Example Large Cap Fund - Direct Plan - Growth"
    assert schemes["INF000000001"].nav == 110.5
    assert schemes["INF000000001"].nav_date == date(2026, 12, 4)
    assert schemes["INF000000002"] == schemes["INF000000003"]._replace(isin="INF000000002")
    assert schemes["INF000000002"].name == "Sample Bond Fund - Payout"


def test_parse_reads_month_names_whatever_the_case():
    row = "1;INF000000001;-;A;;;1;01-DEC-2026\n"
    assert parse(HEADER + "\n" + row)["INF000000001"].nav_date == date(2026, 12, 1)


@pytest.mark.parametrize(
    "text",
    [
        "Heading\n100001;INF000000001;-;A;;;1;04-Dec-2026\n",  # no header
        HEADER + "\nHeading only\n",  # no usable row
        HEADER + "\n1;-;-;A;;;1;04-Dec-2026\n",
        "",
    ],
)
def test_unusable_file_is_an_error(text):
    with pytest.raises(AmfiError):
        parse(text)


def test_list_is_kept_six_hours_and_a_failure_is_not_kept():
    now = [0.0]
    fetched = []

    def fetch():
        fetched.append(now[0])
        if len(fetched) == 2:
            raise OSError("down")
        return SAMPLE

    amfi = Amfi(fetch, lambda: now[0])
    assert amfi.schemes() is amfi.schemes()
    assert fetched == [0.0]

    now[0] = CACHE_SECONDS - 1
    amfi.schemes()
    assert fetched == [0.0]

    now[0] = CACHE_SECONDS
    with pytest.raises(AmfiError):
        amfi.schemes()
    assert amfi.schemes()["INF000000001"].nav == 110.5
    assert fetched == [0.0, CACHE_SECONDS, CACHE_SECONDS]


def test_redirects_stay_on_https_and_the_same_host():
    handler = _SameHostRedirects()
    request = Request("https://portal.amfiindia.com/spages/NAVAll.txt")
    for target in ("http://portal.amfiindia.com/x", "https://example.com/x"):
        with pytest.raises(URLError):
            handler.redirect_request(request, None, 302, "Found", {}, target)
    kept = handler.redirect_request(
        request, None, 302, "Found", {}, "https://portal.amfiindia.com/other"
    )
    assert kept.full_url == "https://portal.amfiindia.com/other"
