"""SNS等に貼れるシェアカード画像（SVG）の生成。

解析結果を1枚のカードにまとめ、達成感のある形で共有できるようにする。
主役は斜め上から見た鳥瞰図で、ルートを標高で持ち上げたリボンの壁として
描くため、コーナーのクネクネと高低差が1枚で分かる。線・壁の色は勾配
（坂のキツさ）で色分けする。投影は斜投影（奥行き方向を圧縮し、高さを
強調する疑似3D）で、高さの強調倍率はカードに明記する。
ブラウザ版ビューア（docs/viewer/index.html）のCanvas生成PNGと
同じ要素・同じ言い回し・同じ投影を使う。地図タイルは含めない。
"""

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

from wrgd.analysis.climbing import analyze_climbing
from wrgd.analysis.climbs import detect_climbs
from wrgd.analysis.corners import analyze_corners
from wrgd.analysis.hike import analyze_hike
from wrgd.analysis.orienteering import analyze_orienteering, format_pace
from wrgd.analysis.run import analyze_run, analyze_trail
from wrgd.analysis.ski import analyze_ski
from wrgd.models.climb import Climb
from wrgd.models.corner import CornerSummary
from wrgd.models.orienteering import OrienteeringSummary
from wrgd.road.segment import RoadSegment
from wrgd.tour_climbs import compare_climb

CARD_WIDTH = 1200
CARD_HEIGHT = 630
VIEWER_URL = "https://bonchan0171-ops.github.io/world-road-gradient-database/viewer/"

# カードの配色。ビューアの勾配色（緑→黄→橙→赤）と合わせる。
_BG = "#10222e"
_PANEL = "#1a3444"
_TEXT = "#ffffff"
_SUBTEXT = "#b8cdd8"
_ACCENT = "#ffb454"

# 鳥瞰図パネルの配置（横いっぱいの1パネル）。
_PANEL_RECT = (40.0, 160.0, 1120.0, 252.0)  # x, y, 幅, 高さ
# 奥行き方向の圧縮率（斜投影の傾き）。小さいほど真上からに近づく。
_DEPTH_SQUASH = 0.45
# 高さの強調倍率の上限（平坦なルートで壁が暴れないようにする）。
_MAX_EXAGGERATION = 12.0

# 線の色の凡例（勾配の絶対値による色分けと対応）。
_LEGEND = (
    ("#2ca02c", "ゆるやか"),
    ("#e6c200", "そこそこ"),
    ("#ff7f0e", "きつい"),
    ("#d62728", "とてもきつい"),
)


def _gradient_color(gradient: float) -> str:
    """勾配（%）をビューアと同じ色分けで返す。"""
    steepness = abs(gradient)
    if steepness < 3:
        return "#2ca02c"
    if steepness < 6:
        return "#e6c200"
    if steepness < 9:
        return "#ff7f0e"
    return "#d62728"


def _best_climb(segment: RoadSegment) -> Climb | None:
    """一番格の高い峠（カテゴリ付き）を返す。なければ None。"""
    climbs = [c for c in detect_climbs(segment) if c.category != "uncategorized"]
    if not climbs:
        return None
    return max(climbs, key=lambda climb: climb.score)


def _climb_badge(segment: RoadSegment) -> str | None:
    """一番格の高い峠のツール比較バッジ文言を返す。なければ None。

    例: 「アルプ・デュエズの約50%スケール！」。比較は目安で、
    有名峠の数値は公開情報に基づく概略値である。
    """
    best = _best_climb(segment)
    if best is None:
        return None
    return str(compare_climb(best).badge)


def _text_width_units(text: str) -> float:
    """文字幅の概算（全角=1、半角=0.55）を返す。"""
    return sum(1.0 if ord(char) > 0xFF else 0.55 for char in text)


def _badge_font_size(badge: str) -> int:
    """バッジ文言がピル（幅340px）に収まる文字サイズを返す。

    長い峠名（例: 「クロワ・ド・フェールの約33%スケール！」）でも
    左右が欠けないよう、概算幅から逆算する。左右の余白として
    24px分を引いた316px以内に収める。
    """
    units = _text_width_units(badge) or 1.0
    return max(14, min(32, int(316 / units)))


