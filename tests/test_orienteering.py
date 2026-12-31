"""オリエンテーリング向け「走りの振り返り」解析のテスト。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from wrgd.analysis.orienteering import (
    analyze_orienteering,
    format_duration,
    format_pace,
    load_gpx_orienteering_inputs,
)
from wrgd.cli import print_orienteering
from wrgd.demo import demo_orienteering_summary
from wrgd.models.orienteering import ControlPoint
from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import build_share_card_svg

# 緯度0.001度は約111m。北へまっすぐ進む軌跡を作る。
_STEP_LAT = 0.001
_STEP_M = 111.19


def _segment(elevations: list[float]) -> RoadSegment:
    coordinates = [(35.0 + _STEP_LAT * i, 137.0) for i in range(len(elevations))]
    distances = [_STEP_M] * (len(elevations) - 1)
    gradients = [
        (elevations[i + 1] - elevations[i]) / _STEP_M * 100
        for i in range(len(elevations) - 1)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def _controls_at(indexes: list[int]) -> list[ControlPoint]:
    return [
        ControlPoint(
            name=str(number),
            latitude=35.0 + _STEP_LAT * index,
            longitude=137.0,
        )
        for number, index in enumerate(indexes, start=1)
    ]


def _times(count: int, seconds_per_step: float = 40.0) -> list[datetime]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [start + timedelta(seconds=seconds_per_step * i) for i in range(count)]


def test_legs_split_by_controls() -> None:
    """ウェイポイントでレッグに分かれ、直線・走行・迂回率が出る。"""
    elevations = [100.0 + 10.0 * i for i in range(11)]  # 100→200m
    segment = _segment(elevations)
    summary = analyze_orienteering(
        segment, controls=_controls_at([3, 7]), times=_times(11)
    )
    assert summary.control_count == 2
    assert len(summary.legs) == 3
    assert [leg.from_name for leg in summary.legs] == ["スタート", "1", "2"]
    assert summary.legs[-1].to_name == "フィニッシュ"
    first = summary.legs[0]
    assert first.run_distance_m == pytest.approx(3 * _STEP_M)
    assert first.straight_distance_m == pytest.approx(3 * _STEP_M, rel=0.01)
    assert first.detour_ratio == pytest.approx(1.0, abs=0.01)
    assert first.ascent_m == 30.0
    assert first.duration_s == 120.0
    assert summary.distance_m == pytest.approx(10 * _STEP_M)
    assert summary.ascent_m == 100.0
    assert summary.duration_s == 400.0
    assert summary.pace_s_per_km == pytest.approx(400.0 / (10 * _STEP_M / 1000))
    assert summary.straight_distance_m == pytest.approx(10 * _STEP_M, rel=0.01)
    assert summary.overall_detour_ratio == pytest.approx(1.0, abs=0.01)


def test_most_detoured_and_toughest_leg() -> None:
    """迂回率最大と1kmあたり登り最大のレッグが選ばれる。"""
    # 前半は東へ大きく迂回する平坦なレッグ、後半はまっすぐな急登。
    coordinates = [
        (35.000, 137.000),
        (35.001, 137.002),
        (35.002, 137.000),
        (35.003, 137.000),
        (35.004, 137.000),
        (35.005, 137.000),
    ]
    elevations = [100.0, 100.0, 100.0, 130.0, 160.0, 190.0]
    distances = [250.0, 250.0, _STEP_M, _STEP_M, _STEP_M]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=[0.0, 0.0, 27.0, 27.0, 27.0],
    )
    controls = [ControlPoint(name="1", latitude=35.002, longitude=137.000)]
    summary = analyze_orienteering(segment, controls=controls, times=_times(6))
    assert summary.most_detoured_leg is not None
    assert summary.most_detoured_leg.index == 1
    assert summary.most_detoured_leg.detour_ratio is not None
    assert summary.most_detoured_leg.detour_ratio > 2.0
    assert summary.toughest_leg is not None
    assert summary.toughest_leg.index == 2


def test_no_controls_means_totals_only() -> None:
    """ウェイポイントがなければ全体集計のみでレッグは空。"""
    summary = analyze_orienteering(_segment([100.0, 150.0, 120.0]))
    assert summary.legs == ()
    assert summary.control_count == 0
    assert summary.most_detoured_leg is None
    assert summary.toughest_leg is None
    assert summary.straight_distance_m is None
    assert summary.overall_detour_ratio is None
    assert summary.duration_s is None
    assert summary.pace_s_per_km is None
    assert summary.ascent_m == 50.0
    assert summary.descent_m == 30.0


def test_endpoint_waypoints_become_start_finish_names() -> None:
    """始点・終点近くのウェイポイントはスタート／フィニッシュ名になる。"""
    segment = _segment([100.0] * 11)
    controls = _controls_at([0, 5, 10])
    summary = analyze_orienteering(segment, controls=controls, times=_times(11))
    assert len(summary.legs) == 2
    assert summary.legs[0].from_name == "1"
    assert summary.legs[-1].to_name == "3"


def test_times_mismatch_is_ignored() -> None:
    """時刻の件数が軌跡と合わなければ所要時間・ペースは出さない。"""
    segment = _segment([100.0, 110.0, 120.0])
    summary = analyze_orienteering(segment, times=_times(2))
    assert summary.duration_s is None
    assert summary.pace_s_per_km is None


def test_requires_two_points() -> None:
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_orienteering(_segment([100.0]))


def test_format_duration_and_pace() -> None:
    assert format_duration(3723) == "1時間02分03秒"
    assert format_duration(125) == "2分05秒"
    assert format_pace(390) == "6:30/km"


_GPX = """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <wpt lat="35.003" lon="137.0"><name>1</name></wpt>
  <wpt lat="35.007" lon="137.0"><name>2</name></wpt>
  <trk><trkseg>
    <trkpt lat="35.000" lon="137.0"><ele>100</ele>
      <time>2026-01-01T00:00:00Z</time></trkpt>
    <trkpt lat="35.001" lon="137.0"><ele>110</ele>
      <time>2026-01-01T00:00:40Z</time></trkpt>
    <trkpt lat="35.002" lon="137.0"><ele>120</ele></trkpt>
  </trkseg></trk>
