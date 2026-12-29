"""ランナー向け・トレイルラン向け「走りの記録」のモデル。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GradientSection:
    """約300m窓で測った登り／下り区間。

    Attributes:
        start_distance_m: ルート開始地点からの距離（m）。
        distance_m: 区間の距離（m）。
        elevation_change_m: 区間の正味の標高差（m、下りは負）。
        average_gradient_pct: 区間の平均勾配（%、下りは負）。
    """

    start_distance_m: float
    distance_m: float
    elevation_change_m: float
    average_gradient_pct: float


@dataclass(frozen=True, slots=True)
class RunSummary:
    """坂道トレーニングの記録の集計（評価・区分は目安）。

    Attributes:
        distance_m: ルートの距離（m）。
        ascent_m: 累積の登り（m）。
        descent_m: 累積の下り（m）。
        steepest_climb: 一番キツい坂（約300m窓の平均勾配が最大の登り）。
            登りがなければ None。
        slope_shares: 坂の分布（平坦・ゆるい・急の距離割合、0〜1）。
        training_level: 坂道トレーニングとしての評価（目安）。
        ascent_per_km: 1kmあたりの登り（m/km）。
        tokyo_tower_count: 登った高さの東京タワー（333m）換算（個分）。
    """

    distance_m: float
    ascent_m: float
    descent_m: float
    steepest_climb: GradientSection | None
    slope_shares: dict[str, float]
    training_level: str
    ascent_per_km: float
    tokyo_tower_count: float


@dataclass(frozen=True, slots=True)
class TrailSummary:
    """トレイルランの記録の集計。

    Attributes:
        distance_m: ルートの距離（m）。
        ascent_m: 累積標高（登りの合計、m）。
        descent_m: 累積の下り（m）。
        effort_km: エフォートkm（距離km＋累積標高m÷100）。
            トレイルランニングで一般的な「実質距離」の指標。
        highest_elevation_m: 最高点の標高（m）。
        highest_distance_m: 最高点がルート開始から何m地点か。
        steepest_climb: 一番キツい登り（約300m窓）。なければ None。
        steepest_descent: 一番急な下り（約300m窓、脚に来る下り）。
            なければ None。
    """

    distance_m: float
    ascent_m: float
    descent_m: float
    effort_km: float
    highest_elevation_m: float
    highest_distance_m: float
    steepest_climb: GradientSection | None
    steepest_descent: GradientSection | None