def _climb_category_label(segment: RoadSegment) -> str | None:
    """一番格の高い峠のカテゴリ表記（例: HC級）を返す。なければ None。"""
    best = _best_climb(segment)
    if best is None:
        return None
    return "HC級" if best.category == "HC" else f"{best.category}級"


class _BirdProjection:
    """緯度経度＋標高を鳥瞰図パネル内の座標へ投影する斜投影。

    ルートの主方向（主成分）を横軸に回転させ、奥行き方向を圧縮し、
    標高で持ち上げる。南北に長いルートでも東西に長いルートでも、
    絵がパネル内に収まるよう自動で回転・拡大縮小する。
    """

    def __init__(
        self,
        coordinates: list[tuple[float, float]],
        elevations: list[float],
    ) -> None:
        panel_x, panel_y, panel_w, panel_h = _PANEL_RECT
        # タイトルと凡例の分だけ内側に余白を取る。
        self._left = panel_x + 36
        self._top = panel_y + 52
        self._width = panel_w - 72
        self._height = panel_h - 68
        mean_lat = sum(lat for lat, _ in coordinates) / len(coordinates)
        mean_lon = sum(lon for _, lon in coordinates) / len(coordinates)
        lon_meters = 111_320.0 * math.cos(math.radians(mean_lat))
        # 重心を原点とする東西・南北のメートル座標。
        east = [(lon - mean_lon) * lon_meters for _, lon in coordinates]
        north = [(lat - mean_lat) * 111_320.0 for lat, _ in coordinates]
        self._mean_lat = mean_lat
        self._mean_lon = mean_lon
        self._lon_meters = lon_meters
        # 主成分方向を横軸（u）、直交方向を奥行き（v）にする。
        count = len(coordinates)
        cov_xx = sum(x * x for x in east) / count
        cov_yy = sum(y * y for y in north) / count
        cov_xy = sum(x * y for x, y in zip(east, north)) / count
        angle = 0.5 * math.atan2(2 * cov_xy, cov_xx - cov_yy)
        self._cos = math.cos(angle)
        self._sin = math.sin(angle)
        us = [x * self._cos + y * self._sin for x, y in zip(east, north)]
        vs = [-x * self._sin + y * self._cos for x, y in zip(east, north)]
        # スタートが左、ゴールが右に来る向きにそろえる。
        if us[0] > us[-1]:
            self._cos, self._sin = -self._cos, -self._sin
            us = [-u for u in us]
            vs = [-v for v in vs]
        self._min_elevation = min(elevations)
        span_u = (max(us) - min(us)) or 1.0
        span_v = max(vs) - min(vs)
        span_z = max(elevations) - self._min_elevation
        # 高さの強調倍率: 鳥瞰図の縦横比がパネルに合うよう決める。
        target_height = span_u * self._height / self._width
        if span_z > 0:
            exaggeration = (target_height - _DEPTH_SQUASH * span_v) / span_z
        else:
            exaggeration = 1.0
        self.exaggeration = min(max(exaggeration, 1.0), _MAX_EXAGGERATION)
        # 地面（最低標高）と持ち上げた軌跡の両方が収まるよう合わせる。
        raw = [
            self._raw(u, v, elevation) for u, v, elevation in zip(us, vs, elevations)
        ]
        ground = [self._raw(u, v, self._min_elevation) for u, v in zip(us, vs)]
        xs = [x for x, _ in raw + ground]
        ys = [y for _, y in raw + ground]
        span_x = (max(xs) - min(xs)) or 1.0
        span_y = (max(ys) - min(ys)) or 1.0
        self._scale = min(self._width / span_x, self._height / span_y)
        self._offset_x = self._left + (self._width - span_x * self._scale) / 2
        self._offset_y = self._top + (self._height - span_y * self._scale) / 2
        self._min_x = min(xs)
        self._min_y = min(ys)
        self._us = us
        self._vs = vs

    def _raw(self, u: float, v: float, elevation: float) -> tuple[float, float]:
        """回転後の座標を斜投影の生座標（メートル換算）にする。"""
        height = (elevation - self._min_elevation) * self.exaggeration
        return u, -_DEPTH_SQUASH * v - height

    def _to_panel(self, raw: tuple[float, float]) -> tuple[float, float]:
        return (
            self._offset_x + (raw[0] - self._min_x) * self._scale,
            self._offset_y + (raw[1] - self._min_y) * self._scale,
        )

    def point(self, index: int, elevation: float) -> tuple[float, float]:
        """ルート上の点（持ち上げた位置）のパネル内座標を返す。"""
        return self._to_panel(self._raw(self._us[index], self._vs[index], elevation))

    def ground_point(self, index: int) -> tuple[float, float]:
        """ルート上の点の真下（地面）のパネル内座標を返す。"""
        return self.point(index, self._min_elevation)

    def depth(self, index: int) -> float:
        """奥行き（大きいほど奥）。描画順の決定に使う。"""
        return self._vs[index]

    def locate(
        self, latitude: float, longitude: float, elevation: float
    ) -> tuple[float, float]:
        """任意の緯度経度＋標高のパネル内座標を返す（コーナー表示用）。"""
        east = (longitude - self._mean_lon) * self._lon_meters
        north = (latitude - self._mean_lat) * 111_320.0
        u = east * self._cos + north * self._sin
        v = -east * self._sin + north * self._cos
        return self._to_panel(self._raw(u, v, elevation))

    def north_arrow(self) -> tuple[float, float]:
        """北方向の画面上の単位ベクトルを返す。"""
        # 北（東西0・南北1）を回転＋斜投影した向き。
        dx = self._sin
        dy = -_DEPTH_SQUASH * self._cos
        length = math.hypot(dx, dy) or 1.0
        return dx / length, dy / length


