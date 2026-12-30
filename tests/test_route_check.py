"""帰宅/避難ルート確認・車椅子/ベビーカールートのテスト。

外部API（Valhalla / Nominatim）はモックし、実サーバーには接続しない。
"""

import pytest

from wrgd.cli import run_route_check
from wrgd.route_check import (
    Place,
    RouteCandidate,
    RouteCheckClient,
    analyze_route,
    bridge_exclude_polygons,
    build_route_payload,
    decode_polyline6,
    find_low_spots,
    parse_coordinates,
    parse_route_response,
    parse_trace_response,
    rank_assessments,
    resample_points,
)


def _encode_polyline6(points):
    """テスト用にpolyline6へ符号化する。"""
    out = []
    prev_lat = prev_lon = 0
    for lat, lon in points:
        for value, prev in ((round(lat * 1e6), prev_lat), (round(lon * 1e6), prev_lon)):
            delta = value - prev
            coded = (delta << 1) if delta >= 0 else ~(delta << 1)
            while coded >= 0x20:
                out.append(chr((0x20 | (coded & 0x1F)) + 63))
                coded >>= 5
            out.append(chr(coded + 63))
        prev_lat, prev_lon = round(lat * 1e6), round(lon * 1e6)
    return "".join(out)


POINTS = [(35.1709, 136.8815), (35.1600, 136.8900), (35.1433, 136.9006)]


def test_parse_coordinates():
    place = parse_coordinates("35.1709, 136.8815")
    assert place is not None
    assert place.lat == pytest.approx(35.1709)
    assert parse_coordinates("名古屋駅") is None
    with pytest.raises(ValueError):
        parse_coordinates("999,999")


def test_decode_polyline6_roundtrip():
    decoded = decode_polyline6(_encode_polyline6(POINTS))
    assert len(decoded) == len(POINTS)
    for (lat, lon), (want_lat, want_lon) in zip(decoded, POINTS):
        assert lat == pytest.approx(want_lat, abs=1e-6)
        assert lon == pytest.approx(want_lon, abs=1e-6)


def test_build_route_payload_modes():
    start = Place("a", 35.0, 136.0)
    goal = Place("b", 35.1, 136.1)
    evac = build_route_payload(start, goal, "evac")
    assert evac["alternates"] == 2
    assert evac["costing_options"]["pedestrian"]["type"] == "foot"
    wheelchair = build_route_payload(start, goal, "wheelchair")
    options = wheelchair["costing_options"]["pedestrian"]
    assert options["type"] == "wheelchair"
    assert options["use_hills"] == 0.0
    assert options["step_penalty"] >= 300
    with pytest.raises(ValueError):
        build_route_payload(start, goal, "car")


def test_parse_route_response_with_alternates():
    shape = _encode_polyline6(POINTS)
    data = {
        "trip": {
            "summary": {"length": 4.6, "time": 3400},
            "legs": [{"shape": shape}],
        },
        "alternates": [
            {
                "trip": {
                    "summary": {"length": 4.7, "time": 3500},
                    "legs": [{"shape": shape}],
                }
            }
        ],
    }
    candidates = parse_route_response(data)
    assert len(candidates) == 2
    assert candidates[0].distance_m == pytest.approx(4600)
    assert len(candidates[0].points) == 3
    with pytest.raises(RuntimeError):
        parse_route_response({})


def test_parse_trace_response_merges_bridges_and_counts_steps():
    data = {
        "edges": [
            {
                "bridge": False,
                "use": "road",
                "length": 0.1,
                "begin_shape_index": 0,
                "end_shape_index": 1,
            },
            {
                "bridge": True,
                "use": "road",
                "length": 0.04,
                "names": ["山王橋"],
                "begin_shape_index": 1,
                "end_shape_index": 2,
            },
            {
                "bridge": True,
                "use": "road",
                "length": 0.03,
                "begin_shape_index": 2,
                "end_shape_index": 3,
            },
            {
                "bridge": False,
                "use": "steps",
                "length": 0.01,
                "begin_shape_index": 3,
                "end_shape_index": 4,
            },
        ]
    }
    bridges, steps = parse_trace_response(data, POINTS + [(35.14, 136.91)])
    assert len(bridges) == 1
    assert bridges[0].name == "山王橋"
    assert bridges[0].length_m == pytest.approx(70)
    assert steps == 1


