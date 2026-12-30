"""帰宅/避難ルート確認と車椅子/ベビーカールートの下調べ。

出発地と目的地から歩行ルートの候補を複数取得し、橋・水が
たまりやすいかもしれない窪地・急な坂・階段を平時に確認する
ための補助の道具。

注意: 公式のハザードマップやリアルタイムの通行情報の代わりには
ならない。冠水・通行止め・橋の状態は保証せず、災害時は自治体等の
公式情報を優先すること。表示する「窪地」「急な坂」は標高データ
からの推定であり、地形のみを考慮しているため排水施設や人工物に
より実際と異なる場合がある。

ルーティングは FOSSGIS e.V. の公開 Valhalla デモサーバー
（valhalla1.openstreetmap.de）を使う。利用方針は OSRM / Nominatim の
デモサーバーと同様のフェアユース（識別可能な User-Agent と
X-Client-Id、1秒に1回程度まで、商用サービスの主部にしない）。
地名検索は OpenStreetMap Foundation の Nominatim 公開サーバーを使う
（最大1リクエスト/秒、識別可能な User-Agent、出典表示）。
標高は国土地理院の標高タイル（出典: 国土地理院）。

参考:
- Valhalla 公開デモサーバー: https://valhalla.openstreetmap.de/
- Nominatim 利用ポリシー:
  https://operations.osmfoundation.org/policies/nominatim/
- 窪地判定の考え方（標高DEMから水がたまる窪地を推定し、道路に
  重なる箇所を見る。5mDEMが適するという知見を含む）:
  https://qiita.com/koukita/items/956c2b94a66f8209c657
  （手法の考え方のみ参考。文章・画像は転載していない）
- 歩道の勾配の目安（5%以下、やむを得ない場合8%以下）は道路移動等
  円滑化基準、傾斜路1/12（約8.3%）以下はバリアフリー法施行令の
  傾斜路基準による。いずれも施設整備の基準であり、一般道の坂が
  車椅子で通れるかどうかの判定ではない。
"""

from __future__ import annotations

import http.client
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

from wrgd.depression import DepressionGrid, DepressionSpot

VALHALLA_BASE = "https://valhalla1.openstreetmap.de"
NOMINATIM_BASE = "https://nominatim.openstreetmap.org"
USER_AGENT = "wrgd (https://github.com/bonchan0171-ops/world-road-gradient-database)"
CLIENT_ID = "bonchan0171-ops.github.io"

DISCLAIMER = (
    "注意: これは平時に下調べするための補助の道具です。公式の"
    "ハザードマップやリアルタイムの通行情報の代わりにはならず、"
    "冠水・通行止め・橋の状態や安全を保証しません。窪地の表示は"
    "地形のみからの推定で、排水施設や人工物により実際と異なる"
    "場合があります。災害時は自治体等の公式情報を優先してください。"
)
ATTRIBUTION = (
    "ルート・地名: © OpenStreetMap contributors (ODbL) / "
    "Valhalla (FOSSGIS) / Nominatim"
)

# 車椅子/ベビーカー向けの勾配の目安（%）。根拠はモジュール冒頭参照。
GENTLE_GRADIENT_PCT = 5.0  # 歩道の勾配基準（5%以下）
STEEP_GRADIENT_PCT = 100.0 / 12.0  # 傾斜路基準1/12（約8.3%）

# 標高をサンプリングする間隔（m）と、一番急な坂を測る窓（m）。
SAMPLE_INTERVAL_M = 25.0
_STEEP_WINDOW_M = 100.0
# 従来の低い区間（標高プロファイル）の判定。窪地グリッドが
# 使えない場合のフォールバックとして残す: 前後この距離（m）の中で最も低く、周囲より
# この高さ（m）以上くぼんでいる地点を候補とする推定。
_LOW_WINDOW_M = 250.0
_LOW_DEPTH_M = 1.5
_LOW_MERGE_M = 200.0