</gpx>
"""


def test_load_gpx_inputs(tmp_path: Path) -> None:
    """GPXからウェイポイントと軌跡点の時刻が読める。"""
    path = tmp_path / "course.gpx"
    path.write_text(_GPX, encoding="utf-8")
    controls, times = load_gpx_orienteering_inputs(path)
    assert [control.name for control in controls] == ["1", "2"]
    assert controls[0].latitude == 35.003
    assert len(times) == 3
    assert times[0] is not None and times[1] is not None
    assert (times[1] - times[0]).total_seconds() == 40.0
    assert times[2] is None


def test_load_gpx_inputs_invalid_file(tmp_path: Path) -> None:
    path = tmp_path / "broken.gpx"
    path.write_text("not xml", encoding="utf-8")
    assert load_gpx_orienteering_inputs(path) == ([], [])
    assert load_gpx_orienteering_inputs(tmp_path / "missing.gpx") == ([], [])


def test_share_card_orienteering() -> None:
    """シェアカードにレッグ完走バッジと集計が入り、座標は入らない。"""
    segment = _segment([100.0 + 10.0 * i for i in range(11)])
    summary = analyze_orienteering(
        segment, controls=_controls_at([3, 7]), times=_times(11)
    )
    svg = build_share_card_svg(
        segment, "テストコース", mode="orienteering", orienteering=summary
    )
    assert "3レッグ完走！" in svg
    assert "オリエンテーリングの記録" in svg
    assert "迂回率" in svg
    assert "35.0" not in svg
    assert "137.0" not in svg


def test_share_card_orienteering_without_summary() -> None:
    """集計を渡さなくても全体集計だけでカードが作れる。"""
    segment = _segment([100.0, 150.0, 120.0])
    svg = build_share_card_svg(segment, "テスト", mode="orienteering")
    assert "完走！" in svg
    assert "オリエンテーリングの記録" in svg


def test_demo_summary_has_legs() -> None:
    """デモ用の合成コントロールで6レッグになる。"""
    segment = _segment([100.0 + 5.0 * i for i in range(61)])
    summary = demo_orienteering_summary(segment)
    assert summary.control_count == 5
    assert len(summary.legs) == 6
    assert summary.duration_s is not None


def test_print_orienteering(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI表示にレッグ一覧と注意書きが入り、座標は出ない。"""
    segment = _segment([100.0 + 10.0 * i for i in range(11)])
    summary = analyze_orienteering(
        segment, controls=_controls_at([3, 7]), times=_times(11)
    )
    print_orienteering(summary)
    out = capsys.readouterr().out
    assert "オリエンテーリングの記録（試算）" in out
    assert "レッグ1 スタート→1" in out
    assert "一番迂回したレッグ" in out
    assert "一番キツかったレッグ" in out
    assert "公式の成績・ラップ解析ではない試算" in out
    assert "35.0" not in out


def test_print_orienteering_no_controls(
    capsys: pytest.CaptureFixture[str],
) -> None:
    summary = analyze_orienteering(_segment([100.0, 150.0, 120.0]))
    print_orienteering(summary)
    out = capsys.readouterr().out
    assert "レッグ解析はしていません" in out
