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
