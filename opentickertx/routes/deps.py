from typing import Annotated

import duckdb
from fastapi import Depends, Request

from opentickertx.quotes import DelayedQuotes
from opentickertx.zerodha import Zerodha


def get_con(request: Request) -> duckdb.DuckDBPyConnection:
    # A cursor per request: the refresh job writes on its own thread while routes read.
    return request.app.state.con.cursor()


# Route handlers take `con: Con`.
Con = Annotated[duckdb.DuckDBPyConnection, Depends(get_con)]


def get_quotes(request: Request) -> DelayedQuotes:
    return request.app.state.quotes


Quotes = Annotated[DelayedQuotes, Depends(get_quotes)]


def get_zerodha(request: Request) -> Zerodha:
    return request.app.state.zerodha


ZerodhaDep = Annotated[Zerodha, Depends(get_zerodha)]
