"""スキーヤー向け「滑走の記録」解析のテスト。"""

import math

import pytest

from wrgd.analysis.ski import analyze_ski, slope_level
from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import build_share_card_svg


def _segment(elevations: list[float], spacing_m: float = 50.0) -> RoadSegment:
    """等間隔の合成ルートを作る。"""
    coordinates = [(36.7 + 0.0005 * i, 137.86) for i in range(len(elevations))]
    distances = [spacing_m] * (len(elevations) - 1)
    gradients = [
        (elevations[i + 1] - elevations[i]) / spacing_m * 100
        for i in range(len(elevations) - 1)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def _ski_day() -> RoadSegment:
    """リフトで上がって滑り降りる繰り返しの合成ログ（50m間隔）。

    1本目: 標高1000mから約470mへ、勾配38%（約21度）で滑走。
    リフト: 500mから900mへ上る。
    2本目: 900mから600mへ、勾配約58%（約30度）の急斜面を滑走。
    """
    elevations = [1000.0 - 19.0 * i for i in range(29)]  # 1000→468m
    elevations += [468.0 + 21.4 * i for i in range(1, 21)]  # リフト 489→896m
    elevations += [896.0 - 29.0 * i for i in range(1, 11)]  # 867→606m
    return _segment(elevations)


def test_runs_and_lifts_are_separated() -> None:
    """下りが滑走、上りがリフトとして数えられる。"""
    ski = analyze_ski(_ski_day())
    assert ski.run_count == 2
    assert ski.lift_count == 1
    # 滑った距離は下り区間だけ（28区間＋10区間、50m間隔）
    assert ski.ski_distance_m == pytest.approx(38 * 50.0)
    assert ski.vertical_drop_m == pytest.approx(532.0 + 290.0)


def test_longest_run() -> None:
    """一番長い1本の距離と標高差が出る。"""
    ski = analyze_ski(_ski_day())
    assert ski.longest_run is not None
    assert ski.longest_run.distance_m == pytest.approx(1400.0)
    assert ski.longest_run.vertical_drop_m == pytest.approx(532.0)
    assert ski.longest_run.average_angle_deg == pytest.approx(
        math.degrees(math.atan(532.0 / 1400.0)), abs=0.1
    )


def test_steepest_slope_in_degrees_and_percent() -> None:
    """一番急な斜面が度と%の両方で出て、区分が付く。"""
    ski = analyze_ski(_ski_day())
    assert ski.steepest_slope is not None
    # 2本目の勾配58%（約30度）が一番急
    assert ski.steepest_slope.average_gradient_pct == pytest.approx(58.0, abs=1.0)
    assert ski.steepest_slope.average_angle_deg == pytest.approx(
        math.degrees(math.atan(0.58)), abs=0.5
    )
    assert ski.steepest_slope.level == "上級"


def test_slope_level_boundaries() -> None:
    """区分の目安は20度未満が初級、20〜30度が中級、30度以上が上級。"""
    assert slope_level(18.0) == "初級"
    assert slope_level(20.0) == "中級"
    assert slope_level(29.9) == "中級"
    assert slope_level(30.0) == "上級"


def test_slope_shares_sum_to_one() -> None:
    """斜度分布は距離割合で合計1になり、急な区分にも入る。"""
    ski = analyze_ski(_ski_day())
    assert sum(ski.slope_shares.values()) == pytest.approx(1.0)
    # 1本目（約21度）は「急」、2本目（約30度）は「とても急」寄り
    assert ski.slope_shares["急"] > 0.5
    assert ski.slope_shares["とても急"] > 0.1
    assert ski.slope_shares["ゆるやか"] == pytest.approx(0.0, abs=0.01)


def test_small_undulations_do_not_add_runs() -> None:
    """小さな起伏（10m未満の反転）では本数が増えない。"""
    elevations = [1000.0 - 15.0 * i for i in range(21)]  # 1000→700m
    # 途中に5mの小さな登り返しを混ぜる
    elevations[10] += 5.0
    elevations[11] += 5.0
    ski = analyze_ski(_segment(elevations))
    assert ski.run_count == 1
    assert ski.lift_count == 0


def test_no_runs_on_flat_route() -> None:
    """平坦なルートでは滑走0本で、斜面もなしになる。"""
    ski = analyze_ski(_segment([100.0] * 21))
    assert ski.run_count == 0
    assert ski.steepest_slope is None
    assert ski.longest_run is None
    assert sum(ski.slope_shares.values()) == 0.0


def test_share_card_ski_mode() -> None:
    """スキー仕様のシェアカードにバッジと項目が入る。"""
    svg = build_share_card_svg(_ski_day(), "テストゲレンデ", mode="ski")
    assert "滑走の記録" in svg
    assert "最大斜度" in svg and "度を滑走！" in svg
    assert "滑走本数" in svg
    assert "滑り降りた高さ" in svg
    assert "一番急な斜面" in svg
    assert "一番長い1本" in svg


def test_gentle_slope_band_and_initial_lift() -> None:
    """ゆるやかな斜面の区分と、最初がリフトのログも扱える。"""
    elevations = [500.0 + 20.0 * i for i in range(21)]  # リフト 500→900m
    elevations += [900.0 - 4.0 * i for i in range(1, 51)]  # 勾配8%で滑走
    ski = analyze_ski(_segment(elevations))
    assert ski.run_count == 1
    assert ski.lift_count == 1
    assert ski.slope_shares["ゆるやか"] > 0.9
    assert ski.steepest_slope is not None
    assert ski.steepest_slope.level == "初級"


def test_analyze_ski_needs_two_points() -> None:
    """点が1つだけではエラーになる。"""
    segment = RoadSegment(coordinates=[(36.7, 137.86)], elevations=[100.0])
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_ski(segment)


def test_print_ski(capsys: pytest.CaptureFixture[str]) -> None:
    """CLIの滑走の記録表示に本数・斜度・分布が出る。"""
    from wrgd.cli import print_ski

    print_ski(_ski_day())
    output = capsys.readouterr().out
    assert "滑走の記録" in output
    assert "滑走 2 本（リフト等 1 回）" in output
    assert "一番急だった斜面" in output
    assert "上級の目安" in output
    assert "斜度分布" in output
    assert "一番長い1本" in output


def test_print_ski_without_runs(capsys: pytest.CaptureFixture[str]) -> None:
    """滑走が見つからない場合の表示。"""
    from wrgd.cli import print_ski

    print_ski(_segment([100.0] * 21))
    assert "見つかりませんでした" in capsys.readouterr().out


def test_cli_demo_ski_and_snowboard(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`wrgd demo --mode ski/snowboard` が滑走の記録を表示する。"""
    import sys

    from wrgd.cli import main

    for mode in ("ski", "snowboard"):
        monkeypatch.setattr(
            sys,
            "argv",
            ["wrgd", "demo", "--mode", mode, "--output-dir", str(tmp_path / mode)],
        )
        main()
        assert "滑走の記録" in capsys.readouterr().out