# 公開サーバーのフェアユースとして、リクエスト間隔の下限（秒）。
_MIN_REQUEST_INTERVAL_SEC = 1.1

HttpPost = Callable[[str, dict], dict]
HttpGet = Callable[[str], object]


@dataclass(frozen=True)
class Place:
    """地名または座標で指定された地点。"""

    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class BridgeSpot:
    """ルート上の橋（OSMの bridge 属性がある区間をまとめたもの）。"""

    name: str | None
    lat: float
    lon: float
    distance_m: float  # 出発地からの距離
    length_m: float


# 従来の「低い区間」も同じ形で表す（depth_m の意味は判定方法で異なる）。
LowSpot = DepressionSpot


@dataclass(frozen=True)
class RouteCandidate:
    """ルーティングエンジンが返した歩行ルート候補1件。"""

    points: tuple[tuple[float, float], ...]  # (lat, lon)
    distance_m: float
    duration_sec: float
    shape: str = ""  # Valhallaのpolyline6（橋・階段の照合用）


@dataclass(frozen=True)
class RouteAssessment:
    """ルート候補の評価結果（橋・窪地・坂・階段）。"""

    candidate: RouteCandidate
    ascent_m: float
    descent_m: float
    steepest_gradient_pct: float  # 約100m窓の最大平均勾配（絶対値）
    steepest_distance_m: float  # 一番急な坂の開始地点（出発地から）
    gentle_share: float  # 勾配5%以下の距離割合
    steep_share: float  # 勾配約8.3%超の距離割合
    low_spots: tuple[DepressionSpot, ...]
    bridges: tuple[BridgeSpot, ...] | None  # Noneは照合できなかった
    steps_count: int | None  # 階段区間の数。Noneは照合できなかった
    # "depression"=面グリッドの窪地判定、"profile"=従来の低い区間。
    low_spot_source: str = "profile"
    sampled_points: tuple[tuple[float, float], ...] = field(default=())
    sampled_elevations: tuple[float, ...] = field(default=())


def parse_coordinates(text: str) -> Place | None:
    """「緯度,経度」形式なら Place を返し、地名なら None を返す。"""
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 2:
        return None
    try:
        lat, lon = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise ValueError(f"座標の範囲が不正です: {text}")
    return Place(name=text, lat=lat, lon=lon)


def decode_polyline6(encoded: str) -> list[tuple[float, float]]:
    """Valhallaのpolyline6形式を (lat, lon) の列へ復号する。"""
    points: list[tuple[float, float]] = []
    index = 0
    lat = lon = 0
    while index < len(encoded):
        for is_lon in (False, True):
            shift = 0
            value = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                value |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta = ~(value >> 1) if value & 1 else value >> 1
            if is_lon:
                lon += delta
            else:
                lat += delta
        points.append((lat / 1e6, lon / 1e6))
    return points


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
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


def cumulative_distances(points: list[tuple[float, float]]) -> list[float]:
    """各点の出発地からの累積距離（m）。"""
    cumulative = [0.0]
    for i in range(1, len(points)):
        cumulative.append(cumulative[-1] + haversine_m(points[i - 1], points[i]))
    return cumulative


def resample_points(
    points: list[tuple[float, float]], interval_m: float = SAMPLE_INTERVAL_M
) -> list[tuple[float, float]]:
    """ルートをほぼ一定間隔の点列に間引き・補間する（標高取得用）。"""
    if len(points) < 2:
        return list(points)
    cumulative = cumulative_distances(points)
    total = cumulative[-1]
    if total <= 0:
        return [points[0]]
    sampled: list[tuple[float, float]] = []
    segment = 0
    mark = 0.0
    while mark < total:
        while segment < len(points) - 2 and cumulative[segment + 1] < mark:
            segment += 1
        seg_len = cumulative[segment + 1] - cumulative[segment]
        ratio = (mark - cumulative[segment]) / seg_len if seg_len > 0 else 0.0
        lat = points[segment][0] + (points[segment + 1][0] - points[segment][0]) * ratio
        lon = points[segment][1] + (points[segment + 1][1] - points[segment][1]) * ratio
        sampled.append((lat, lon))
        mark += interval_m
    sampled.append(points[-1])
    return sampled


