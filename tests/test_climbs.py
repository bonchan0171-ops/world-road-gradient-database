"""登り区間検出のテスト。"""

from wrgd.analysis.climbs import categorize_climb, climb_score, detect_climbs
from wrgd.road.segment import RoadSegment


def make_segment(elevations: list[float], step_m: float = 100.0) -> RoadSegment:
    coordinates = [(35.0 + i * 0.001, 137.0) for i in range(len(elevations))]
    distances = [step_m] * (len(elevations) - 1)
    gradients = [
        (elevations[i + 1] - elevations[i]) / step_m * 100.0
        for i in range(len(elevations) - 1)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def test_detect_single_climb() -> None:
    # 100mごとに6mずつ、2km登る（平均6%）。
    elevations = [100.0 + 6.0 * i for i in range(21)]
    climbs = detect_climbs(make_segment(elevations))
    assert len(climbs) == 1
    climb = climbs[0]
    assert climb.distance_m == 2000.0
    assert climb.elevation_gain_m == 120.0
    assert climb.average_gradient_pct == 6.0
    assert climb.category == "4"  # スコア 2km×6% = 12


def test_small_descent_is_merged() -> None:
    # 登りの途中に10mの下りがあっても1つの登りになる。
    elevations = [100.0 + 6.0 * i for i in range(11)]  # 160mまで
    elevations += [150.0]  # 10m下る
    elevations += [150.0 + 6.0 * i for i in range(1, 11)]
    climbs = detect_climbs(make_segment(elevations))
    assert len(climbs) == 1
    assert climbs[0].total_ascent_m > climbs[0].elevation_gain_m


def test_large_descent_splits_climbs() -> None:
    elevations = [100.0 + 6.0 * i for i in range(21)]
    elevations += [100.0]  # 大きく下る
    elevations += [100.0 + 6.0 * i for i in range(1, 21)]
    climbs = detect_climbs(make_segment(elevations))
    assert len(climbs) == 2


def test_flat_route_has_no_climbs() -> None:
    assert detect_climbs(make_segment([100.0] * 30)) == []


def test_small_gain_is_filtered() -> None:
    elevations = [100.0 + 2.0 * i for i in range(11)]  # 標高差20m
    assert detect_climbs(make_segment(elevations)) == []


def test_thresholds_are_configurable() -> None:
    elevations = [100.0 + 2.0 * i for i in range(11)]
    climbs = detect_climbs(
        make_segment(elevations),
        min_gain_m=10.0,
        min_average_gradient_pct=1.0,
    )
    assert len(climbs) == 1


def test_category_boundaries() -> None:
    assert categorize_climb(20000.0, 5.0) == "HC"  # スコア100
    assert categorize_climb(10000.0, 6.0) == "1"  # 60
    assert categorize_climb(8000.0, 5.0) == "2"  # 40
    assert categorize_climb(5000.0, 4.0) == "3"  # 20
    assert categorize_climb(2000.0, 5.0) == "4"  # 10
    assert categorize_climb(1000.0, 5.0) == "uncategorized"  # 5
    assert climb_score(10000.0, 6.0) == 60.0


def test_empty_segment() -> None:
    segment = RoadSegment(coordinates=[(35.0, 137.0)], elevations=[100.0])
    assert detect_climbs(segment) == []
