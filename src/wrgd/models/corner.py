"""コーナー（カーブ）のモデル。

オートバイのライダー向けに、ルート中のカーブを数えるためのモデル。
区分（category）は進行方向の変化量（角度）による推定であり、
公式の格付けではない。
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Corner:
    """検出された1つのコーナー。

    Attributes:
        distance_m: ルート開始地点からコーナー頂点までの距離（m）。
        latitude: コーナー頂点の緯度。
        longitude: コーナー頂点の経度。
        direction: "left"（左コーナー）または "right"（右コーナー）。
        angle_deg: 進行方向の変化量の合計（度、正の値）。
        category: "gentle" / "medium" / "sharp" / "hairpin"。
        radius_m: 区間長と角度から求めた半径の目安（m）。
    """

    distance_m: float
    latitude: float
    longitude: float
    direction: str
    angle_deg: float
    category: str
    radius_m: float


@dataclass(frozen=True, slots=True)
class CornerSummary:
    """ルート全体のコーナー集計。

    Attributes:
        corners: 検出されたコーナーの一覧（ルート順）。
        total_distance_m: ルート全長（m）。
    """

    corners: tuple[Corner, ...]
    total_distance_m: float

    @property
    def total_count(self) -> int:
        """コーナーの総数。"""
        return len(self.corners)

    @property
    def hairpin_count(self) -> int:
        """ヘアピン（急な折り返し）の数。"""
        return sum(1 for corner in self.corners if corner.category == "hairpin")

    @property
    def left_count(self) -> int:
        """左コーナーの数。"""
        return sum(1 for corner in self.corners if corner.direction == "left")

    @property
    def right_count(self) -> int:
        """右コーナーの数。"""
        return sum(1 for corner in self.corners if corner.direction == "right")

    @property
    def winding_per_km(self) -> float:
        """ワインディング度（1kmあたりのコーナー数）。"""
        if self.total_distance_m <= 0:
            return 0.0
        return self.total_count / (self.total_distance_m / 1000.0)

    def category_counts(self) -> dict[str, int]:
        """区分ごとのコーナー数を返す。"""
        counts = {"gentle": 0, "medium": 0, "sharp": 0, "hairpin": 0}
        for corner in self.corners:
            counts[corner.category] = counts.get(corner.category, 0) + 1
        return counts