def build_route_payload(
    start: Place,
    goal: Place,
    mode: str,
    *,
    alternates: int = 2,
    exclude_polygons: list[list[list[float]]] | None = None,
) -> dict:
    """Valhalla /route へのリクエスト本文を作る。

    mode="wheelchair" では車椅子タイプ・坂回避・階段ペナルティ大、
    mode="evac" では通常の歩行者として代替ルートを求める。
    """
    if mode == "wheelchair":
        options: dict = {
            "type": "wheelchair",
            "use_hills": 0.0,
            "step_penalty": 600,
            "walking_speed": 3.5,
        }
    elif mode == "evac":
        options = {"type": "foot", "use_hills": 0.5}
    else:
        raise ValueError(f"不明なモードです: {mode}")
    payload: dict = {
        "locations": [
            {"lat": start.lat, "lon": start.lon},
            {"lat": goal.lat, "lon": goal.lon},
        ],
        "costing": "pedestrian",
        "costing_options": {"pedestrian": options},
        "alternates": alternates,
        "directions_type": "none",
        "units": "kilometers",
    }
    if exclude_polygons:
        payload["exclude_polygons"] = exclude_polygons
    return payload


def parse_route_response(data: dict) -> list[RouteCandidate]:
    """Valhalla /route の応答からルート候補を取り出す。"""
    trips = []
    if isinstance(data.get("trip"), dict):
        trips.append(data["trip"])
    for alternate in data.get("alternates") or []:
        if isinstance(alternate, dict) and isinstance(alternate.get("trip"), dict):
            trips.append(alternate["trip"])
    candidates: list[RouteCandidate] = []
    for trip in trips:
        legs = trip.get("legs") or []
        if not legs:
            continue
        shape = legs[0].get("shape") or ""
        points = decode_polyline6(shape) if shape else []
        if len(points) < 2:
            continue
        summary = trip.get("summary") or {}
        candidates.append(
            RouteCandidate(
                points=tuple(points),
                distance_m=float(summary.get("length", 0.0)) * 1000.0,
                duration_sec=float(summary.get("time", 0.0)),
                shape=shape,
            )
        )
    if not candidates:
        raise RuntimeError("ルートが見つかりませんでした。地点を確認してください。")
    return candidates


def parse_trace_response(
    data: dict, points: list[tuple[float, float]]
) -> tuple[list[BridgeSpot], int]:
    """Valhalla /trace_attributes の応答から橋と階段を取り出す。

    連続する橋区間は1つの橋にまとめ、名前（OSMの names 先頭）と
    出発地からの距離を付ける。階段は use="steps" の区間数を数える。
    """
    cumulative = cumulative_distances(points)
    bridges: list[BridgeSpot] = []
    steps = 0
    current: dict | None = None

    def flush() -> None:
        if current is None:
            return
        index = min(current["begin"], len(points) - 1)
        bridges.append(
            BridgeSpot(
                name=current["name"],
                lat=points[index][0],
                lon=points[index][1],
                distance_m=cumulative[index],
                length_m=current["length_m"],
            )
        )

    for edge in data.get("edges") or []:
        if edge.get("use") == "steps":
            steps += 1
        if edge.get("bridge"):
            names = edge.get("names") or []
            length_m = float(edge.get("length", 0.0)) * 1000.0
            if current is None:
                current = {
                    "name": names[0] if names else None,
                    "begin": int(edge.get("begin_shape_index", 0)),
                    "length_m": length_m,
                }
            else:
                current["length_m"] += length_m
                if current["name"] is None and names:
                    current["name"] = names[0]
        else:
            flush()
            current = None
    flush()
    return bridges, steps


