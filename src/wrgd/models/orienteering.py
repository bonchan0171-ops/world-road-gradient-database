"""オリエンテーリング向け「走りの振り返り」のモデル。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ControlPoint:
    """コントロール（GPXのウェイポイント）とみなす地点。

    Attributes:
        name: コントロール名（GPXの name。なければ連番）。
        latitude: 緯度。
        longitude: 経度。
    """

    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True, slots=True)
class LegSummary:
    """コントロール間のレッグ（区間）の集計。推定を含む試算。

    Attributes:
        index: レッグ番号（1始まり）。
        from_name: 始点のコントロール名（先頭は「スタート」）。
        to_name: 終点のコントロール名（末尾は「フィニッシュ」）。
        straight_distance_m: 始点と終点の直線距離（m）。
        run_distance_m: 軌跡に沿って走った距離（m）。
        detour_ratio: 迂回率（走行距離÷直線距離）。直線距離が
            ほぼ0の場合は None。
        ascent_m: レッグ内の累積登り（m）。
        descent_m: レッグ内の累積下り（m）。
        duration_s: レッグの所要時間（秒）。時刻がなければ None。
        pace_s_per_km: 走行距離に対するペース（秒/km）。
            時刻がなければ None。
        climb_per_km: 走行距離1kmあたりの登り（m/km）。
            「一番キツいレッグ」の判定に使う目安。
    """

    index: int
    from_name: str
    to_name: str
    straight_distance_m: float
    run_distance_m: float
    detour_ratio: float | None
    ascent_m: float
    descent_m: float
    duration_s: float | None
    pace_s_per_km: float | None
    climb_per_km: float


@dataclass(frozen=True, slots=True)
class OrienteeringSummary:
    """オリエンテーリングの振り返りの集計（公式の成績・解析ではない試算）。

    Attributes:
        distance_m: 走った距離（m）。
        ascent_m: 累積登り（m）。
        descent_m: 累積下り（m）。
        duration_s: 所要時間（秒）。時刻がなければ None。
        pace_s_per_km: 平均ペース（秒/km）。時刻がなければ None。
        control_count: コントロール数（ウェイポイント数）。
        legs: レッグごとの集計。ウェイポイントがなければ空。
        most_detoured_leg: 一番迂回したレッグ（迂回率が最大）。
            レッグがなければ None。
        toughest_leg: 一番キツかったレッグ（1kmあたりの登りが最大、
            目安）。レッグがなければ None。
        straight_distance_m: スタートからフィニッシュまでの
            コントロール間直線距離の合計（m）。レッグがなければ None。
        overall_detour_ratio: 全体の迂回率（走行距離÷直線距離合計）。
            レッグがなければ None。
    """

    distance_m: float
    ascent_m: float
    descent_m: float
    duration_s: float | None
    pace_s_per_km: float | None
    control_count: int
    legs: tuple[LegSummary, ...]
    most_detoured_leg: LegSummary | None
    toughest_leg: LegSummary | None
    straight_distance_m: float | None
    overall_detour_ratio: float | None
