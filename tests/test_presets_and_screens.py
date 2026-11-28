import pytest


@pytest.fixture
def sample_metrics(seed):
    seed.instruments("RELIANCE", "TCS", "INFY", "HDFCBANK", "ITC")
    # Rocket Fuel: return_3m > 20, price_vs_sma_50_pct > 0, price_vs_sma_200_pct > 0
    # Breakout Squad: dist_high_52w_pct > -2
    # Volume Bomb: volume_spike_ratio > 3
    # Comeback Kids: rsi_14 < 35, dist_low_52w_pct < 10
    # Steady Stackers: price_vs_sma_200_pct > 0, volatility_20d < 25, return_1y > 0
    seed.metrics_latest(
        "RELIANCE",
        last_close=2500,
        return_3m=25,
        price_vs_sma_50_pct=5,
        price_vs_sma_200_pct=10,
        dist_high_52w_pct=-1.5,
        volume_spike_ratio=3.5,
        rsi_14=30,
        dist_low_52w_pct=5,
        volatility_20d=20,
        return_1y=15,
    )
    seed.metrics_latest(
        "TCS",
        last_close=3500,
        return_3m=5,
        price_vs_sma_50_pct=-2,
        price_vs_sma_200_pct=-5,
        dist_high_52w_pct=-15,
        volume_spike_ratio=1.0,
        rsi_14=60,
        dist_low_52w_pct=25,
        volatility_20d=15,
        return_1y=5,
    )


def test_presets_return_eight_items_with_descriptions(client):
    res = client.get("/api/presets")
    assert res.status_code == 200
    presets = res.json()
    assert len(presets) == 8

    names = [p["name"] for p in presets]
    assert names == [
        "Rocket Fuel",
        "Breakout Squad",
        "Volume Bomb",
        "Comeback Kids",
        "Steady Stackers",
        "Cash Machines",
        "Growth Rockets",
        "Bargain Bin",
    ]
    for p in presets:
        assert p["description"]
        assert len(p["definition"]["conditions"]) >= 1


def test_presets_run_without_error_on_fixture_data(client, sample_metrics, con):
    res = client.get("/api/presets")
    presets = res.json()
    # The last three presets filter on fundamentals, which this fixture has none of.
    for p in presets[:5]:
        # Test running via API
        run_res = client.post("/api/screener/run", json=p["definition"])
        assert run_res.status_code == 200, f"Preset {p['name']} failed: {run_res.text}"
        data = run_res.json()
        assert "count" in data
        assert "rows" in data
        assert data["count"] >= 1
        assert any(r["symbol"] == "RELIANCE" for r in data["rows"])


def test_saved_screens_crud_lifecycle(client):
    # Empty at start
    res = client.get("/api/screens")
    assert res.status_code == 200
    assert res.json() == []

    definition = {
        "universe": "all",
        "conditions": [{"field": "last_close", "op": "gt", "value": 100}],
        "sort": None,
        "limit": 100,
    }

    # Create saved screen
    create_res = client.post(
        "/api/screens",
        json={"name": "My Tech Screen", "definition": definition},
    )
    assert create_res.status_code == 201
    created = create_res.json()
    screen_id = created["id"]
    assert created["name"] == "My Tech Screen"
    assert created["definition"]["conditions"][0]["field"] == "last_close"

    # Listed in GET
    list_res = client.get("/api/screens")
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["id"] == screen_id

    # Duplicate name rejection
    dup_res = client.post(
        "/api/screens",
        json={"name": "my tech screen", "definition": definition},
    )
    assert dup_res.status_code == 409

    # Empty name rejection
    empty_res = client.post(
        "/api/screens",
        json={"name": "   ", "definition": definition},
    )
    assert empty_res.status_code == 422

    # Rename
    rename_res = client.put(
        f"/api/screens/{screen_id}",
        json={"name": "Renamed Tech Screen"},
    )
    assert rename_res.status_code == 200
    assert rename_res.json()["name"] == "Renamed Tech Screen"

    # Rename to duplicate of another screen rejection
    client.post(
        "/api/screens",
        json={"name": "Second Screen", "definition": definition},
    )
    dup_rename_res = client.put(
        f"/api/screens/{screen_id}",
        json={"name": "second screen"},
    )
    assert dup_rename_res.status_code == 409

    # Rename to empty rejection
    empty_rename = client.put(
        f"/api/screens/{screen_id}",
        json={"name": "  "},
    )
    assert empty_rename.status_code == 422

    # Delete
    del_res = client.delete(f"/api/screens/{screen_id}")
    assert del_res.status_code == 204

    # Delete 404
    assert client.delete(f"/api/screens/{screen_id}").status_code == 404

    # Verify deleted from list
    remaining = client.get("/api/screens").json()
    assert len(remaining) == 1
    assert remaining[0]["name"] == "Second Screen"


def test_list_screens_skips_invalid_stored_definition(client, con, caplog):
    valid = client.post("/api/screens", json={"name": "Valid", "definition": {}})
    assert valid.status_code == 201
    invalid_id = con.execute(
        "INSERT INTO saved_screens (name, definition) VALUES (?, ?) RETURNING id",
        ["Private name", '{"universe": "private universe"}'],
    ).fetchone()[0]

    response = client.get("/api/screens")

    assert response.status_code == 200
    assert response.json() == [valid.json()]
    assert caplog.messages == [f"Skipping invalid saved screen {invalid_id}"]


def test_saved_screen_names_are_limited_to_100_characters(client):
    name = "x" * 100
    response = client.post("/api/screens", json={"name": name, "definition": {}})
    assert response.status_code == 201
    screen_id = response.json()["id"]

    assert (
        client.post("/api/screens", json={"name": name + "x", "definition": {}}).status_code == 422
    )
    assert client.put(f"/api/screens/{screen_id}", json={"name": name + "x"}).status_code == 422
