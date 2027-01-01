"""ラリーコース（SS）下調べ。

WRCなどの有名スペシャルステージ（SS）を対象に、勾配・コーナー・
起伏を解析する。収録ステージはラリージャパンの三河湖・額田、
ラリー・モンテカルロのコル・ド・テュリニ、ラリー・フィンランドの
オウニンポーヤ、ラリー・スウェーデンのヴァルゴーセン。

ステージの線は、公開情報に基づく主な通過地点をOpenStreetMap
（© OpenStreetMap contributors、ODbL）の道路で結んで作った概略線
であり、実際の競技コースや走行ラインとは異なる（公式コース図の
転載はしていない）。標高プロファイルは、日本国内は国土地理院の
標高タイル（出典: 国土地理院）、海外はCopernicus DEM GLO-30
（ESA）から約100m間隔で取得して同梱した推定値。公式距離は
各大会の公開情報（2027年1月確認）による参考値で、年により
コース設定は変わる。

「キツさ」格付けは、ワインディング度（1kmあたりコーナー数）・
累積登り（1kmあたり）・急な坂の割合・クレストの多さから求めた目安であり、
公式の難易度ではない。クレスト（跳ねるかもしれない起伏）の数も
標高プロファイルからの推定である。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from wrgd.analysis.corners import analyze_corners
from wrgd.ekiden import GRADIENT_BANDS

# コース線と標高の出典表示。
ATTRIBUTION = (
    "コースの線: © OpenStreetMap contributors (ODbL) を基に作成した概略線 / "
    "標高: 国土地理院（標高タイル）・Copernicus DEM GLO-30（ESA）"
)

# 概略データである旨の注意書き。
DISCLAIMER = (
    "ステージの線と標高は概略・推定であり、実際の競技コースや"
    "公式の高低差とは異なります。格付けとクレスト数は目安です。"
)

# 一番キツい坂を測る窓の長さ（m）。
_STEEPEST_WINDOW_M = 300.0

# 累積登り/下りのノイズ除去しきい値（m）。
_NOISE_THRESHOLD_M = 3.0

# クレストとみなす起伏の最小の高低差（m）。
_CREST_MIN_DROP_M = 3.0

# キツさ格付けのしきい値（スコア下限, 格付け）を大きい順に並べる。
_GRADE_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (30.0, "S"),
    (22.0, "A"),
    (15.0, "B"),
    (9.0, "C"),
)


@dataclass(frozen=True)
class RallyStage:
    """ラリーの1ステージ（概略線と標高プロファイル付き）。"""

    stage_id: str
    name: str
    rally: str
    country: str
    surface: str
    start: str
    goal: str
    official_km: float
    reference: str
    description: str
    elevation_source: str
    line: tuple[tuple[float, float], ...]  # (lat, lon) の列
    profile: tuple[tuple[float, float], ...]  # (距離m, 標高m) の列


@dataclass(frozen=True)
class StageAnalysis:
    """ステージの坂・コーナー解析結果（下調べ用、推定）。"""

    distance_m: float  # 概略線の距離
    official_km: float
    ascent_m: float  # 累積登り
    descent_m: float  # 累積下り
    max_elevation_m: float
    min_elevation_m: float
    steepest_gradient_pct: float  # 約300m窓で最も急な登りの平均勾配
    steepest_at_m: float  # その開始地点（ステージ先頭からの距離m）
    band_shares: tuple[float, ...]  # GRADIENT_BANDS ごとの距離割合
    corner_count: int
    hairpin_count: int
    left_count: int
    right_count: int
    winding_per_km: float  # ワインディング度（コーナー数/km）
    crest_count: int  # クレスト（起伏）の推定数
    grade: str  # キツさ格付け S/A/B/C/D（目安）
    grade_score: float


@lru_cache(maxsize=1)
def load_stages() -> tuple[RallyStage, ...]:
    """同梱データからラリーステージ一覧を読み込む。"""
    text = resources.files("wrgd.data").joinpath("rally.json").read_text("utf-8")
    data = json.loads(text)
    return tuple(
        RallyStage(
            stage_id=stage["id"],
            name=stage["name"],
            rally=stage["rally"],
            country=stage["country"],
            surface=stage["surface"],
            start=stage["start"],
            goal=stage["goal"],
            official_km=float(stage["official_km"]),
            reference=stage["reference"],
            description=stage["description"],
            elevation_source=stage["elevation_source"],
            line=tuple((float(lat), float(lon)) for lat, lon in stage["line"]),
            profile=tuple(
                (float(dist), float(elev)) for dist, elev in stage["profile"]
            ),
        )
        for stage in data["stages"]
    )


def find_stage(query: str) -> RallyStage | None:
    """IDまたは名前でステージを探す。"""
    for stage in load_stages():
        if query in (stage.stage_id, stage.name):
            return stage
    return None


def grade_score(
    winding_per_km: float,
    ascent_per_km: float,
    steep_share: float,
    crest_per_km: float = 0.0,
) -> float:
    """キツさスコア（目安）を返す。

    スコア = ワインディング度×2 + 1kmあたり累積登り÷5
    + 急な坂（6%以上）の割合×20 + 1kmあたりクレスト数×4。
    コーナーの多さ、登りの多さ、急な坂の多さ、起伏の多さを
    足し合わせた物差しで、公式の難易度ではない。
    """
    return (
        winding_per_km * 2.0
        + ascent_per_km / 5.0
        + steep_share * 20.0
        + crest_per_km * 4.0
    )


def grade_stage(score: float) -> str:
    """キツさスコアから格付け（S/A/B/C/D、目安）を返す。"""
    for threshold, grade in _GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return "D"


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


def count_crests(profile: tuple[tuple[float, float], ...]) -> int:
    """クレスト（跳ねるかもしれない起伏）の推定数を返す。

    登りから下りに転じる地点のうち、直前の谷から3m以上登って
    いて、その後3m以上下るものを1つのクレストと数える目安。
    ジャンプの有無や飛距離を保証するものではない。
    """
    crests = 0
    valley = profile[0][1]
    peak = profile[0][1]
    climbing = False
    for _dist, elev in profile[1:]:
        if climbing:
            peak = max(peak, elev)
            if peak - elev >= _CREST_MIN_DROP_M:
                if peak - valley >= _CREST_MIN_DROP_M:
                    crests += 1
                climbing = False
                valley = elev
        else:
            valley = min(valley, elev)
            if elev - valley >= _CREST_MIN_DROP_M:
                climbing = True
                peak = elev
    return crests


def analyze_stage(stage: RallyStage) -> StageAnalysis:
    """ステージの距離・登り/下り・坂・コーナー・格付けを計算する。"""
    profile = stage.profile
    if len(profile) < 2:
        raise ValueError(f"ステージのプロファイルが不足しています: {stage.name}")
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

    corners = analyze_corners(list(stage.line))
    distance_km = distance_m / 1000.0
    # ワインディング度は概略線（プロファイル）距離あたりで数える。
    winding_per_km = corners.total_count / distance_km if distance_km > 0 else 0.0
    crests = count_crests(profile)
    score = grade_score(
        winding_per_km,
        ascent / distance_km if distance_km > 0 else 0.0,
        band_shares[-1] if band_shares else 0.0,
        crests / distance_km if distance_km > 0 else 0.0,
    )

    return StageAnalysis(
        distance_m=distance_m,
        official_km=stage.official_km,
        ascent_m=ascent,
        descent_m=descent,
        max_elevation_m=max(elevations),
        min_elevation_m=min(elevations),
        steepest_gradient_pct=steepest_gradient,
        steepest_at_m=steepest_at - profile[0][0],
        band_shares=band_shares,
        corner_count=corners.total_count,
        hairpin_count=corners.hairpin_count,
        left_count=corners.left_count,
        right_count=corners.right_count,
        winding_per_km=winding_per_km,
        crest_count=crests,
        grade=grade_stage(score),
        grade_score=score,
    )
