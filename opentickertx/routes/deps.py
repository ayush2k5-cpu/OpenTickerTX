from typing import Annotated

import duckdb
from fastapi import Depends, Request


def get_con(request: Request) -> duckdb.DuckDBPyConnection:
    # A cursor per request: the refresh job writes on its own thread while routes read.
    return request.app.state.con.cursor()


# Route handlers take `con: Con`.
Con = Annotated[duckdb.DuckDBPyConnection, Depends(get_con)]
