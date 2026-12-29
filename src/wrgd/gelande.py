"""ゲレンデ下調べ: 有名ゲレンデのコース斜度を事前に調べる。

コースの線はOpenStreetMap（© OpenStreetMap contributors、ODbL）の
piste:type=downhill のうち名前のあるものを、2026年12月にOverpass APIで
取得して同梱した静的データ（``wrgd/data/gelande.json``）を使う。
実行時にOverpassは叩かない。標高は国土地理院の標高タイル
（出典: 国土地理院）等、呼び出し側が用意した標高取得関数で得る。

斜度の区分（20度未満=初級、20〜30度=中級、30度以上=上級）は
``wrgd.analysis.ski.slope_level`` と同じ目安であり、スキー場公式の
コース難易度表示の代わりにはならない。
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from wrgd.analysis.ski import slope_level

# コース線の出典表示。
ATTRIBUTION = "コースの線: © OpenStreetMap contributors (ODbL)"

# 一番急な斜面を測る窓の長さ（m）と、窓として認める最低距離（m）。
_SLOPE_WINDOW_M = 100.0
_SLOPE_MIN_WINDOW_M = 50.0


@dataclass(frozen=True)
class GelandeCourse:
    """ゲレンデの1コース（同名の線をまとめたもの）。"""

    name: str
    difficulty: str | None  # OSMのpiste:difficulty（未設定はNone）
    lines: tuple[tuple[tuple[float, float], ...], ...]  # (lat, lon)の列


@dataclass(frozen=True)
class GelandeResort:
    """ゲレンデ1か所分。"""

    resort_id: str
    name: str
    courses: tuple[GelandeCourse, ...]


@dataclass(frozen=True)
class CourseSlope:
    """コースの斜度解析結果（下調べ用）。"""

    distance_m: float
    drop_m: float  # 標高差（最高点-最低点）
    average_angle_deg: float
    steepest_angle_deg: float  # 約100m窓で最も急な平均斜度
    level: str  # 初級/中級/上級の目安（推定）


@lru_cache(maxsize=1)
def load_resorts() -> tuple[GelandeResort, ...]:
    """同梱データからゲレンデ一覧を読み込む。"""
    text = resources.files("wrgd.data").joinpath("gelande.json").read_text("utf-8")
    data = json.loads(text)
    resorts = []
    for resort in data["resorts"]:
        courses = tuple(
            GelandeCourse(
                name=course["name"],
                difficulty=course.get("difficulty"),
                lines=tuple(
                    tuple((float(lat), float(lon)) for lat, lon in line)
                    for line in course["lines"]
                ),
            )
            for course in resort["courses"]
        )
        resorts.append(
            GelandeResort(resort_id=resort["id"], name=resort["name"], courses=courses)
        )
    return tuple(resorts)


def find_resort(query: str) -> GelandeResort | None:
    """IDまたは名前でゲレンデを探す。"""
    for resort in load_resorts():
        if query in (resort.resort_id, resort.name):
            return resort
    return None


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """2点間の距離（m）。"""
    radius = 6371000.0
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    d_lat = lat2 - lat1
    d_lon = math.radians(b[1] - a[1])
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    )
    return 2 * radius * math.asin(math.sqrt(h))


def analyze_course(
    course: GelandeCourse,
    get_elevation: Callable[[float, float], float],
) -> CourseSlope:
    """コースの距離・標高差・平均斜度・一番急な斜面を計算する。

    ``get_elevation(lat, lon)`` は標高（m）を返す関数。
    同名で複数の線がある場合は全ての線を合算し、一番急な斜面は
    約100m窓の平均斜度が最大の区間とする。
    """
    total_distance = 0.0
    elevations: list[float] = []
    steepest = 0.0
    for line in course.lines:
        if len(line) < 2:
            continue
        line_elevations = [get_elevation(lat, lon) for lat, lon in line]
        elevations.extend(line_elevations)
        cumulative = [0.0]
        for i in range(1, len(line)):
            cumulative.append(cumulative[-1] + _haversine_m(line[i - 1], line[i]))
        total_distance += cumulative[-1]
        for i in range(len(line)):
            for j in range(i + 1, len(line)):
                distance = cumulative[j] - cumulative[i]
                if distance < _SLOPE_MIN_WINDOW_M:
                    continue
                drop = abs(line_elevations[j] - line_elevations[i])
                angle = math.degrees(math.atan2(drop, distance))
                steepest = max(steepest, angle)
                # 点の間隔が粗い線でも、50m以上離れた最初の組は測る。
                if distance > _SLOPE_WINDOW_M:
                    break
    if not elevations or total_distance <= 0:
        raise ValueError(f"コースの線データが不足しています: {course.name}")
    drop_m = max(elevations) - min(elevations)
    average = math.degrees(math.atan2(drop_m, total_distance))
    return CourseSlope(
        distance_m=total_distance,
        drop_m=drop_m,
        average_angle_deg=average,
        steepest_angle_deg=steepest,
        level=slope_level(steepest),
    )
