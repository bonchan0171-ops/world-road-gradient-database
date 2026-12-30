"""駅伝コース下調べと山登り5区シミュレーターのテスト。"""

import pytest

from wrgd.ekiden import (
    EkidenSection,
    analyze_section,
    categorize_section,
    find_race,
    find_section,
    format_pace,
    format_time,
    hakone_fifth_section,
    load_races,
    pace_factor,
    parse_pace,
    simulate_section,
)


def test_load_races_bundled_data():
    races = load_races()
    assert [race.race_id for race in races] == [
        "hakone",
        "newyear",
        "izumo",
        "alljapan",
        "koukou-men",
        "koukou-women",
    ]
    hakone = find_race("hakone")
    assert hakone is not None
    assert hakone.name == "箱根駅伝"
    assert len(hakone.sections) == 10
    assert find_race("箱根駅伝") is hakone
    assert find_race("存在しない") is None
    for race in races:
        assert race.sections
        for section in race.sections:
            assert len(section.line) >= 2
            assert len(section.profile) >= 2
            assert section.official_km > 0


def test_hakone_fifth_section_profile():
    section = hakone_fifth_section()
    assert section.name == "5区"
    assert section.official_km == pytest.approx(20.8)
    analysis = analyze_section(section)
    # 概略線の距離は公式距離に近い（±10%以内）。
    assert analysis.distance_m / 1000 == pytest.approx(20.8, rel=0.10)
    # 最高地点は国道1号最高地点（標高約874m）付近。
    assert analysis.max_elevation_m == pytest.approx(874, abs=60)
    # 累積登りは標高差約840m前後以上ある。
    assert analysis.ascent_m > 700
    assert analysis.category == "HC"
    assert sum(analysis.band_shares) == pytest.approx(1.0)


def test_analyze_flat_section():
    profile = tuple((i * 100.0, 10.0) for i in range(51))
    section = EkidenSection(
        name="1区",
        start="A",
        goal="B",
        official_km=5.0,
        line=((35.0, 139.0), (35.01, 139.0)),
        profile=profile,
    )
    analysis = analyze_section(section)
    assert analysis.distance_m == pytest.approx(5000)
    assert analysis.ascent_m == 0
    assert analysis.steepest_gradient_pct == 0
    assert analysis.category == "カテゴリ外"
    assert analysis.band_shares[0] == pytest.approx(1.0)


def test_analyze_steep_section():
    # 100mごとに8m登る8%の坂が3km続く。
    profile = tuple((i * 100.0, i * 8.0) for i in range(31))
    section = EkidenSection(
        name="5区",
        start="A",
        goal="B",
        official_km=3.0,
        line=((35.0, 139.0), (35.01, 139.0)),
        profile=profile,
    )
    analysis = analyze_section(section)
    assert analysis.ascent_m == pytest.approx(240)
    assert analysis.steepest_gradient_pct == pytest.approx(8.0, abs=0.5)
    assert analysis.band_shares[2] == pytest.approx(1.0)
    assert analysis.category == "3"


def test_analyze_section_empty_raises():
    section = EkidenSection(
        name="空",
        start="A",
        goal="B",
        official_km=1.0,
        line=((35.0, 139.0),),
        profile=((0.0, 10.0),),
    )
    with pytest.raises(ValueError):
        analyze_section(section)
    with pytest.raises(ValueError):
        simulate_section(section, 270)


def test_categorize_section():
    assert categorize_section(840) == "HC"
    assert categorize_section(500) == "1"
    assert categorize_section(300) == "2"
    assert categorize_section(200) == "3"
    assert categorize_section(100) == "4"
    assert categorize_section(50) == "カテゴリ外"


def test_pace_factor():
    assert pace_factor(0.0) == pytest.approx(1.0)
    # 登りは遅くなり、下りは速くなる（上限あり）。
    assert pace_factor(0.05) > 1.3
    assert pace_factor(0.10) > pace_factor(0.05)
    assert pace_factor(-0.05) < 1.0
    assert pace_factor(-0.20) >= 0.85
    assert pace_factor(0.50) <= 3.0


def test_simulate_flat_section():
    profile = tuple((i * 100.0, 10.0) for i in range(101))
    section = EkidenSection(
        name="1区",
        start="A",
        goal="B",
        official_km=10.0,
        line=((35.0, 139.0), (35.01, 139.0)),
        profile=profile,
    )
    result = simulate_section(section, 300)  # 5分/km
    assert result.total_time_sec == pytest.approx(3000)
    assert len(result.km_splits_sec) == 10
    assert result.slowest_pace_sec_per_km == pytest.approx(300)


def test_simulate_hakone_fifth():
    section = hakone_fifth_section()
    result = simulate_section(section, 180)  # 平地3分/km
    # 山登りなので平地換算（約62分）より大幅に遅くなる。
    assert result.total_time_sec > 180 * 20.8 * 1.2
    assert result.slowest_km >= 5
    assert result.slowest_pace_sec_per_km > 180 * 1.5
    with pytest.raises(ValueError):
        simulate_section(section, 0)


def test_find_section():
    hakone = find_race("hakone")
    assert hakone is not None
    assert find_section(hakone, "10区") is not None
    assert find_section(hakone, "11区") is None


def test_parse_and_format():
    assert parse_pace("4:30") == pytest.approx(270)
    assert parse_pace("4.5") == pytest.approx(270)
    assert format_time(3725) == "1時間02分05秒"
    assert format_time(125) == "2分05秒"
    assert format_pace(270) == "4分30秒/km"


def test_cli_ekiden_list_and_sections(capsys, monkeypatch):
    from wrgd.cli import main

    monkeypatch.setattr("sys.argv", ["wrgd", "ekiden"])
    main()
    out = capsys.readouterr().out
    assert "箱根駅伝" in out
    assert "ニューイヤー駅伝" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "ekiden", "--race", "hakone"])
    main()
    out = capsys.readouterr().out
    assert "5区" in out
    assert "HC" in out

    monkeypatch.setattr(
        "sys.argv", ["wrgd", "ekiden", "--race", "hakone", "--section", "5区"]
    )
    main()
    out = capsys.readouterr().out
    assert "一番キツい坂" in out
    assert "格付け" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "ekiden", "--race", "存在しない"])
    main()
    out = capsys.readouterr().out
    assert "Error" in out

    monkeypatch.setattr(
        "sys.argv", ["wrgd", "ekiden", "--race", "hakone", "--section", "11区"]
    )
    main()
    out = capsys.readouterr().out
    assert "Error" in out


def test_cli_ekiden_simulator(capsys, monkeypatch):
    from wrgd.cli import main

    monkeypatch.setattr("sys.argv", ["wrgd", "ekiden", "--pace", "4:30"])
    main()
    out = capsys.readouterr().out
    assert "山登り5区シミュレーター" in out
    assert "試算タイム" in out
    assert "1kmラップ" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "ekiden", "--pace", "0:00"])
    main()
    out = capsys.readouterr().out
    assert "Error" in out
