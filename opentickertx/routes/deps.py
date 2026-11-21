from typing import Annotated

import duckdb
from fastapi import Depends, Request

from opentickertx.quotes import DelayedQuotes


def get_con(request: Request) -> duckdb.DuckDBPyConnection:
    # A cursor per request: the refresh job writes on its own thread while routes read.
    return request.app.state.con.cursor()


# Route handlers take `con: Con`.
Con = Annotated[duckdb.DuckDBPyConnection, Depends(get_con)]


def get_quotes(request: Request) -> DelayedQuotes:
    return request.app.state.quotes


Quotes = Annotated[DelayedQuotes, Depends(get_quotes)]