_MARKER_FONT_SIZE = 24.0


def _marker_label_positions(
    markers: list[tuple[float, float, str]],
) -> list[tuple[float, float]]:
    """マーカーラベルの左端xとベースラインyを決める。

    点（マーカー）と文字はできるだけ近くに置く。文字同士の重なりと
    パネル外へのはみ出しは避けるが、点と文字の重なりは許容する
    （地形図カードと同じ方針）。
    """
    panel_x, panel_y, panel_w, panel_h = _PANEL_RECT
    font_size = _MARKER_FONT_SIZE
    placed: list[tuple[float, float, float, float]] = []
    positions: list[tuple[float, float]] = []
    for x, y, label in markers:
        label_width = _text_width_units(label) * font_size
        candidates = (
            # 点のすぐ脇（右上・右下・左上・左下・真上・真下）。
            (x + 14, y - 4),
            (x + 14, y + 28),
            (x - 14 - label_width, y - 4),
            (x - 14 - label_width, y + 28),
            (x - label_width / 2, y - 16),
            (x - label_width / 2, y + 36),
            # 文字同士が重なるときの逃がし先（少し離れる）。
            (x + 18, y - 36),
            (x + 18, y + 56),
            (x - 18 - label_width, y - 36),
            (x - 18 - label_width, y + 56),
            (x - label_width / 2, y - 44),
            (x - label_width / 2, y + 64),
        )

        def overlap_area(candidate: tuple[float, float]) -> float:
            left, baseline = candidate
            box = (left, baseline - font_size, left + label_width, baseline + 6)
            area = 0.0
            # パネル外にはみ出す分を重なりとして数える。
            area += max(0.0, panel_x + 4 - box[0]) * font_size
            area += max(0.0, box[2] - (panel_x + panel_w - 4)) * font_size
            area += max(0.0, panel_y + 4 - box[1]) * label_width
            area += max(0.0, box[3] - (panel_y + panel_h - 4)) * label_width
            # 文字同士の重なりだけを数える。点と文字の重なりは許容する。
            for other in placed:
                overlap_x = min(box[2], other[2]) - max(box[0], other[0])
                overlap_y = min(box[3], other[3]) - max(box[1], other[1])
                if overlap_x > 0 and overlap_y > 0:
                    area += overlap_x * overlap_y
            return area

        # 重なりが最小の候補のうち、点に一番近い（候補順が早い）ものを選ぶ。
        chosen = min(
            enumerate(candidates), key=lambda item: (overlap_area(item[1]), item[0])
        )[1]
        placed.append(
            (chosen[0], chosen[1] - font_size, chosen[0] + label_width, chosen[1] + 6)
        )
        positions.append(chosen)
    return positions