def _smooth(values: list[float], half_window: int = 2) -> list[float]:
    """移動平均で標高の細かいノイズを均す。"""
    smoothed = []
    for i in range(len(values)):
        window = values[max(0, i - half_window) : i + half_window + 1]
        smoothed.append(sum(window) / len(window))
    return smoothed


def find_low_spots(
    points: list[tuple[float, float]],
    cumulative: list[float],
    elevations: list[float],
) -> list[DepressionSpot]:
    """前後250mの中で最も低く、周囲よりくぼんだ地点を推定する。

    従来の線上の判定。窪地グリッドが使えない場合のフォールバック。
    冠水そのものの判定ではなく、「周りより低い場所」の目安。
    近い候補（200m以内）は最も低いものだけ残す。
    """
    candidates: list[DepressionSpot] = []
    for i, elevation in enumerate(elevations):
        left = [
            elevations[j]
            for j in range(len(elevations))
            if 0 < cumulative[i] - cumulative[j] <= _LOW_WINDOW_M
        ]
        right = [
            elevations[j]
            for j in range(len(elevations))
            if 0 < cumulative[j] - cumulative[i] <= _LOW_WINDOW_M
        ]
        if not left or not right:
            continue
        if elevation > min(left) or elevation > min(right):
            continue
        depth = min(max(left), max(right)) - elevation
        if depth < _LOW_DEPTH_M:
            continue
        candidates.append(
            DepressionSpot(
                lat=points[i][0],
                lon=points[i][1],
                distance_m=cumulative[i],
                elevation_m=elevation,
                depth_m=depth,
            )
        )
    merged: list[DepressionSpot] = []
    for spot in candidates:
        if merged and spot.distance_m - merged[-1].distance_m <= _LOW_MERGE_M:
            if spot.elevation_m < merged[-1].elevation_m:
                merged[-1] = spot
        else:
            merged.append(spot)
    return merged


def analyze_route(
    candidate: RouteCandidate,
    sampled_points: list[tuple[float, float]],
    elevations: list[float],
    bridges: list[BridgeSpot] | None,
    steps_count: int | None,
    depression_grid: DepressionGrid | None = None,
) -> RouteAssessment:
    """サンプリング済み標高から坂・窪地などを評価する。

    depression_grid を渡すと面グリッドの窪地判定を使い、渡さない
    場合は従来の標高プロファイルによる低い区間判定にフォールバック
    する。
    """
    if len(sampled_points) != len(elevations) or len(elevations) < 2:
        raise ValueError("標高データが不足しています。")
    if any(not math.isfinite(e) for e in elevations):
        raise ValueError("標高に欠損があります（日本国内のルートか確認してください）。")
    cumulative = cumulative_distances(sampled_points)
    smoothed = _smooth(elevations)
    ascent = descent = 0.0
    gentle_distance = steep_distance = 0.0
    total = cumulative[-1]
    for i in range(1, len(smoothed)):
        diff = smoothed[i] - smoothed[i - 1]
        if diff > 0:
            ascent += diff
        else:
            descent -= diff
        segment = cumulative[i] - cumulative[i - 1]
        gradient = abs(diff) / segment * 100.0 if segment > 0 else 0.0
        if gradient <= GENTLE_GRADIENT_PCT:
            gentle_distance += segment
        if gradient > STEEP_GRADIENT_PCT:
            steep_distance += segment
    steepest = 0.0
    steepest_at = 0.0
    for i in range(len(smoothed)):
        for j in range(i + 1, len(smoothed)):
            distance = cumulative[j] - cumulative[i]
            if distance < _STEEP_WINDOW_M / 2:
                continue
            gradient = abs(smoothed[j] - smoothed[i]) / distance * 100.0
            if gradient > steepest:
                steepest = gradient
                steepest_at = cumulative[i]
            if distance > _STEEP_WINDOW_M:
                break
    return RouteAssessment(
        candidate=candidate,
        ascent_m=ascent,
        descent_m=descent,
        steepest_gradient_pct=steepest,
        steepest_distance_m=steepest_at,
        gentle_share=gentle_distance / total if total > 0 else 0.0,
        steep_share=steep_distance / total if total > 0 else 0.0,
        low_spots=tuple(
            depression_grid.spots_for_route(sampled_points, cumulative)
            if depression_grid is not None
            else find_low_spots(sampled_points, cumulative, smoothed)
        ),
        low_spot_source="depression" if depression_grid is not None else "profile",
        bridges=tuple(bridges) if bridges is not None else None,
        steps_count=steps_count,
        sampled_points=tuple(sampled_points),
        sampled_elevations=tuple(elevations),
    )