def _candidate():
    return RouteCandidate(
        points=tuple(POINTS), distance_m=4600, duration_sec=3400, shape="x"
    )


def test_analyze_route_metrics_and_low_spot():
    # 25m間隔を想定した直線ルート。中央がくぼみ、後半が急坂。
    points = [(35.0 + i * 0.000225, 136.0) for i in range(41)]  # 約25m間隔
    elevations = [10.0] * 41
    for i in range(41):
        if i <= 20:
            elevations[i] = 10.0 - abs(i - 10) * -0.3  # 10地点目が最低
            elevations[i] = 7.0 + abs(i - 10) * 0.3
        else:
            elevations[i] = elevations[20] + (i - 20) * 2.5  # 10%の登り
    result = analyze_route(_candidate(), points, elevations, [], 0)
    assert result.ascent_m > 40
    assert result.steepest_gradient_pct > 8.3
    assert result.steep_share > 0
    assert len(result.low_spots) == 1
    assert result.low_spots[0].depth_m >= 1.5


def test_analyze_route_rejects_missing_elevation():
    points = [(35.0, 136.0), (35.001, 136.0)]
    with pytest.raises(ValueError):
        analyze_route(_candidate(), points, [1.0, float("nan")], [], 0)


def test_find_low_spots_flat_route_has_none():
    points = [(35.0 + i * 0.000225, 136.0) for i in range(41)]
    cumulative = [i * 25.0 for i in range(41)]
    assert find_low_spots(points, cumulative, [5.0] * 41) == []


def test_rank_assessments():
    points = [(35.0 + i * 0.000225, 136.0) for i in range(41)]
    flat = analyze_route(_candidate(), points, [5.0] * 41, [], 0)
    steep_elevations = [5.0 + i * 2.5 for i in range(41)]
    steep = analyze_route(_candidate(), points, steep_elevations, [], 2)
    assert rank_assessments([steep, flat], "wheelchair")[0] is flat
    bridged = analyze_route(
        _candidate(),
        points,
        [5.0] * 41,
        parse_trace_response(
            {
                "edges": [
                    {
                        "bridge": True,
                        "use": "road",
                        "length": 0.05,
                        "begin_shape_index": 0,
                        "end_shape_index": 1,
                    }
                ]
            },
            points,
        )[0],
        0,
    )
    assert rank_assessments([bridged, flat], "evac")[0] is flat


def test_bridge_exclude_polygons():
    bridges, _ = parse_trace_response(
        {
            "edges": [
                {
                    "bridge": True,
                    "use": "road",
                    "length": 0.05,
                    "begin_shape_index": 0,
                    "end_shape_index": 1,
                }
            ]
        },
        POINTS,
    )
    polygons = bridge_exclude_polygons(bridges)
    assert len(polygons) == 1
    assert polygons[0][0] == polygons[0][-1]  # 閉じたポリゴン


def test_resample_points():
    sampled = resample_points(POINTS, interval_m=100.0)
    assert sampled[0] == POINTS[0]
    assert sampled[-1] == POINTS[-1]
    assert len(sampled) > 10


def test_client_geocode_and_throttle():
    calls = []
    sleeps = []
    clock = [0.0]

    def fake_get(url):
        calls.append(url)
        return [{"display_name": "名古屋駅", "lat": "35.1709", "lon": "136.8815"}]

    client = RouteCheckClient(
        get=fake_get,
        sleep=lambda sec: sleeps.append(sec),
        clock=lambda: clock[0],
    )
    place = client.geocode("名古屋駅")
    assert place.lat == pytest.approx(35.1709)
    client.geocode("金山駅")
    assert sleeps  # 2回目は間隔を空ける
    assert "countrycodes=jp" in calls[0]


def test_client_geocode_not_found():
    client = RouteCheckClient(get=lambda url: [], sleep=lambda sec: None)
    with pytest.raises(RuntimeError):
        client.geocode("存在しない場所xyz")