def _marker(
    x: float, y: float, label: str, fill: str, label_pos: tuple[float, float]
) -> str:
    """鳥瞰図上の地点マーカー（丸＋ラベル）を返す。"""
    label_x, label_y = label_pos
    # ラベルは縁取り用と本文用の2回描きで、線の上でも読めるようにする。
    label_attrs = (
        f'class="marker-label" x="{label_x:.1f}" y="{label_y:.1f}" '
        f'font-size="{_MARKER_FONT_SIZE:.0f}" font-weight="bold"'
    )
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="{fill}" '
        f'stroke="{_TEXT}" stroke-width="3"/>'
        f'<text {label_attrs} fill="none" stroke="{_BG}" '
        f'stroke-width="5" stroke-linejoin="round">{escape(label)}</text>'
        f'<text {label_attrs} fill="{_TEXT}">{escape(label)}</text>'
    )


def _nearest_elevation(
    segment: RoadSegment, latitude: float, longitude: float
) -> float:
    """緯度経度に一番近いルート点の標高を返す。"""
    index = min(
        range(len(segment.coordinates)),
        key=lambda i: (segment.coordinates[i][0] - latitude) ** 2
        + (segment.coordinates[i][1] - longitude) ** 2,
    )
    return float(segment.elevations[index])


def _bird_view(
    segment: RoadSegment,
    corners: CornerSummary,
    mode: str = "road",
    summit_reached: bool = False,
) -> tuple[str, float]:
    """鳥瞰図のSVG断片と高さの強調倍率を返す。"""
    panel_x, panel_y, panel_w, panel_h = _PANEL_RECT
    projection = _BirdProjection(segment.coordinates, segment.elevations)
    elevations = segment.elevations
    # 点が多い記録でもSVGが膨らまないよう間引く（色は区間開始点の勾配）。
    stride = max(1, math.ceil(len(elevations) / 1500))
    indexes = list(range(0, len(elevations), stride))
    if indexes[-1] != len(elevations) - 1:
        indexes.append(len(elevations) - 1)
    top = {i: projection.point(i, elevations[i]) for i in indexes}
    ground = {i: projection.ground_point(i) for i in indexes}

    panel_title = (
        "斜め上から見た山の形"
        if mode in ("hike", "ski", "snowboard", "trail")
        else "斜め上から見た道の形"
    )
    parts = [
        f'<rect x="{panel_x:.0f}" y="{panel_y:.0f}" width="{panel_w:.0f}" '
        f'height="{panel_h:.0f}" rx="16" fill="{_PANEL}"/>',
        f'<text x="{panel_x + 24:.0f}" y="{panel_y + 36:.0f}" '
        f'font-size="24" fill="{_SUBTEXT}">{panel_title}</text>',
    ]
    # 北向きの矢印（回転後の向きに合わせる）。
    north_dx, north_dy = projection.north_arrow()
    arrow_x, arrow_y = panel_x + panel_w - 64, panel_y + 40
    parts.append(
        f'<line class="north-arrow" x1="{arrow_x:.0f}" y1="{arrow_y:.0f}" '
        f'x2="{arrow_x + north_dx * 26:.1f}" y2="{arrow_y + north_dy * 26:.1f}" '
        f'stroke="{_SUBTEXT}" stroke-width="3" stroke-linecap="round"/>'
        f'<text x="{arrow_x + north_dx * 38:.1f}" '
        f'y="{arrow_y + north_dy * 38 + 7:.1f}" font-size="22" '
        f'text-anchor="middle" fill="{_SUBTEXT}">N</text>'
    )
    # 地面への足跡（真下の軌跡）を薄く描く。
    for start, end in zip(indexes, indexes[1:]):
        x1, y1 = ground[start]
        x2, y2 = ground[end]
        parts.append(
            f'<line class="bird-ground" x1="{x1:.1f}" y1="{y1:.1f}" '
            f'x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="rgba(255,255,255,0.22)" stroke-width="4" '
            f'stroke-linecap="round"/>'
        )
    # 奥の区間から手前へ描く（画家のアルゴリズム）。
    segments = sorted(
        zip(indexes, indexes[1:]),
        key=lambda pair: -(projection.depth(pair[0]) + projection.depth(pair[1])),
    )
    for start, end in segments:
        tx1, ty1 = top[start]
        tx2, ty2 = top[end]
        gx1, gy1 = ground[start]
        gx2, gy2 = ground[end]
        color = _gradient_color(segment.gradients[start])
        # 標高で持ち上げた壁（半透明）と、その上端の勾配色の線。
        parts.append(
            f'<polygon class="bird-wall" points="'
            f"{tx1:.1f},{ty1:.1f} {tx2:.1f},{ty2:.1f} "
            f'{gx2:.1f},{gy2:.1f} {gx1:.1f},{gy1:.1f}" '
            f'fill="{color}" fill-opacity="0.35"/>'
        )
        parts.append(
            f'<line class="bird-casing" x1="{tx1:.1f}" y1="{ty1:.1f}" '
            f'x2="{tx2:.1f}" y2="{ty2:.1f}" '
            f'stroke="rgba(255,255,255,0.18)" stroke-width="11" '
            f'stroke-linecap="round"/>'
        )
        parts.append(
            f'<line class="bird-segment" x1="{tx1:.1f}" y1="{ty1:.1f}" '
            f'x2="{tx2:.1f}" y2="{ty2:.1f}" stroke="{color}" '
            f'stroke-width="6" stroke-linecap="round"/>'
        )
    # 急カーブ・ヘアピンの場所にリングを付ける（ビューアの地図と同じ色）。
    for corner in (
        corners.corners
        if mode
        not in (
            "hike",
            "ski",
            "snowboard",
            "run",
            "trail",
            "orienteering",
            "climbing",
        )
        else []
    ):
        if corner.category not in ("sharp", "hairpin"):
            continue
        elevation = _nearest_elevation(segment, corner.latitude, corner.longitude)
        x, y = projection.locate(corner.latitude, corner.longitude, elevation)
        color = "#d62728" if corner.category == "hairpin" else "#ff7f0e"
        radius = 9 if corner.category == "hairpin" else 7
        parts.append(
            f'<circle class="corner-marker" cx="{x:.1f}" cy="{y:.1f}" '
            f'r="{radius}" fill="none" stroke="{color}" stroke-width="3"/>'
        )
    highest_index = max(range(len(elevations)), key=lambda i: elevations[i])
    # スタート・ゴール・一番高い所のマーカー。同じ地点に重なるもの
    # （ゴール＝一番高い所、周回コースのスタート＝ゴールなど）は
    # ラベルを1つにまとめ、文字同士が重ならないようにする。
    entries = (
        (0, "スタート", "#2ca02c"),
        (len(elevations) - 1, "ゴール", "#ffffff"),
        (
            highest_index,
            f"{"山頂" if summit_reached else "一番高い所"} "
            f"{elevations[highest_index]:.0f} m",
            _ACCENT,
        ),
    )
    # (代表点のindex, 投影座標, ラベル一覧, 色) のグループ。
    merged: list[tuple[int, tuple[float, float], list[str], str]] = []
    for index, label, fill in entries:
        x, y = projection.point(index, elevations[index])
        for group_index, (rep_index, (gx, gy), labels, group_fill) in enumerate(merged):
            # 同じ点か、投影上でほぼ重なる点は1つのマーカーにまとめる。
            if rep_index == index or math.hypot(x - gx, y - gy) < 24:
                labels.append(label)
                merged[group_index] = (rep_index, (gx, gy), labels, group_fill)
                break
        else:
            merged.append((index, (x, y), [label], fill))
    markers = [(x, y, "・".join(labels)) for _, (x, y), labels, _ in merged]
    label_positions = _marker_label_positions(markers)
    for (index, (x, y), _labels, fill), (_mx, _my, label), label_pos in zip(
        merged, markers, label_positions
    ):
        gx, gy = projection.ground_point(index)
        parts.append(
            f'<line class="bird-drop" x1="{x:.1f}" y1="{y:.1f}" '
            f'x2="{gx:.1f}" y2="{gy:.1f}" '
            f'stroke="rgba(255,255,255,0.45)" stroke-width="2" '
            f'stroke-dasharray="4 4"/>'
        )
        parts.append(_marker(x, y, label, fill, label_pos))
    return "\n".join(parts), projection.exaggeration