def rank_assessments(
    assessments: list[RouteAssessment], mode: str
) -> list[RouteAssessment]:
    """モードに応じて候補を並べ替える（おすすめ順）。

    evac: 橋の少なさ → 窪地（低い区間）の少なさ → 所要時間。
    wheelchair: 急な区間の少なさ → 階段の少なさ → 一番急な坂 → 時間。
    橋・階段が照合できなかった候補は不明として後ろに置く。
    """
    if mode == "wheelchair":
        return sorted(
            assessments,
            key=lambda a: (
                a.steep_share,
                a.steps_count if a.steps_count is not None else 9999,
                a.steepest_gradient_pct,
                a.candidate.duration_sec,
            ),
        )
    return sorted(
        assessments,
        key=lambda a: (
            len(a.bridges) if a.bridges is not None else 9999,
            len(a.low_spots),
            a.candidate.duration_sec,
        ),
    )


def spot_exclude_polygons(
    spots: list[BridgeSpot] | list[DepressionSpot], *, half_m: float = 25.0
) -> list[list[list[float]]]:
    """地点を避けるための小さな除外ポリゴン（1辺は half_m の2倍）を作る。"""
    polygons: list[list[list[float]]] = []
    for spot in spots:
        d_lat = half_m / 111320.0
        d_lon = half_m / (111320.0 * max(0.1, math.cos(math.radians(spot.lat))))
        polygons.append(
            [
                [spot.lon - d_lon, spot.lat - d_lat],
                [spot.lon + d_lon, spot.lat - d_lat],
                [spot.lon + d_lon, spot.lat + d_lat],
                [spot.lon - d_lon, spot.lat + d_lat],
                [spot.lon - d_lon, spot.lat - d_lat],
            ]
        )
    return polygons


def bridge_exclude_polygons(bridges: list[BridgeSpot]) -> list[list[list[float]]]:
    """橋の地点を避けるための小さな除外ポリゴン（約50m四方）を作る。"""
    return spot_exclude_polygons(bridges, half_m=25.0)


def depression_exclude_polygons(
    spots: list[DepressionSpot],
) -> list[list[list[float]]]:
    """窪地の地点を避けるための除外ポリゴン（約100m四方）を作る。

    窪地は面で広がるため、橋より大きめに除外する。
    """
    return spot_exclude_polygons(spots, half_m=50.0)