def test_client_fetch_routes_and_trace_failure_fallback():
    shape = _encode_polyline6(POINTS)

    def fake_post(url, payload):
        if url.endswith("/route"):
            return {
                "trip": {
                    "summary": {"length": 4.6, "time": 3400},
                    "legs": [{"shape": shape}],
                }
            }
        raise OSError("down")

    client = RouteCheckClient(post=fake_post, sleep=lambda sec: None)
    candidates = client.fetch_routes(
        Place("a", 35.17, 136.88), Place("b", 35.14, 136.90), "evac"
    )
    assert len(candidates) == 1
    # 橋照合の失敗は例外にせず None（不明）にする。
    assert client.fetch_bridges_and_steps(candidates[0]) is None


def test_cli_route_check(monkeypatch, capsys, tmp_path):
    """CLI表示テスト（外部APIと標高タイルはモック）。"""
    import argparse

    import wrgd.cli as cli
    from wrgd.route_check import RouteAssessment

    candidate = _candidate()
    assessment = RouteAssessment(
        candidate=candidate,
        ascent_m=12.0,
        descent_m=10.0,
        steepest_gradient_pct=6.0,
        steepest_distance_m=1000.0,
        gentle_share=0.9,
        steep_share=0.0,
        low_spots=(),
        bridges=(),
        steps_count=0,
    )

    class FakeClient:
        def resolve_place(self, text, near=None):
            return Place(text, 35.17, 136.88)

        def fetch_routes(self, start, goal, mode, exclude_polygons=None):
            return [candidate]

        def fetch_bridges_and_steps(self, cand):
            return ([], 0)

    class FakeLoader:
        source_label = "DEM1A（約1m）"
        tile_count = 3

        def __init__(self, cache, **kwargs):
            pass

        def prepare(self, coordinates, **kwargs):
            pass

        def get_elevation(self, lat, lon):
            return 5.0

    monkeypatch.setattr(cli, "RouteCheckClient", FakeClient)
    monkeypatch.setattr(cli, "GSIDEMLoader", FakeLoader)
    monkeypatch.setattr(cli, "analyze_route", lambda *args, **kwargs: assessment)
    args = argparse.Namespace(
        from_place="名古屋駅",
        to_place="金山駅",
        mode="evac",
        avoid_bridges=False,
        avoid_depressions=False,
        dem_cache=tmp_path,
    )
    run_route_check(args)
    out = capsys.readouterr().out
    assert "ハザードマップ" in out  # 注意書き
    assert "候補1" in out
    assert "橋: 0 か所" in out
    assert "OpenStreetMap contributors" in out


def test_edge_cases():
    assert parse_coordinates("abc,def") is None
    assert resample_points([(35.0, 136.0)]) == [(35.0, 136.0)]
    assert resample_points([(35.0, 136.0), (35.0, 136.0)]) == [(35.0, 136.0)]
    payload = build_route_payload(
        Place("a", 35.0, 136.0),
        Place("b", 35.1, 136.1),
        "evac",
        exclude_polygons=[[[136.0, 35.0]]],
    )
    assert payload["exclude_polygons"]
    with pytest.raises(RuntimeError):
        parse_route_response({"trip": {"legs": []}})
    with pytest.raises(ValueError):
        analyze_route(_candidate(), [(35.0, 136.0)], [1.0], [], 0)
    client = RouteCheckClient(sleep=lambda sec: None)
    assert client.resolve_place("35.0,136.0").lat == 35.0
    no_shape = RouteCandidate(points=tuple(POINTS), distance_m=1, duration_sec=1)
    assert client.fetch_bridges_and_steps(no_shape) is None


def test_client_errors():
    def boom(*args):
        raise OSError("down")

    client = RouteCheckClient(post=boom, get=boom, sleep=lambda sec: None)
    with pytest.raises(RuntimeError):
        client.geocode("名古屋駅")
    with pytest.raises(RuntimeError):
        client.fetch_routes(Place("a", 35.0, 136.0), Place("b", 35.1, 136.1), "evac")


