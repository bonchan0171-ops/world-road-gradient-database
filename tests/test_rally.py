"""ラリーコース下調べのテスト。"""

import pytest

from wrgd.cli import main
from wrgd.rally import (
    RallyStage,
    analyze_stage,
    count_crests,
    find_stage,
    grade_score,
    grade_stage,
    load_stages,
)


def test_load_stages_bundled_data():
    stages = load_stages()
    assert [stage.stage_id for stage in stages] == [
        "mikawako",
        "nukata",
        "turini",
        "ouninpohja",
        "vargasen",
    ]
    turini = find_stage("turini")
    assert turini is not None
    assert turini.name == "コル・ド・テュリニ"
    assert find_stage("コル・ド・テュリニ") is turini
    assert find_stage("存在しない") is None
    for stage in stages:
        assert len(stage.line) >= 2
        assert len(stage.profile) >= 2
        assert stage.official_km > 0
        assert stage.reference
        assert stage.elevation_source


def test_turini_profile():
    stage = find_stage("turini")
    assert stage is not None
    analysis = analyze_stage(stage)
    # 概略線の距離は公式距離に近い（±15%以内）。
    assert analysis.distance_m / 1000 == pytest.approx(23.45, rel=0.15)
    # 最高地点はコル・ド・テュリニ（標高1607m）付近。
    assert analysis.max_elevation_m == pytest.approx(1607, abs=60)
    # ヘアピンが多い峠道である。
    assert analysis.hairpin_count >= 10
    assert analysis.ascent_m > 700
    assert sum(analysis.band_shares) == pytest.approx(1.0)
    assert analysis.grade in ("S", "A", "B")


def test_ouninpohja_crests():
    stage = find_stage("ouninpohja")
    assert stage is not None
    analysis = analyze_stage(stage)
    # ジャンプで有名なだけあり、起伏（クレスト）が多い。
    assert analysis.crest_count >= 5


def _synthetic_stage(profile, line=((35.0, 139.0), (35.01, 139.0))):
    return RallyStage(
        stage_id="test",
        name="テストSS",
        rally="テストラリー",
        country="日本",
        surface="ターマック（舗装）",
        start="A",
        goal="B",
        official_km=5.0,
        reference="テスト用",
        description="テスト",
        elevation_source="テスト",
        line=line,
        profile=profile,
    )


def test_analyze_flat_stage():
    profile = tuple((i * 100.0, 10.0) for i in range(51))
    analysis = analyze_stage(_synthetic_stage(profile))
    assert analysis.distance_m == pytest.approx(5000)
    assert analysis.ascent_m == 0
    assert analysis.steepest_gradient_pct == 0
    assert analysis.crest_count == 0
    assert analysis.band_shares[0] == pytest.approx(1.0)


def test_analyze_short_profile_raises():
    with pytest.raises(ValueError):
        analyze_stage(_synthetic_stage(((0.0, 10.0),)))


def test_count_crests():
    # 谷→山→谷→山→谷でクレスト2つ。
    elevations = [0, 5, 10, 5, 0, 5, 10, 5, 0]
    profile = tuple((i * 100.0, float(e)) for i, e in enumerate(elevations))
    assert count_crests(profile) == 2
    # 小さな起伏（3m未満）は数えない。
    small = tuple((i * 100.0, float(e)) for i, e in enumerate([0, 1, 2, 1, 0]))
    assert count_crests(small) == 0


def test_grade():
    assert grade_stage(35.0) == "S"
    assert grade_stage(25.0) == "A"
    assert grade_stage(18.0) == "B"
    assert grade_stage(10.0) == "C"
    assert grade_stage(5.0) == "D"
    # コーナー・登り・急坂・クレストが多いほどスコアが高い。
    assert grade_score(4.0, 40.0, 0.5, 0.5) > grade_score(1.0, 5.0, 0.0, 0.0)


def test_cli_rally_list_and_stage(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["wrgd", "rally"])
    main()
    out = capsys.readouterr().out
    assert "ラリーコース下調べ" in out
    assert "turini" in out
    assert "概略・推定" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "rally", "--stage", "turini"])
    main()
    out = capsys.readouterr().out
    assert "コル・ド・テュリニ" in out
    assert "コーナー" in out
    assert "キツさ格付け" in out
    assert "OpenStreetMap" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "rally", "--stage", "存在しない"])
    main()
    out = capsys.readouterr().out
    assert "Error" in out