def _default_post(url: str, payload: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "X-Client-Id": CLIENT_ID,
            "Accept-Encoding": "identity",
            "Connection": "close",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return cast(dict, json.loads(response.read().decode("utf-8")))


def _default_get(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


class RouteCheckClient:
    """公開サーバーへの節度あるアクセス（間隔を空ける）を担う。"""

    def __init__(
        self,
        *,
        post: HttpPost | None = None,
        get: HttpGet | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._post = post or _default_post
        self._get = get or _default_get
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None

    def _throttle(self) -> None:
        now = self._clock()
        if self._last_request_at is not None:
            wait = _MIN_REQUEST_INTERVAL_SEC - (now - self._last_request_at)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_request_at = now

    def _post_with_retry(self, url: str, payload: dict) -> dict:
        """公開サーバーの一時的な切断に備え、間隔を空けて1回だけ再試行する。"""
        self._throttle()
        try:
            return self._post(url, payload)
        except (
            urllib.error.URLError,
            OSError,
            ValueError,
            http.client.HTTPException,
        ):
            self._sleep(2.0)
            self._throttle()
            return self._post(url, payload)

    def geocode(self, query: str, near: Place | None = None) -> Place:
        """地名を座標へ変換する（Nominatim、日本国内を優先）。

        ``near`` を渡すとその周辺の候補を優先する（同名の駅などが
        遠方のものに化けるのを防ぐため）。
        """
        query_params: dict[str, object] = {
            "q": query,
            "format": "jsonv2",
            "limit": 5 if near is not None else 1,
            "countrycodes": "jp",
        }
        if near is not None:
            span = 0.5
            query_params["viewbox"] = (
                f"{near.lon - span},{near.lat + span},"
                f"{near.lon + span},{near.lat - span}"
            )
            query_params["bounded"] = 0
        params = urllib.parse.urlencode(query_params)
        self._throttle()
        try:
            data = self._get(f"{NOMINATIM_BASE}/search?{params}")
        except (
            urllib.error.URLError,
            OSError,
            ValueError,
            http.client.HTTPException,
        ) as error:
            raise RuntimeError(f"地名検索に失敗しました: {query}（{error}）") from error
        if not isinstance(data, list) or not data:
            raise RuntimeError(
                f"地名が見つかりませんでした: {query}"
                "（「緯度,経度」でも指定できます）"
            )
        chosen = data[0]
        if near is not None:
            # 同名の駅などが遠方にある場合に備え、出発地に最も近い候補を選ぶ。
            chosen = min(
                data,
                key=lambda item: haversine_m(
                    (near.lat, near.lon),
                    (float(item["lat"]), float(item["lon"])),
                ),
            )
        return Place(
            name=str(chosen.get("display_name") or query),
            lat=float(chosen["lat"]),
            lon=float(chosen["lon"]),
        )

    def resolve_place(self, text: str, near: Place | None = None) -> Place:
        """「緯度,経度」または地名を Place にする。"""
        place = parse_coordinates(text)
        return place if place is not None else self.geocode(text, near=near)

    def fetch_routes(
        self,
        start: Place,
        goal: Place,
        mode: str,
        *,
        exclude_polygons: list[list[list[float]]] | None = None,
    ) -> list[RouteCandidate]:
        """Valhallaから歩行ルート候補を取得する。"""
        payload = build_route_payload(
            start, goal, mode, exclude_polygons=exclude_polygons
        )
        try:
            data = self._post_with_retry(f"{VALHALLA_BASE}/route", payload)
        except (
            urllib.error.URLError,
            OSError,
            ValueError,
            http.client.HTTPException,
        ) as error:
            raise RuntimeError(
                "ルート取得に失敗しました（公開サーバーの混雑や"
                f"地点の問題が考えられます）: {error}"
            ) from error
        return parse_route_response(data)

    def fetch_bridges_and_steps(
        self, candidate: RouteCandidate
    ) -> tuple[list[BridgeSpot], int] | None:
        """橋・階段を照合する。失敗したら None（不明として扱う）。"""
        if not candidate.shape:
            return None
        payload = {
            "encoded_polyline": candidate.shape,
            "costing": "pedestrian",
            "shape_format": "polyline6",
            "filters": {
                "attributes": [
                    "edge.bridge",
                    "edge.use",
                    "edge.names",
                    "edge.length",
                    "edge.begin_shape_index",
                    "edge.end_shape_index",
                ],
                "action": "include",
            },
        }
        try:
            data = self._post_with_retry(f"{VALHALLA_BASE}/trace_attributes", payload)
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            return None
        return parse_trace_response(data, list(candidate.points))