def test_cli_route_check_avoid_bridges_and_unknown(monkeypatch, capsys, tmp_path):
    """橋回避の再検索と、橋・階段が不明な場合の表示テスト。"""
    import argparse

    import wrgd.cli as cli
    from wrgd.route_check import BridgeSpot, LowSpot, RouteAssessment

    candidate = _candidate()
    bridge = BridgeSpot("山王橋", 35.16, 136.89, 1500.0, 44.0)
    assessment = RouteAssessment(
        candidate=candidate,
        ascent_m=12.0,
        descent_m=10.0,
        steepest_gradient_pct=12.0,
        steepest_distance_m=1000.0,
        gentle_share=0.8,
        steep_share=0.1,
        low_spots=(LowSpot(35.15, 136.895, 2000.0, 2.0, 2.0),),
        bridges=None,
        steps_count=None,
    )
    calls = {"routes": 0}

    class FakeClient:
        def resolve_place(self, text, near=None):
            return Place(text, 35.17, 136.88)

        def fetch_routes(self, start, goal, mode, exclude_polygons=None):
            calls["routes"] += 1
            return [candidate]

        def fetch_bridges_and_steps(self, cand):
            # 最初の照合（橋回避用）は橋あり、評価用は失敗（不明）。
            return ([bridge], 1) if calls["routes"] == 1 else None

    class FakeLoader:
        source_label = "DEM1A（約1m）"
        tile_count = 3

        def __init__(self, cache, **kwargs):
            pass

        def prepare(self, coordinates, **kwargs):
            pass

        def get_elevation(self, lat, lon):
            return 5.0

    monkeypatch.setattr(cli, "RouteCheckClient", FakeClient)
    monkeypatch.setattr(cli, "GSIDEMLoader", FakeLoader)
    monkeypatch.setattr(cli, "analyze_route", lambda *a, **k: assessment)
    args = argparse.Namespace(
        from_place="名古屋駅",
        to_place="金山駅",
        mode="wheelchair",
        avoid_bridges=True,
        avoid_depressions=False,
        dem_cache=tmp_path,
    )
    run_route_check(args)
    out = capsys.readouterr().out
    assert calls["routes"] == 2
    assert "除外して再検索" in out
    assert "橋: 照合できませんでした" in out
    assert "階段: 照合できませんでした" in out
    assert "低い区間" in out
    assert "約8.3 %超の区間があります" in out


def test_cli_route_check_avoid_depressions(monkeypatch, capsys, tmp_path):
    """窪地回避の再検索と窪地表示のテスト。"""
    import argparse

    import wrgd.cli as cli
    from wrgd.depression import DepressionSpot
    from wrgd.route_check import RouteAssessment

    candidate = _candidate()
    spot = DepressionSpot(35.15, 136.895, 2000.0, 2.0, 1.2)
    assessment = RouteAssessment(
        candidate=candidate,
        ascent_m=12.0,
        descent_m=10.0,
        steepest_gradient_pct=6.0,
        steepest_distance_m=1000.0,
        gentle_share=0.9,
        steep_share=0.0,
        low_spots=(spot,),
        bridges=(),
        steps_count=0,
        low_spot_source="depression",
    )
    calls = {"routes": 0, "polygons": None}

    class FakeClient:
        def resolve_place(self, text, near=None):
            return Place(text, 35.17, 136.88)

        def fetch_routes(self, start, goal, mode, exclude_polygons=None):
            calls["routes"] += 1
            calls["polygons"] = exclude_polygons
            return [candidate]

        def fetch_bridges_and_steps(self, cand):
            return ([], 0)

    class FakeLoader:
        source_label = "DEM5A（約5m）"
        tile_count = 3

        def __init__(self, cache, **kwargs):
            pass

        def prepare(self, coordinates, **kwargs):
            pass

        def get_elevation(self, lat, lon):
            return 5.0

    monkeypatch.setattr(cli, "RouteCheckClient", FakeClient)
    monkeypatch.setattr(cli, "GSIDEMLoader", FakeLoader)
    monkeypatch.setattr(cli, "analyze_route", lambda *a, **k: assessment)
    args = argparse.Namespace(
        from_place="名古屋駅",
        to_place="金山駅",
        mode="evac",
        avoid_bridges=False,
        avoid_depressions=True,
        dem_cache=tmp_path,
    )
    run_route_check(args)
    out = capsys.readouterr().out
    assert calls["routes"] == 2
    assert calls["polygons"]
    assert "窪地を避けるため" in out
    assert "水がたまりやすいかもしれない窪地" in out
    assert "窪地の深さの目安" in out
    assert "排水施設や人工物" in out
