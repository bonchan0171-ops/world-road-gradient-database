"""ツール・ド・フランス有名峠との比較のテスト。"""

import pytest

from wrgd.cli import print_climbs
from wrgd.models.climb import Climb
from wrgd.road.segment import RoadSegment
from wrgd.tour_climbs import (
    compare_climb,
    format_tour_comparison,
    load_famous_climbs,
)


def make_climb(distance_m: float, gain_m: float, average_gradient_pct: float) -> Climb:
    return Climb(
        start_index=0,
        end_index=10,
        start_distance_m=0.0,
        distance_m=distance_m,
        elevation_gain_m=gain_m,
        total_ascent_m=gain_m,
        average_gradient_pct=average_gradient_pct,
        max_gradient_pct=average_gradient_pct + 3.0,
        score=distance_m / 1000.0 * average_gradient_pct,
        category="2",
    )


def test_famous_climbs_bundled_with_sources() -> None:
    climbs = load_famous_climbs()
    assert len(climbs) == 8
    names = {climb.name for climb in climbs}
    assert "アルプ・デュエズ" in names
    assert "モン・ヴァントゥ" in names
    for climb in climbs:
        assert climb.distance_km > 0
        assert climb.elevation_gain_m > 0
        assert climb.average_gradient_pct > 0
        assert climb.max_gradient_pct >= climb.average_gradient_pct
        assert climb.summit_elevation_m > 0
        assert climb.source_url.startswith("https://")


def test_half_scale_alpe_dhuez() -> None:
    # アルプ・デュエズ（14.454km・1121m・7.9%）のちょうど半分。
    climb = make_climb(7227.0, 560.5, 7.9)
    comparison = compare_climb(climb)
    assert comparison.gradient_match.name == "アルプ・デュエズ"
    assert comparison.scale_pct == pytest.approx(50.0)
    assert comparison.distance_ratio_pct == pytest.approx(50.0)
    assert comparison.gain_ratio_pct == pytest.approx(50.0)
    assert comparison.gradient_diff_pct_points == pytest.approx(0.0)
    assert comparison.badge == "アルプ・デュエズの約50%スケール！"


def test_gradient_feel_and_closest_shape_can_differ() -> None:
    # 平均8.5%はプランシュ（8.5%）と同勾配だが、規模はアルプ級。
    climb = make_climb(14000.0, 1190.0, 8.5)
    comparison = compare_climb(climb)
    assert comparison.gradient_match.name == "プランシュ・デ・ベル・フィーユ"
    assert comparison.closest_match.name != comparison.gradient_match.name
    text = format_tour_comparison(climb)
    assert "勾配の感じはプランシュ・デ・ベル・フィーユに近い" in text
    assert "形が一番近いのは" in text


def test_gentle_long_climb_matches_croix_de_fer() -> None:
    climb = make_climb(15000.0, 765.0, 5.1)
    comparison = compare_climb(climb)
    assert comparison.gradient_match.name == "クロワ・ド・フェール"
    assert comparison.scale_pct == pytest.approx(50.2, abs=0.5)


def test_invalid_climb_raises() -> None:
    with pytest.raises(ValueError):
        compare_climb(make_climb(0.0, 100.0, 5.0))
    with pytest.raises(ValueError):
        compare_climb(make_climb(1000.0, 100.0, 5.0), famous_climbs=())


def test_cli_print_climbs_includes_tour_comparison(capsys) -> None:
    # 100mごとに8mずつ、7km登る（平均8%）。
    elevations = [100.0 + 8.0 * i for i in range(71)]
    segment = RoadSegment(
        coordinates=[(35.0 + i * 0.001, 137.0) for i in range(len(elevations))],
        elevations=elevations,
        distances=[100.0] * (len(elevations) - 1),
        gradients=[8.0] * (len(elevations) - 1),
    )
    print_climbs(segment)
    out = capsys.readouterr().out
    assert "ツール比較（目安）" in out
    assert "スケール" in out
    assert "幾何平均" in out
