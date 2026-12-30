"""駅伝コース下調べと山登り5区シミュレーター。

対象は箱根駅伝、ニューイヤー駅伝、出雲駅伝、全日本大学駅伝、
全国高校駅伝（男子・女子）の6大会。区間の線は、中継所と主な通過地点
（公開情報に基づく概略位置）をOpenStreetMap（© OpenStreetMap
contributors、ODbL）の道路で結んで作った概略線であり、実際の走行
ラインとは異なる。標高プロファイルは国土地理院の標高タイル
（出典: 国土地理院）から約100m間隔で取得して同梱した推定値。
公式距離は各大会の公開情報（2026年12月確認）による。

区間の格付けはツール・ド・フランス式の考え方を参考にした目安で、
スコア = 累積登り(m) ÷ 10 とし、HC: 70以上、1級: 45以上、
2級: 28以上、3級: 15以上、4級: 7以上、それ未満はカテゴリ外。
公式の格付けではない。

山登り5区シミュレーターは、勾配によるランニングのエネルギーコスト
変化をMinetti et al. (2002, Journal of Applied Physiology) の回帰式
で推定し、平地ペースから区間タイムを試算する目安である。下りでの
速度向上は現実に合わせて上限を設けている。実際のタイムは風・気温・
路面・体調などで変わる。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

# コース線と標高の出典表示。
ATTRIBUTION = (
    "コースの線: © OpenStreetMap contributors (ODbL) を基に作成した概略線 / "
    "標高: 国土地理院（標高タイル）"
)

# 概略データである旨の注意書き。
DISCLAIMER = (
    "区間の線と標高は概略・推定であり、実際の走行ラインや公式の"
    "高低差とは異なります。"
)

# 一番キツい坂を測る窓の長さ（m）。
_STEEPEST_WINDOW_M = 300.0

# 累積登り/下りのノイズ除去しきい値（m）。
_NOISE_THRESHOLD_M = 3.0

# 格付けのしきい値（スコア下限, カテゴリ）を大きい順に並べる。
_CATEGORY_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (70.0, "HC"),
    (45.0, "1"),
    (28.0, "2"),
    (15.0, "3"),
    (7.0, "4"),
)

# 勾配分布の区分（絶対値%）: 平坦 / ゆるい坂 / 急な坂。
GRADIENT_BANDS: tuple[tuple[str, float], ...] = (
    ("平坦（3%未満）", 3.0),
    ("ゆるい坂（3〜6%）", 6.0),
    ("急な坂（6%以上）", float("inf")),
)


@dataclass(frozen=True)
class EkidenSection:
    """駅伝の1区間（概略線と標高プロファイル付き）。"""

    name: str
    start: str
    goal: str
    official_km: float
    line: tuple[tuple[float, float], ...]  # (lat, lon) の列
    profile: tuple[tuple[float, float], ...]  # (距離m, 標高m) の列


@dataclass(frozen=True)
class EkidenRace:
    """駅伝1大会分。"""

    race_id: str
    name: str
    sections: tuple[EkidenSection, ...]


@dataclass(frozen=True)
class SectionAnalysis:
    """区間の坂解析結果（下調べ用、推定）。"""

    distance_m: float  # 概略線の距離
    official_km: float
    ascent_m: float  # 累積登り
    descent_m: float  # 累積下り
    max_elevation_m: float
    min_elevation_m: float
    steepest_gradient_pct: float  # 約300m窓で最も急な登りの平均勾配
    steepest_at_m: float  # その開始地点（区間先頭からの距離m）
    band_shares: tuple[float, ...]  # GRADIENT_BANDS ごとの距離割合
    category: str  # HC/1/2/3/4/カテゴリ外（目安）


@dataclass(frozen=True)
class SimulationResult:
    """山登り5区シミュレーションの試算結果（目安）。"""

    flat_pace_sec_per_km: float
    total_time_sec: float
    distance_m: float
    ascent_m: float
    km_splits_sec: tuple[float, ...]  # 1kmごとのラップ（秒、最後は端数区間）
    slowest_km: int  # 最も遅い1km（1始まり）
    slowest_pace_sec_per_km: float


@lru_cache(maxsize=1)
def load_races() -> tuple[EkidenRace, ...]:
    """同梱データから駅伝大会一覧を読み込む。"""
    text = resources.files("wrgd.data").joinpath("ekiden.json").read_text("utf-8")
    data = json.loads(text)
    races = []
    for race in data["races"]:
        sections = tuple(
            EkidenSection(
                name=section["name"],
                start=section["start"],
                goal=section["goal"],
                official_km=float(section["official_km"]),
                line=tuple((float(lat), float(lon)) for lat, lon in section["line"]),
                profile=tuple(
                    (float(dist), float(elev)) for dist, elev in section["profile"]
                ),
            )
            for section in race["sections"]
        )
        races.append(
            EkidenRace(race_id=race["id"], name=race["name"], sections=sections)
        )
    return tuple(races)


def find_race(query: str) -> EkidenRace | None:
    """IDまたは名前で大会を探す。"""
    for race in load_races():
        if query in (race.race_id, race.name):
            return race
    return None


def find_section(race: EkidenRace, query: str) -> EkidenSection | None:
    """区間名（例: 5区）で区間を探す。"""
    for section in race.sections:
        if section.name == query:
            return section
    return None


def categorize_section(ascent_m: float) -> str:
    """累積登りから区間の格付け（目安）を返す。"""
    score = ascent_m / 10.0
    for threshold, category in _CATEGORY_THRESHOLDS:
        if score >= threshold:
            return category
    return "カテゴリ外"


def _cumulative_ascent_descent(
    profile: tuple[tuple[float, float], ...],
) -> tuple[float, float]:
    """しきい値未満の上下をノイズとして除いた累積登り/下りを返す。"""
    ascent = 0.0
    descent = 0.0
    reference = profile[0][1]
    for _dist, elev in profile[1:]:
        diff = elev - reference
        if diff >= _NOISE_THRESHOLD_M:
            ascent += diff
            reference = elev
        elif diff <= -_NOISE_THRESHOLD_M:
            descent += -diff
            reference = elev
    return ascent, descent


def analyze_section(section: EkidenSection) -> SectionAnalysis:
    """区間の距離・累積登り/下り・一番キツい坂・勾配分布・格付けを計算する。"""
    profile = section.profile
    if len(profile) < 2:
        raise ValueError(f"区間のプロファイルが不足しています: {section.name}")
    distance_m = profile[-1][0] - profile[0][0]
    elevations = [elev for _dist, elev in profile]
    ascent, descent = _cumulative_ascent_descent(profile)

    steepest_gradient = 0.0
    steepest_at = profile[0][0]
    for i in range(len(profile)):
        for j in range(i + 1, len(profile)):
            run = profile[j][0] - profile[i][0]
            if run < _STEEPEST_WINDOW_M * 0.8:
                continue
            gradient = (profile[j][1] - profile[i][1]) / run * 100.0
            if gradient > steepest_gradient:
                steepest_gradient = gradient
                steepest_at = profile[i][0]
            if run >= _STEEPEST_WINDOW_M:
                break

    band_distances = [0.0] * len(GRADIENT_BANDS)
    for i in range(1, len(profile)):
        run = profile[i][0] - profile[i - 1][0]
        if run <= 0:
            continue
        gradient = abs(profile[i][1] - profile[i - 1][1]) / run * 100.0
        for band_index, (_label, limit) in enumerate(GRADIENT_BANDS):
            if gradient < limit:
                band_distances[band_index] += run
                break
    band_shares = tuple(
        band_distance / distance_m if distance_m > 0 else 0.0
        for band_distance in band_distances
    )

    return SectionAnalysis(
        distance_m=distance_m,
        official_km=section.official_km,
        ascent_m=ascent,
        descent_m=descent,
        max_elevation_m=max(elevations),
        min_elevation_m=min(elevations),
        steepest_gradient_pct=steepest_gradient,
        steepest_at_m=steepest_at - profile[0][0],
        band_shares=band_shares,
        category=categorize_section(ascent),
    )


def pace_factor(gradient_fraction: float) -> float:
    """勾配（小数、登りが正）に対するペース倍率の目安を返す。

    Minetti et al. (2002) のエネルギーコスト回帰式
    C(i) = 155.4i^5 - 30.4i^4 - 43.3i^3 + 46.3i^2 + 19.5i + 3.6
    （J/kg/m、iは勾配）の平地（i=0）に対する比を使う。
    勾配は±20%で頭打ちにし、下りの速度向上は15%まで、登りの
    ペース低下は3倍までを上限とする目安。
    """
    i = max(-0.20, min(0.20, gradient_fraction))
    cost = 155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + 3.6
    factor = cost / 3.6
    return max(0.85, min(3.0, factor))


def simulate_section(
    section: EkidenSection, flat_pace_sec_per_km: float
) -> SimulationResult:
    """平地ペース（秒/km）から区間タイムを試算する（目安）。"""
    if flat_pace_sec_per_km <= 0:
        raise ValueError("平地ペースは正の値で指定してください。")
    profile = section.profile
    if len(profile) < 2:
        raise ValueError(f"区間のプロファイルが不足しています: {section.name}")
    ascent, _descent = _cumulative_ascent_descent(profile)

    total_time = 0.0
    splits: list[float] = []
    split_time = 0.0
    split_distance = 0.0
    for i in range(1, len(profile)):
        run = profile[i][0] - profile[i - 1][0]
        if run <= 0:
            continue
        gradient = (profile[i][1] - profile[i - 1][1]) / run
        segment_time = flat_pace_sec_per_km * pace_factor(gradient) * run / 1000.0
        total_time += segment_time
        # 1kmごとにラップを区切る（境界をまたぐ場合は比例配分）。
        remaining = run
        while remaining > 0:
            room = 1000.0 - split_distance
            take = min(room, remaining)
            split_time += segment_time * take / run
            split_distance += take
            remaining -= take
            if split_distance >= 1000.0:
                splits.append(split_time)
                split_time = 0.0
                split_distance = 0.0
    if split_distance > 0:
        splits.append(split_time)

    slowest_km = 1
    slowest_pace = 0.0
    for index, split in enumerate(splits):
        # 端数の最終区間は1km換算ペースで比べる。
        length_km = 1.0
        if index == len(splits) - 1 and split_distance > 0:
            length_km = split_distance / 1000.0
        pace = split / length_km
        if pace > slowest_pace:
            slowest_pace = pace
            slowest_km = index + 1

    return SimulationResult(
        flat_pace_sec_per_km=flat_pace_sec_per_km,
        total_time_sec=total_time,
        distance_m=profile[-1][0] - profile[0][0],
        ascent_m=ascent,
        km_splits_sec=tuple(splits),
        slowest_km=slowest_km,
        slowest_pace_sec_per_km=slowest_pace,
    )


def hakone_fifth_section() -> EkidenSection:
    """箱根駅伝5区（山登り）を返す。"""
    race = find_race("hakone")
    if race is None:  # 同梱データが壊れている場合のみ
        raise ValueError("箱根駅伝のデータが見つかりません。")
    section = find_section(race, "5区")
    if section is None:
        raise ValueError("箱根駅伝5区のデータが見つかりません。")
    return section


def parse_pace(text: str) -> float:
    """ペース文字列（例: 4:30 または 4.5）を秒/kmに変換する。"""
    text = text.strip()
    if ":" in text:
        minutes, _, seconds = text.partition(":")
        return int(minutes) * 60 + float(seconds)
    return float(text) * 60.0


def format_time(total_seconds: float) -> str:
    """秒数を「1時間23分45秒」形式にする。"""
    total = int(round(total_seconds))
    hours, remainder = divmod(total, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}時間{minutes:02d}分{seconds:02d}秒"
    return f"{minutes}分{seconds:02d}秒"


def format_pace(sec_per_km: float) -> str:
    """秒/kmを「4分30秒/km」形式にする。"""
    total = int(round(sec_per_km))
    minutes, seconds = divmod(total, 60)
    return f"{minutes}分{seconds:02d}秒/km"
