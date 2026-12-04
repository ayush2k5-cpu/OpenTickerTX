import io
import zipfile
from datetime import date
from urllib.error import HTTPError

import pytest

from opentickertx.bhavcopy import fetch_day

DAY = date(2026, 11, 20)
HEADER = (
    "TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,PrvsClsgPric,"
    "TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd"
)


def archive(*lines: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("day.csv", "\n".join([HEADER, *lines]))
    return buffer.getvalue()


def test_reads_share_rows_and_leaves_other_securities():
    data = archive(
        "2026-11-20,AAA,EQ,10,12,9,11,10.5,100,1100,7",
        "2026-11-20,AAA,N1,1000,1000,1000,1000,1000,1,1000,1",
        "2026-11-20,BAD,EQ,,,,,,0,0,0",
    )

    (bar,) = fetch_day(DAY, lambda url: data)

    assert (bar.symbol, bar.close, bar.prev_close, bar.volume) == ("AAA", 11, 10.5, 100)
    assert (bar.turnover, bar.trades) == (1100, 7)


@pytest.mark.parametrize(("code", "missing"), [(404, True), (503, False)])
def test_only_a_missing_file_means_no_data(code, missing):
    def refuse(url):
        raise HTTPError(url, code, "no", {}, None)

    if missing:
        assert fetch_day(DAY, refuse) is None
    else:
        with pytest.raises(HTTPError):
            fetch_day(DAY, refuse)
