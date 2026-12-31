"""ロッククライミング向け「アプローチと岩壁」解析のテスト。"""

import pytest

from wrgd.analysis.climbing import (
    analyze_climbing,
    estimate_approach_time_hours,
    wall_category,
)
from wrgd.cli import print_climbing
from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import build_share_card_svg


def _segment(distances: list[float], elevations: list[float]) -> RoadSegment:
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(len(elevations))]
    gradients = [
        (
            (elevations[i + 1] - elevations[i]) / distances[i] * 100
            if distances[i] > 0
            else 0.0
        )
        for i in range(len(distances))
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def _approach_and_wall() -> RoadSegment:
    """アプローチ1km（100mごとに5m登る）＋壁（水平50mで100m登る）。"""
    distances = [100.0] * 10 + [10.0] * 5 + [100.0]
    elevations = [100.0 + 5.0 * i for i in range(11)]
    elevations += [150.0 + 20.0 * i for i in range(1, 6)]
    elevations += [250.0]
    return _segment(distances, elevations)


def test_approach_and_wall() -> None:
    """アプローチと壁が分かれ、高さ・傾き・区分が出る。"""
    summary = analyze_climbing(_approach_and_wall())
    assert summary.approach_distance_m == pytest.approx(1000.0)
    assert summary.approach_ascent_m == pytest.approx(50.0)
    assert summary.approach_descent_m == 0.0
    assert summary.approach_steepest is not None
    assert summary.approach_steepest.average_gradient_pct == pytest.approx(5.0)
    assert summary.wall is not None
    assert summary.wall.height_m == pytest.approx(100.0)
    assert summary.wall.horizontal_distance_m == pytest.approx(50.0)
    # atan2(100, 50) は約63度。
    assert summary.wall.angle_deg == pytest.approx(63.4, abs=0.1)
    assert summary.wall.category == "垂直に近い"
    assert summary.wall_tokyo_tower_count == pytest.approx(100.0 / 333.0)
    assert summary.distance_m == pytest.approx(1150.0)
    assert summary.ascent_m == pytest.approx(150.0)


def test_wall_categories() -> None:
    """傾きの目安区分の境界。"""
    assert wall_category(30.0) == "スラブ（緩い）"
    assert wall_category(54.9) == "スラブ（緩い）"
    assert wall_category(55.0) == "垂直に近い"
    assert wall_category(79.9) == "垂直に近い"
    assert wall_category(80.0) == "オーバーハング気味"
    assert wall_category(89.0) == "オーバーハング気味"


def test_slab_and_overhang_walls() -> None:
    """緩い壁はスラブ、水平がほぼ進まない壁はオーバーハング気味。"""
    slab = analyze_climbing(_segment([100.0, 100.0], [0.0, 120.0, 240.0]))
    assert slab.wall is not None
    assert slab.wall.category == "スラブ（緩い）"
    overhang = analyze_climbing(_segment([5.0, 5.0], [0.0, 50.0, 100.0]))
    assert overhang.wall is not None
    assert overhang.wall.category == "オーバーハング気味"


def test_no_wall_means_whole_track_is_approach() -> None:
    """急な区間がなければ壁なしで全体がアプローチになる。"""
    summary = analyze_climbing(
        _segment([100.0] * 5, [100.0, 110.0, 105.0, 115.0, 110.0, 120.0])
    )
    assert summary.wall is None
    assert summary.wall_tokyo_tower_count is None
    assert summary.approach_distance_m == pytest.approx(500.0)
    assert summary.approach_ascent_m == pytest.approx(30.0)
    assert summary.approach_descent_m == pytest.approx(10.0)


def test_short_steep_step_is_not_a_wall() -> None:
    """標高差5m未満の急な段差は壁とみなさない。"""
    summary = analyze_climbing(_segment([100.0, 1.0, 100.0], [0.0, 0.0, 3.0, 3.0]))
    assert summary.wall is None


def test_approach_time_estimate() -> None:
    """平地3km/h＋登り300mごとに1時間。"""
    assert estimate_approach_time_hours(3000.0, 300.0) == pytest.approx(2.0)
    assert estimate_approach_time_hours(0.0, 0.0) == 0.0


def test_needs_two_points() -> None:
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_climbing(_segment([], [100.0]))


def test_print_climbing(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI表示にアプローチ・壁・注意書きが出る。"""
    print_climbing(_approach_and_wall())
    out = capsys.readouterr().out
    assert "クライミングの記録" in out
    assert "アプローチ: 距離 1.00 km" in out
    assert "一番キツい所" in out
    assert "所要時間目安" in out
    assert "岩壁（推定）" in out
    assert "高さ 100 m" in out
    assert "垂直に近い" in out
    assert "東京タワー" in out
    assert "安全を保証しません" in out


def test_print_climbing_without_wall(
    capsys: pytest.CaptureFixture[str],
) -> None:
    print_climbing(_segment([100.0, 100.0], [0.0, 5.0, 10.0]))
    out = capsys.readouterr().out
    assert "見つかりませんでした" in out
    assert "安全を保証しません" in out


def test_share_card_climbing() -> None:
    """シェアカードがクライミング仕様になり場所を含まない。"""
    svg = build_share_card_svg(_approach_and_wall(), "岩場", mode="climbing")
    assert "高さ100mの壁！" in svg
    assert "クライミングの記録" in svg
    assert "アプローチ距離" in svg
    assert "垂直に近い" in svg
    assert "35.0" not in svg
    assert "137.0" not in svg


def test_share_card_climbing_without_wall() -> None:
    svg = build_share_card_svg(
        _segment([100.0, 100.0], [0.0, 5.0, 10.0]), "岩場", mode="climbing"
    )
    assert "アプローチ0.2km！" in svg
    assert "なし" in svg
