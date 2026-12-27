"""コーナー検出のテスト。"""

import math

from wrgd.analysis.corners import analyze_corners, categorize_corner, detect_corners

_BASE_LAT = 35.0
_BASE_LON = 137.0
_METERS_PER_DEGREE = 111_320.0


def to_coordinates(
    points_m: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """平面座標（東, 北）[m]を緯度経度に変換する。"""
    cos_lat = math.cos(math.radians(_BASE_LAT))
    return [
        (
            _BASE_LAT + north / _METERS_PER_DEGREE,
            _BASE_LON + east / (_METERS_PER_DEGREE * cos_lat),
        )
        for east, north in points_m
    ]


def test_straight_route_has_no_corners() -> None:
    points = [(0.0, 20.0 * i) for i in range(101)]  # 北へ2km直進
    assert detect_corners(to_coordinates(points)) == []


def test_straight_route_with_gps_jitter_has_no_corners() -> None:
    # 左右に数mのブレがあってもコーナーと数えない。
    points = [(3.0 * math.sin(i * 2.1), 20.0 * i) for i in range(101)]
    assert detect_corners(to_coordinates(points)) == []


def test_right_and_left_turns() -> None:
    # 北へ進んで東へ曲がる（右）、その後北へ曲がる（左）。
    points = [(0.0, 20.0 * i) for i in range(26)]
    points += [(20.0 * i, 500.0) for i in range(1, 26)]
    points += [(500.0, 500.0 + 20.0 * i) for i in range(1, 26)]
    corners = detect_corners(to_coordinates(points))
    assert len(corners) == 2
    assert corners[0].direction == "right"
    assert corners[1].direction == "left"
    assert all(60.0 <= corner.angle_deg <= 120.0 for corner in corners)


def test_zigzag_counts_each_corner() -> None:
    # 100mごとに左右へ折れるジグザグ。
    points = []
    east = 0.0
    north = 0.0
    points.append((east, north))
    for step in range(10):
        east += 70.0 if step % 2 == 0 else -70.0
        north += 70.0
        points.append((east, north))
    summary = analyze_corners(to_coordinates(points))
    assert summary.total_count >= 8
    assert summary.left_count >= 3
    assert summary.right_count >= 3
    assert summary.winding_per_km > 0


def test_hairpin_is_detected() -> None:
    # 北へ進み、半径15mの半円で折り返して南へ戻る。
    points = [(0.0, 10.0 * i) for i in range(31)]
    for step in range(1, 19):
        angle = math.pi * step / 18.0
        points.append((15.0 - 15.0 * math.cos(angle), 300.0 + 15.0 * math.sin(angle)))
    points += [(30.0, 300.0 - 10.0 * i) for i in range(1, 31)]
    summary = analyze_corners(to_coordinates(points))
    assert summary.hairpin_count == 1
    hairpin = summary.corners[0]
    assert hairpin.angle_deg >= 135.0
    assert hairpin.radius_m < 60.0


def test_categorize_corner_thresholds() -> None:
    assert categorize_corner(30.0) == "gentle"
    assert categorize_corner(59.9) == "gentle"
    assert categorize_corner(60.0) == "medium"
    assert categorize_corner(90.0) == "sharp"
    assert categorize_corner(135.0) == "hairpin"
    assert categorize_corner(180.0) == "hairpin"


def test_summary_counts_and_winding() -> None:
    points = [(0.0, 20.0 * i) for i in range(26)]
    points += [(20.0 * i, 500.0) for i in range(1, 26)]
    summary = analyze_corners(to_coordinates(points))
    assert summary.total_count == 1
    assert summary.right_count == 1
    assert summary.left_count == 0
    assert summary.hairpin_count == 0
    # 全長約1kmで1コーナーなのでワインディング度は約1.0。
    assert 0.8 < summary.winding_per_km < 1.2
    assert summary.category_counts()["medium"] + summary.category_counts()["sharp"] == 1


def test_too_few_points() -> None:
    assert detect_corners([]) == []
    assert detect_corners([(35.0, 137.0), (35.001, 137.0)]) == []
    summary = analyze_corners([(35.0, 137.0)])
    assert summary.total_count == 0
    assert summary.winding_per_km == 0.0
