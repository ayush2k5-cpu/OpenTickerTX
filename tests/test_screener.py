import pytest


@pytest.fixture
def universe(seed):
    seed.instruments("AAA", "BBB", "CCC", "DDD")
    seed.metrics_latest("AAA", last_close=100, rsi_14=25, return_3m=30, golden_cross=True)
    seed.metrics_latest("BBB", last_close=200, rsi_14=50, return_3m=10, golden_cross=False)
    seed.metrics_latest("CCC", last_close=300, rsi_14=75, return_3m=20, golden_cross=True)
    seed.metrics_latest("DDD", last_close=400, rsi_14=None, return_3m=40)


def run(client, **definition):
    return client.post("/api/screener/run", json=definition)


def symbols(response):
    assert response.status_code == 200, response.text
    return [row["symbol"] for row in response.json()["rows"]]


def test_fields_registry_lists_grouped_described_fields(client):
    fields = client.get("/api/screener/fields").json()

    assert 36 <= len(fields) <= 38
    assert {f["group"] for f in fields} == {
        "price",
        "volume",
        "technical",
        "valuation",
        "growth",
        "profitability",
        "score",
    }
    assert all("sql" not in f for f in fields)
    assert all(
        f["label"] and f["description"] and f["type"] in ("number", "boolean") for f in fields
    )
    assert len({f["id"] for f in fields}) == len(fields)


def test_no_conditions_returns_every_equity_with_default_columns(client, universe, seed):
    seed.con.execute("INSERT INTO instruments (symbol, name, is_index) VALUES ('NIFTY', 'N', TRUE)")
    seed.metrics_latest("NIFTY", last_close=1)

    body = run(client).json()

    assert body["count"] == 4
    assert body["columns"] == ["last_close", "day_change_pct", "score"]
    assert [r["symbol"] for r in body["rows"]] == ["AAA", "BBB", "CCC", "DDD"]


def test_conditions_combine_with_and(client, universe):
    response = run(
        client,
        conditions=[
            {"field": "return_3m", "op": "gt", "value": 15},
            {"field": "last_close", "op": "lt", "value": 350},
        ],
    )

    assert symbols(response) == ["AAA", "CCC"]
    assert response.json()["columns"] == ["return_3m", "last_close", "score"]
    assert response.json()["rows"][0] == {
        "symbol": "AAA",
        "name": "AAA",
        "return_3m": 30,
        "last_close": 100,
        "score": None,
    }


def test_between_is_inclusive_and_skips_missing_values(client, universe):
    response = run(
        client, conditions=[{"field": "rsi_14", "op": "between", "value": 25, "value_to": 75}]
    )

    assert symbols(response) == ["AAA", "BBB", "CCC"]


def test_is_true_matches_only_true(client, universe):
    response = run(client, conditions=[{"field": "golden_cross", "op": "is_true"}])

    assert symbols(response) == ["AAA", "CCC"]


def test_sort_and_limit_with_count_of_all_matches(client, universe):
    response = run(
        client,
        conditions=[{"field": "last_close", "op": "gt", "value": 0}],
        sort={"field": "return_3m", "ascending": False},
        limit=2,
    )

    assert symbols(response) == ["DDD", "AAA"]
    assert response.json()["count"] == 4


def test_sort_by_field_outside_conditions_adds_a_column(client, universe):
    response = run(client, sort={"field": "rsi_14", "ascending": True})

    assert symbols(response) == ["AAA", "BBB", "CCC", "DDD"]
    assert response.json()["columns"] == ["last_close", "day_change_pct", "rsi_14", "score"]


@pytest.mark.parametrize(
    "definition",
    [
        {"conditions": [{"field": "nope", "op": "gt", "value": 1}]},
        {
            "conditions": [
                {"field": "last_close; DROP TABLE metrics_latest", "op": "gt", "value": 1}
            ]
        },
        {"conditions": [{"field": "last_close", "op": "like", "value": 1}]},
        {"conditions": [{"field": "last_close", "op": "gt"}]},
        {"conditions": [{"field": "last_close", "op": "is_true"}]},
        {"conditions": [{"field": "golden_cross", "op": "gt", "value": 1}]},
        {"conditions": [{"field": "last_close", "op": "between", "value": 9, "value_to": 1}]},
        {"conditions": [{"field": "last_close", "op": "between", "value": 1}]},
        {"sort": {"field": "last_close; DROP TABLE metrics_latest"}},
        {"universe": "nifty1000"},
        {"limit": 0},
        {"limit": 100000},
        {"where": "1=1"},
    ],
)
def test_invalid_definitions_return_422(client, universe, definition):
    assert run(client, **definition).status_code == 422


@pytest.mark.parametrize("value", ["1 OR 1=1", "1; DROP TABLE metrics_latest", "'"])
def test_injection_in_a_value_is_rejected_and_changes_nothing(client, universe, seed, value):
    body = {"conditions": [{"field": "last_close", "op": "gt", "value": value}]}
    assert client.post("/api/screener/run", json=body).status_code == 422
    assert seed.con.execute("SELECT count(*) FROM metrics_latest").fetchone()[0] == 4
