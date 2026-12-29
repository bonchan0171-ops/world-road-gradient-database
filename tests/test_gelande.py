"""ゲレンデ下調べのテスト。"""

import math

import pytest

from wrgd.gelande import (
    GelandeCourse,
    analyze_course,
    find_resort,
    load_resorts,
)


def test_load_resorts_bundled_data():
    resorts = load_resorts()
    assert len(resorts) == 8
    happo = find_resort("happo")
    assert happo is not None
    assert happo.name == "白馬八方尾根"
    assert len(happo.courses) >= 20
    assert find_resort("白馬八方尾根") is happo
    assert find_resort("存在しない") is None
    for resort in resorts:
        assert resort.courses
        for course in resort.courses:
            assert course.lines
            for line in course.lines:
                assert len(line) >= 2


def test_analyze_course_steep_slope():
    # 緯度方向に約111m間隔で並び、標高が100mずつ下がる斜面。
    line = tuple((36.7 + i * 0.001, 137.8) for i in range(11))
    course = GelandeCourse(name="テスト", difficulty=None, lines=(line,))
    slope = analyze_course(course, lambda lat, lon: (36.71 - lat) * 100000)
    assert slope.distance_m == pytest.approx(1112, rel=0.02)
    assert slope.drop_m == pytest.approx(1000, rel=0.01)
    expected = math.degrees(math.atan2(100, 111.2))
    assert slope.steepest_angle_deg == pytest.approx(expected, abs=1.0)
    assert slope.level == "上級"


def test_analyze_course_gentle_slope():
    line = tuple((36.7 + i * 0.001, 137.8) for i in range(11))
    course = GelandeCourse(name="テスト", difficulty="easy", lines=(line,))
    slope = analyze_course(course, lambda lat, lon: (36.71 - lat) * 10000)
    assert slope.level == "初級"
    assert slope.average_angle_deg < 10


def test_analyze_course_empty_raises():
    course = GelandeCourse(name="空", difficulty=None, lines=())
    with pytest.raises(ValueError):
        analyze_course(course, lambda lat, lon: 0.0)


def test_cli_gelande_list_and_courses(capsys, monkeypatch):
    from wrgd.cli import main

    monkeypatch.setattr("sys.argv", ["wrgd", "gelande"])
    main()
    out = capsys.readouterr().out
    assert "白馬八方尾根" in out
    assert "使い方" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "gelande", "--resort", "happo"])
    main()
    out = capsys.readouterr().out
    assert "白馬八方尾根 のコース" in out

    monkeypatch.setattr("sys.argv", ["wrgd", "gelande", "--resort", "存在しない"])
    main()
    assert "ゲレンデが見つかりません" in capsys.readouterr().out

    monkeypatch.setattr(
        "sys.argv",
        ["wrgd", "gelande", "--resort", "happo", "--course", "存在しない"],
    )
    main()
    assert "コースが見つかりません" in capsys.readouterr().out


def test_cli_gelande_course_analysis(capsys, monkeypatch):
    from wrgd import cli

    class FakeLoader:
        """国土地理院タイル取得の代わりに緯度から標高を返す。"""

        source_label = "テスト用標高"
        tile_count = 1

        def __init__(self, cache_dir):
            self.cache_dir = cache_dir

        def prepare(self, coordinates):
            assert coordinates

        def get_elevation(self, lat, lon):
            return lat * 10000

    monkeypatch.setattr(cli, "GSIDEMLoader", FakeLoader)
    happo = find_resort("happo")
    assert happo is not None
    course_name = happo.courses[0].name
    monkeypatch.setattr(
        "sys.argv",
        ["wrgd", "gelande", "--resort", "happo", "--course", course_name],
    )
    cli.main()
    out = capsys.readouterr().out
    assert course_name in out
    assert "一番急な斜面" in out
    assert "テスト用標高" in out