def _legend_row(exaggeration: float) -> str:
    """線の色の凡例と高さの強調の注記（パネル下の1行）を返す。"""
    parts = [
        f'<text x="60" y="442" font-size="23" fill="{_SUBTEXT}">'
        "線の色＝坂のキツさ</text>"
    ]
    for index, (color, label) in enumerate(_LEGEND):
        x = 290 + index * 150
        parts.append(
            f'<line class="legend-swatch" x1="{x:.0f}" y1="434" '
            f'x2="{x + 34:.0f}" y2="434" stroke="{color}" '
            f'stroke-width="7" stroke-linecap="round"/>'
            f'<text x="{x + 44:.0f}" y="442" font-size="22" '
            f'fill="{_TEXT}">{escape(label)}</text>'
        )
    if exaggeration >= 1.5:
        parts.append(
            f'<text x="1140" y="442" font-size="20" text-anchor="end" '
            f'fill="{_SUBTEXT}">高さは約{exaggeration:.0f}倍に強調</text>'
        )
    return "\n".join(parts)


def _stat_box(x: float, label: str, value: str) -> str:
    """数値1件分の表示（ラベル＋大きな数字）を返す。"""
    # 長い値（例: 約2.5時間）は隣の枠にはみ出さないよう小さくする。
    width_units = sum(1.0 if ord(char) > 0xFF else 0.55 for char in value)
    font_size = 46 if width_units <= 3.8 else 36
    return (
        f'<text x="{x:.0f}" y="494" font-size="23" fill="{_SUBTEXT}">'
        f"{escape(label)}</text>"
        f'<text x="{x:.0f}" y="544" font-size="{font_size}" font-weight="bold" '
        f'fill="{_TEXT}">{escape(value)}</text>'
    )


