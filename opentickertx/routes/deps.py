from typing import Annotated

import duckdb
from fastapi import Depends, Request


def get_con(request: Request) -> duckdb.DuckDBPyConnection:
    return request.app.state.con


# Route handlers take `con: Con`.
Con = Annotated[duckdb.DuckDBPyConnection, Depends(get_con)]
