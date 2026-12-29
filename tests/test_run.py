"""ランナー向け・トレイルラン向け「走りの記録」解析のテスト。"""

import pytest

from wrgd.analysis.run import (
    analyze_run,
    analyze_trail,
    effort_km,
    training_level,
)
from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import build_share_card_svg


def _segment(elevations: list[float], spacing_m: float = 100.0) -> RoadSegment:
    """等間隔の合成ルートを作る。"""
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(len(elevations))]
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


def _hill_course() -> RoadSegment:
    """平坦→ゆるい坂→急な坂→急な下りの合成コース（100m間隔）。

    平坦1km（勾配0%）、ゆるい登り1km（4%）、急な登り1km（10%）、
    急な下り1km（-12%）。距離4km、累積登り140m、累積下り120m。
    """
    elevations = [100.0] * 11  # 平坦 100m
    elevations += [100.0 + 4.0 * i for i in range(1, 11)]  # 104→140m（4%）
    elevations += [140.0 + 10.0 * i for i in range(1, 11)]  # 150→240m（10%）
    elevations += [240.0 - 12.0 * i for i in range(1, 11)]  # 228→120m（-12%）
    return _segment(elevations)


def test_run_summary() -> None:
    """距離・累積登り下り・一番キツい坂・坂の分布が出る。"""
    run = analyze_run(_hill_course())
    assert run.distance_m == pytest.approx(4000.0)
    assert run.ascent_m == pytest.approx(140.0)
    assert run.descent_m == pytest.approx(120.0)
    assert run.steepest_climb is not None
    # 10%区間の窓が一番キツい
    assert run.steepest_climb.average_gradient_pct == pytest.approx(10.0)
    assert run.steepest_climb.start_distance_m == pytest.approx(2000.0)
    # 平坦1km・ゆるい1km・急2km（登り1km＋下り1km）の距離割合
    assert run.slope_shares["平坦"] == pytest.approx(0.25)
    assert run.slope_shares["ゆるい"] == pytest.approx(0.25)
    assert run.slope_shares["急"] == pytest.approx(0.5)
    assert sum(run.slope_shares.values()) == pytest.approx(1.0)


def test_run_training_level_and_tokyo_tower() -> None:
    """坂道トレーニング評価と東京タワー換算。"""
    run = analyze_run(_hill_course())
    # 登り140m / 4km = 35m/km → 激坂トレーニング
    assert run.ascent_per_km == pytest.approx(35.0)
    assert run.training_level == "激坂トレーニング"
    assert run.tokyo_tower_count == pytest.approx(140.0 / 333.0)
    assert training_level(0.0) == "平坦中心"
    assert training_level(5.0) == "ゆるい坂練"
    assert training_level(15.0) == "しっかり坂練"
    assert training_level(30.0) == "激坂トレーニング"


def test_run_flat_course_has_no_steepest_climb() -> None:
    """平坦なコースでは一番キツい坂はなし、分布は平坦100%。"""
    run = analyze_run(_segment([100.0] * 21))
    assert run.steepest_climb is None
    assert run.slope_shares["平坦"] == pytest.approx(1.0)
    assert run.training_level == "平坦中心"


def test_trail_summary_and_effort_km() -> None:
    """累積標高・エフォートkm・最高点・一番キツい登りと急な下り。"""
    trail = analyze_trail(_hill_course())
    assert trail.distance_m == pytest.approx(4000.0)
    assert trail.ascent_m == pytest.approx(140.0)
    assert trail.descent_m == pytest.approx(120.0)
    # エフォートkm = 4km + 140m/100 = 5.4km
    assert trail.effort_km == pytest.approx(5.4)
    assert effort_km(10000.0, 500.0) == pytest.approx(15.0)
    assert trail.highest_elevation_m == pytest.approx(240.0)
    assert trail.highest_distance_m == pytest.approx(3000.0)
    assert trail.steepest_climb is not None
    assert trail.steepest_climb.average_gradient_pct == pytest.approx(10.0)
    assert trail.steepest_descent is not None
    # -12%の下りが一番急（脚に来る下り）
    assert trail.steepest_descent.average_gradient_pct == pytest.approx(-12.0)
    assert trail.steepest_descent.start_distance_m == pytest.approx(3000.0)


def test_trail_flat_course() -> None:
    """平坦では登りも下りもなし、エフォートkmは距離そのまま。"""
    trail = analyze_trail(_segment([100.0] * 21))
    assert trail.steepest_climb is None
    assert trail.steepest_descent is None
    assert trail.effort_km == pytest.approx(2.0)


def test_run_and_trail_require_two_points() -> None:
    segment = RoadSegment(coordinates=[(35.0, 137.0)], elevations=[100.0])
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_run(segment)
    with pytest.raises(ValueError, match="at least 2 points"):
        analyze_trail(segment)


def test_run_share_card() -> None:
    """走仕様のシェアカードにバッジと坂道トレーニング項目が入る。"""
    svg = build_share_card_svg(_hill_course(), "テストコース", mode="run")
    assert "坂道トレーニングの記録" in svg
    assert "累積140mを駆け上がった！" in svg
    for label in (
        "距離",
        "累積登り",
        "累積下り",
        "一番キツい坂",
        "急な坂の割合",
        "東京タワー換算",
    ):
        assert label in svg
    assert "斜め上から見た道の形" in svg
    # 峠・コーナー・山向けの項目は出ない
    assert "コーナー" not in svg
    assert "登頂" not in svg
    assert "エフォート" not in svg


def test_trail_share_card() -> None:
    """トレイル仕様のシェアカードにバッジとエフォートが入る。"""
    svg = build_share_card_svg(_hill_course(), "テストトレイル", mode="trail")
    assert "トレイルランの記録" in svg
    assert "累積標高140m制覇！" in svg
    for label in (
        "距離",
        "累積標高",
        "累積下り",
        "エフォート",
        "最高点",
        "一番キツい登り",
    ):
        assert label in svg
    assert "5.4 km" in svg
    assert "斜め上から見た山の形" in svg
    # 山モードのコースタイムは出ない（トレイルはエフォートが主役）
    assert "コースタイム" not in svg
    assert "登頂" not in svg


def test_print_run_and_trail(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI表示に評価・分布・エフォートkmの説明が出る。"""
    from wrgd.cli import print_run, print_trail

    print_run(_hill_course())
    output = capsys.readouterr().out
    assert "坂道トレーニングの記録" in output
    assert "一番キツい坂" in output
    assert "坂の分布" in output
    assert "激坂トレーニング" in output
    assert "東京タワー" in output

    print_trail(_hill_course())
    output = capsys.readouterr().out
    assert "トレイルランの記録" in output
    assert "累積標高（登り） 140 m" in output
    assert "エフォートkm 5.4 km" in output
    assert "トレイルランニングで一般的な実質距離" in output
    assert "最高点 240 m" in output
    assert "一番キツい登り" in output
    assert "一番急な下り（脚に来る下り）" in output


def test_cli_demo_run_and_trail(
    tmp_path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`wrgd demo --mode run/trail` がそれぞれの記録を表示する。"""
    import sys

    from wrgd.cli import main

    monkeypatch.setattr(
        sys,
        "argv",
        ["wrgd", "demo", "--mode", "run", "--output-dir", str(tmp_path / "run")],
    )
    main()
    assert "坂道トレーニングの記録" in capsys.readouterr().out

    monkeypatch.setattr(
        sys,
        "argv",
        ["wrgd", "demo", "--mode", "trail", "--output-dir", str(tmp_path / "trail")],
    )
    main()
    assert "トレイルランの記録" in capsys.readouterr().out