def build_share_card_svg(
    segment: RoadSegment,
    title: str,
    mode: str = "road",
    orienteering: OrienteeringSummary | None = None,
) -> str:
    """解析結果のシェアカード（1200×630 SVG文字列）を生成する。

    Args:
        segment: 解析済みのルート。
        title: カードに載せるルート名（ファイル名など）。
        mode: "road"（峠とコーナー）、"hike"（山の記録）、
            "ski"/"snowboard"（滑走の記録）、"run"（坂道トレーニング）、
            "trail"（トレイルラン）、"orienteering"（オリエンテーリング）、
            "climbing"（クライミング）。
        orienteering: オリエンテーリングの集計（コントロール・時刻つき）。
            mode が "orienteering" で渡されなければ全体集計のみで作る。
            カードには地名・座標・地図は入れない（場所を伏せる）。

    Returns:
        SVG文字列。鳥瞰図（標高で持ち上げた勾配色のリボン、地面への
        足跡、スタート・ゴール・一番高い所のマーカー、急カーブ・
        ヘアピンのリング、北向きの矢印）、線の色の凡例と高さの強調の
        注記、距離・登った高さ・一番高い所・坂のキツさ（最大勾配）・
        コーナー数・ヘアピン数、峠の格付けバッジ（あれば）、WRGD名と
        ビューアURLを含む。
    """
    if segment.point_count() < 2:
        raise ValueError("share card needs at least 2 points.")
    statistics = segment.statistics()
    corners = analyze_corners(segment.coordinates)
    hike = analyze_hike(segment) if mode == "hike" else None
    ski = analyze_ski(segment) if mode in ("ski", "snowboard") else None
    run = analyze_run(segment) if mode == "run" else None
    trail = analyze_trail(segment) if mode == "trail" else None
    climbing = analyze_climbing(segment) if mode == "climbing" else None
    if mode == "orienteering" and orienteering is None:
        orienteering = analyze_orienteering(segment)
    badge: str | None
    if climbing is not None:
        badge = (
            f"高さ{climbing.wall.height_m:.0f}mの壁！"
            if climbing.wall is not None
            else f"アプローチ{climbing.approach_distance_m / 1000:.1f}km！"
        )
        wall_angle = (
            f"約{climbing.wall.angle_deg:.0f} 度"
            if climbing.wall is not None
            else "なし"
        )
        wall_category = climbing.wall.category if climbing.wall is not None else "なし"
        steepest = (
            f"平均{climbing.approach_steepest.average_gradient_pct:.0f} %"
            if climbing.approach_steepest is not None
            else "なし"
        )
        stats = [
            ("アプローチ距離", f"{climbing.approach_distance_m / 1000:.1f} km"),
            ("アプローチ登り", f"{climbing.approach_ascent_m:.0f} m"),
            ("一番キツい所", steepest),
            (
                "壁の高さ（推定）",
                (
                    f"{climbing.wall.height_m:.0f} m"
                    if climbing.wall is not None
                    else "なし"
                ),
            ),
            ("壁の傾き（推定）", wall_angle),
            ("傾きの目安", wall_category),
        ]
        subtitle = "クライミングの記録"
    elif orienteering is not None:
        badge = (
            f"{len(orienteering.legs)}レッグ完走！"
            if orienteering.legs
            else f"{orienteering.distance_m / 1000:.1f}km完走！"
        )
        detour = (
            f"×{orienteering.overall_detour_ratio:.2f}"
            if orienteering.overall_detour_ratio is not None
            else "なし"
        )
        pace = (
            format_pace(orienteering.pace_s_per_km)
            if orienteering.pace_s_per_km is not None
            else "なし"
        )
        stats = [
            ("走った距離", f"{orienteering.distance_m / 1000:.1f} km"),
            (
                "直線距離の合計",
                (
                    f"{orienteering.straight_distance_m / 1000:.1f} km"
                    if orienteering.straight_distance_m is not None
                    else "なし"
                ),
            ),
            ("迂回率", detour),
            ("累積登り", f"{orienteering.ascent_m:.0f} m"),
            ("コントロール", f"{orienteering.control_count} 個"),
            ("平均ペース", pace),
        ]
        subtitle = "オリエンテーリングの記録"
    elif ski is not None:
        badge = (
            f"最大斜度{ski.steepest_slope.average_angle_deg:.0f}度を滑走！"
            if ski.steepest_slope is not None
            else None
        )
        steepest_slope = (
            f"{ski.steepest_slope.average_angle_deg:.0f} 度"
            if ski.steepest_slope is not None
            else "なし"
        )
        longest = (
            f"{ski.longest_run.distance_m / 1000:.1f} km"
            if ski.longest_run is not None
            else "なし"
        )
        longest_drop = (
            f"{ski.longest_run.vertical_drop_m:.0f} m"
            if ski.longest_run is not None
            else "なし"
        )
        stats = [
            ("滑走本数", f"{ski.run_count} 本"),
            ("滑った距離", f"{ski.ski_distance_m / 1000:.1f} km"),
            ("滑り降りた高さ", f"{ski.vertical_drop_m:.0f} m"),
            ("一番急な斜面", steepest_slope),
            ("一番長い1本", longest),
            ("その標高差", longest_drop),
        ]
        subtitle = "滑走の記録"
    elif trail is not None:
        badge = f"累積標高{trail.ascent_m:.0f}m制覇！"
        steepest = (
            f"平均{trail.steepest_climb.average_gradient_pct:.0f} %"
            if trail.steepest_climb is not None
            else "なし"
        )
        stats = [
            ("距離", f"{trail.distance_m / 1000:.1f} km"),
            ("累積標高", f"{trail.ascent_m:.0f} m"),
            ("累積下り", f"{trail.descent_m:.0f} m"),
            ("エフォート", f"{trail.effort_km:.1f} km"),
            ("最高点", f"{trail.highest_elevation_m:.0f} m"),
            ("一番キツい登り", steepest),
        ]
        subtitle = "トレイルランの記録"
    elif run is not None:
        badge = f"累積{run.ascent_m:.0f}mを駆け上がった！"
        steepest = (
            f"平均{run.steepest_climb.average_gradient_pct:.0f} %"
            if run.steepest_climb is not None
            else "なし"
        )
        stats = [
            ("距離", f"{run.distance_m / 1000:.1f} km"),
            ("累積登り", f"{run.ascent_m:.0f} m"),
            ("累積下り", f"{run.descent_m:.0f} m"),
            ("一番キツい坂", steepest),
            ("急な坂の割合", f"{run.slope_shares['急'] * 100:.0f} %"),
            ("東京タワー換算", f"約{run.tokyo_tower_count:.1f}個"),
        ]
        subtitle = "坂道トレーニングの記録"
    elif hike is not None:
        badge = (
            f"標高{hike.summit_elevation_m:.0f}m 登頂！"
            if hike.summit_reached
            else f"最高点 {hike.highest_elevation_m:.0f} m"
        )
        steepest = (
            f"平均{hike.steepest_section.average_gradient_pct:.0f} %"
            if hike.steepest_section is not None
            else "なし"
        )
        stats = [
            ("距離", f"{hike.distance_m / 1000:.1f} km"),
            ("登った高さ", f"{hike.ascent_m:.0f} m"),
            ("下った高さ", f"{hike.descent_m:.0f} m"),
            ("最高点", f"{hike.highest_elevation_m:.0f} m"),
            ("一番キツい登り", steepest),
            ("コースタイム目安", f"約{hike.course_time_hours:.1f}時間"),
        ]
        subtitle = "山の記録"
    else:
        badge = _climb_badge(segment)
        stats = [
            ("距離", f"{statistics.distance / 1000:.1f} km"),
            ("登った高さ", f"{statistics.ascent:.0f} m"),
            ("一番高い所", f"{statistics.highest_elevation:.0f} m"),
            ("坂のキツさ 最大", f"{statistics.max_gradient:.1f} %"),
            ("コーナー", f"{corners.total_count} 個"),
            ("ヘアピン", f"{corners.hairpin_count} 個"),
        ]
        category_label = _climb_category_label(segment)
        subtitle = (
            f"峠とコーナーの記録（{category_label}・目安）"
            if category_label is not None
            else "峠とコーナーの記録"
        )
    bird_svg, exaggeration = _bird_view(
        segment,
        corners,
        mode=mode,
        summit_reached=bool(hike and hike.summit_reached),
    )
    stat_svg = "\n".join(
        _stat_box(60 + index * 182, label, value)
        for index, (label, value) in enumerate(stats)
    )
    badge_svg = ""
    if badge is not None:
        badge_svg = (
            f'<rect x="800" y="48" width="340" height="64" rx="32" '
            f'fill="{_ACCENT}"/>'
            f'<text x="970" y="91" '
            f'font-size="{_badge_font_size(badge)}" '
            f'font-weight="bold" text-anchor="middle" fill="#10222e">'
            f"{escape(badge)}</text>"
        )
    # 長いルート名はカードからはみ出さないよう切り詰める。
    display_title = title if len(title) <= 24 else title[:23] + "…"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_WIDTH}" \
height="{CARD_HEIGHT}" viewBox="0 0 {CARD_WIDTH} {CARD_HEIGHT}" \
font-family="'Hiragino Sans', 'Noto Sans JP', 'Noto Sans CJK JP', \
'Yu Gothic', sans-serif">
<rect width="{CARD_WIDTH}" height="{CARD_HEIGHT}" fill="{_BG}"/>
<text x="60" y="92" font-size="54" font-weight="bold" fill="{_TEXT}">\
{escape(display_title)}</text>
<text x="60" y="140" font-size="28" fill="{_SUBTEXT}">\
{escape(subtitle)}</text>
{badge_svg}
{bird_svg}
{_legend_row(exaggeration)}
{stat_svg}
<text x="60" y="600" font-size="26" font-weight="bold" fill="{_ACCENT}">\
WRGD</text>
<text x="1140" y="600" font-size="22" text-anchor="end" fill="{_SUBTEXT}">\
{escape(VIEWER_URL)}</text>
</svg>
"""


def write_share_card(
    segment: RoadSegment,
    path: Path,
    title: str,
    mode: str = "road",
    orienteering: OrienteeringSummary | None = None,
) -> Path:
    """シェアカードSVGをファイルに書き出す。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        build_share_card_svg(segment, title, mode=mode, orienteering=orienteering),
        encoding="utf-8",
    )
    return path
