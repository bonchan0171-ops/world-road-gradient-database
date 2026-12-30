"""窪地判定（面グリッドの優先度付き洪水法）のテスト。

合成地形のみを使い、実データには接続しない。
"""

import math

import pytest

from wrgd.depression import (
    build_depression_grid,
    fill_depression_depths,
    plan_grid,
)
from wrgd.route_check import (
    RouteCandidate,
    analyze_route,
    depression_exclude_polygons,
)


def test_bowl_center_is_depression():
    """すり鉢状の地形では中心が窪地として深く判定される。"""
    size = 21
    center = size // 2
    grid = [
        [float(abs(r - center) + abs(c - center)) for c in range(size)]
        for r in range(size)
    ]
    depths = fill_depression_depths(grid)
    # 縁の最低点（標高10）まで水がたまるので中心の深さは約10m。
    assert depths[center][center] == pytest.approx(10.0)
    assert depths[0][center] == 0.0


def test_slope_has_no_depression():
    """一方向へ下る斜面には窪地がない。"""
    grid = [[float(20 - c) for c in range(21)] for _ in range(21)]
    depths = fill_depression_depths(grid)
    assert all(depth == 0.0 for row in depths for depth in row)


def test_nan_cells_are_outlets():
    """欠損セルは出口として扱い、周囲を窪地にしない。"""
    size = 11
    center = size // 2
    grid = [
        [float(abs(r - center) + abs(c - center)) for c in range(size)]
        for r in range(size)
    ]
    grid[center][center + 1] = math.nan
    depths = fill_depression_depths(grid)
    assert depths[center][center] == 0.0
    assert depths[center][center + 1] == 0.0


def test_empty_grid():
    assert fill_depression_depths([]) == []


def _bowl_elevation(lat, lon):
    """中心 (35.0, 136.0) が低く周囲が高い合成地形。"""
    distance_m = math.hypot((lat - 35.0) * 111320, (lon - 136.0) * 91000)
    return min(distance_m / 100.0, 8.0)


def test_build_grid_and_spots_for_route():
    points = [(35.0, 135.995 + 0.0005 * i) for i in range(21)]
    grid = build_depression_grid(points, _bowl_elevation)
    assert grid.rows >= 3 and grid.cols >= 3
    assert grid.spacing_m == pytest.approx(10.0)
    cumulative = [50.0 * i for i in range(len(points))]
    spots = grid.spots_for_route(points, cumulative)
    assert len(spots) == 1
    assert spots[0].depth_m >= 1.0
    assert abs(spots[0].lon - 136.0) < 0.002
    # 深さのしきい値を上げると検出されない。
    assert grid.spots_for_route(points, cumulative, min_depth_m=99.0) == []


def test_plan_grid_caps_cells():
    """長いルートでは間隔を粗くしてセル数の上限に収める。"""
    points = [(35.0, 136.0), (35.2, 136.2)]
    grid = plan_grid(points, max_cells=10_000)
    assert grid.rows * grid.cols <= 12_000
    assert grid.spacing_m > 10.0
    boundary = grid.boundary_points()
    assert len(boundary) == 5
    assert boundary[0] == boundary[-1]


def test_plan_grid_requires_points():
    with pytest.raises(ValueError):
        plan_grid([])


def test_analyze_route_uses_depression_grid():
    points = [(35.0, 135.995 + 0.0005 * i) for i in range(21)]
    grid = build_depression_grid(points, _bowl_elevation)
    candidate = RouteCandidate(
        points=tuple(points), distance_m=1000.0, duration_sec=600.0
    )
    elevations = [_bowl_elevation(lat, lon) for lat, lon in points]
    result = analyze_route(candidate, points, elevations, [], 0, depression_grid=grid)
    assert result.low_spot_source == "depression"
    assert len(result.low_spots) == 1
    # グリッドなしでは従来のプロファイル判定にフォールバックする。
    fallback = analyze_route(candidate, points, elevations, [], 0)
    assert fallback.low_spot_source == "profile"


def test_depression_exclude_polygons():
    points = [(35.0, 135.995 + 0.0005 * i) for i in range(21)]
    grid = build_depression_grid(points, _bowl_elevation)
    spots = grid.spots_for_route(points, [50.0 * i for i in range(len(points))])
    polygons = depression_exclude_polygons(spots)
    assert len(polygons) == len(spots)
    polygon = polygons[0]
    assert polygon[0] == polygon[-1]
    # 約100m四方（緯度方向で約0.0009度）。
    lats = [p[1] for p in polygon]
    assert max(lats) - min(lats) == pytest.approx(100 / 111320, rel=0.01)
