"""陰影起伏図風の地形図カード（SVG/PNG）の生成。

ルート周辺の標高グリッドから、標高段彩（低い所は緑、高い所は
茶〜白）に陰影起伏（hillshade）と等高線を重ねた地形図を作り、
勾配色のルート、凡例、縮尺、方位、出典を1枚のカードにまとめる。

地図作成・地形解析をAIに頼めるという考え方は、QGISにAIを
つなぐ道具の紹介を参考にした（QGIS自体は使わず、コードも
転載していない）。地形の見え方は標高データの解像度に依存する
推定であり、公式の地形図の代わりにはならない。
"""

from __future__ import annotations

import base64
import io
import math
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import VIEWER_URL

CARD_WIDTH = 1200
CARD_HEIGHT = 630
# 地形図パネルの配置（x, y, 幅, 高さ）。下にフッター2行分の余白を残す。
_MAP_RECT = (40.0, 150.0, 760.0, 420.0)
_BG = "#10222e"
_PANEL = "#1a3444"
_TEXT = "#ffffff"
_SUBTEXT = "#b8cdd8"
_ACCENT = "#ffb454"

ElevationFunc = Callable[[float, float], float]

# 標高段彩の色（低い→高い）。地形図らしい緑→黄土→茶→白。
_TINT_STOPS = (
    (0.0, (86, 140, 92)),
    (0.35, (150, 170, 105)),
    (0.55, (205, 190, 130)),
    (0.75, (175, 135, 95)),
    (0.9, (150, 120, 105)),
    (1.0, (245, 245, 242)),
)
_LEGEND = (
    ("#2ca02c", "ゆるやか"),
    ("#e6c200", "そこそこ"),
    ("#ff7f0e", "きつい"),
    ("#d62728", "とてもきつい"),
)


@dataclass(frozen=True)
class TerrainGrid:
    """地形図カード用の標高グリッド（北が上、行は北→南）。"""

    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float
    elevations: np.ndarray  # shape (rows, cols)、欠損は補完済み
    cell_m_x: float
    cell_m_y: float

    @property
    def width_m(self) -> float:
        return float(self.cell_m_x * (self.elevations.shape[1] - 1))

    @property
    def height_m(self) -> float:
        return float(self.cell_m_y * (self.elevations.shape[0] - 1))


def _gradient_color(gradient: float) -> str:
    """勾配（%）をシェアカードと同じ色分けで返す。"""
    steepness = abs(gradient)
    if steepness < 3:
        return "#2ca02c"
    if steepness < 6:
        return "#e6c200"
    if steepness < 9:
        return "#ff7f0e"
    return "#d62728"


def sample_terrain_grid(
    coordinates: list[tuple[float, float]],
    elevation_fn: ElevationFunc,
    *,
    columns: int = 240,
    margin_ratio: float = 0.18,
    min_margin_m: float = 300.0,
) -> TerrainGrid:
    """ルート周辺の標高をグリッドで取得する。

    範囲はルートの外接矩形に余白を足し、地形図パネルの
    縦横比に合わせて広げる。欠損・取得失敗のセルは、有限な
    セルの中央値で補完する（全て欠損ならエラー）。
    """
    if len(coordinates) < 2:
        raise ValueError("terrain card needs at least 2 points")
    lats = [lat for lat, _ in coordinates]
    lons = [lon for _, lon in coordinates]
    center_lat = (min(lats) + max(lats)) / 2.0
    meters_per_deg_lat = 111_320.0
    meters_per_deg_lon = 111_320.0 * max(0.1, math.cos(math.radians(center_lat)))
    width_m = max((max(lons) - min(lons)) * meters_per_deg_lon, 100.0)
    height_m = max((max(lats) - min(lats)) * meters_per_deg_lat, 100.0)
    margin_m = max(min_margin_m, margin_ratio * max(width_m, height_m))
    width_m += 2 * margin_m
    height_m += 2 * margin_m
    # パネルの縦横比に合わせて範囲を広げる（ルートを切り取らない）。
    aspect = _MAP_RECT[2] / _MAP_RECT[3]
    if width_m / height_m < aspect:
        width_m = height_m * aspect
    else:
        height_m = width_m / aspect
    center_lon = (min(lons) + max(lons)) / 2.0
    half_lat = height_m / 2.0 / meters_per_deg_lat
    half_lon = width_m / 2.0 / meters_per_deg_lon
    min_lat, max_lat = center_lat - half_lat, center_lat + half_lat
    min_lon, max_lon = center_lon - half_lon, center_lon + half_lon
    cols = max(16, columns)
    rows = max(16, round(cols / aspect))
    elevations = np.empty((rows, cols), dtype=np.float64)
    for r in range(rows):
        lat = max_lat - (max_lat - min_lat) * r / (rows - 1)
        for c in range(cols):
            lon = min_lon + (max_lon - min_lon) * c / (cols - 1)
            try:
                elevations[r, c] = elevation_fn(lat, lon)
            except (ValueError, RuntimeError):
                elevations[r, c] = math.nan
    finite = elevations[np.isfinite(elevations)]
    if finite.size == 0:
        raise ValueError("地形図カード用の標高を取得できませんでした。")
    elevations[~np.isfinite(elevations)] = float(np.median(finite))
    return TerrainGrid(
        min_lat=min_lat,
        max_lat=max_lat,
        min_lon=min_lon,
        max_lon=max_lon,
        elevations=elevations,
        cell_m_x=width_m / (cols - 1),
        cell_m_y=height_m / (rows - 1),
    )


def contour_interval(elevations: np.ndarray) -> float:
    """標高範囲に合う等高線間隔（m）を選ぶ。"""
    span = float(np.max(elevations) - np.min(elevations))
    for interval in (5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0):
        if span / interval <= 12:
            return interval
    return 1000.0


def hillshade_rgb(grid: TerrainGrid) -> np.ndarray:
    """標高段彩＋陰影起伏＋等高線のRGB配列（uint8）を返す。

    光源は地形図の慣習どおり北西（方位315度）・高度45度。
    """
    elevations = grid.elevations
    dz_dy, dz_dx = np.gradient(elevations, grid.cell_m_y, grid.cell_m_x)
    # 行は北→南なので、北向きの勾配は符号を反転する。
    dz_dnorth = -dz_dy
    slope = np.arctan(np.hypot(dz_dx, dz_dnorth))
    aspect = np.arctan2(-dz_dnorth, dz_dx)
    azimuth = math.radians(315.0)
    altitude = math.radians(45.0)
    shade = np.sin(altitude) * np.cos(slope) + np.cos(altitude) * np.sin(
        slope
    ) * np.cos(azimuth - aspect)
    shade = np.clip(shade, 0.0, 1.0)
    # 段彩: 標高範囲で正規化し、色の停止点を線形補間する。
    # 段彩は外れ値で白飛びしないよう2〜98パーセンタイルで正規化する。
    low, high = (float(v) for v in np.percentile(elevations, [2, 98]))
    ratio = (
        np.clip((elevations - low) / (high - low), 0.0, 1.0)
        if high > low
        else np.zeros_like(elevations)
    )
    rgb = np.zeros((*elevations.shape, 3), dtype=np.float64)
    for (r0, color0), (r1, color1) in zip(_TINT_STOPS, _TINT_STOPS[1:]):
        mask = (ratio >= r0) & (ratio <= r1)
        if not mask.any():
            continue
        t = (ratio[mask] - r0) / (r1 - r0)
        for channel in range(3):
            rgb[..., channel][mask] = color0[channel] + t * (
                color1[channel] - color0[channel]
            )
    # 陰影を掛ける（平坦でも暗くなりすぎないよう下限を置く）。
    rgb *= (0.45 + 0.65 * shade)[..., None]
    # 等高線: 間隔の倍数に近いセルを少し暗くする。
    interval = contour_interval(elevations)
    phase = np.abs(elevations / interval - np.round(elevations / interval))
    rgb[phase < 0.025] *= 0.78
    return np.clip(rgb, 0, 255).astype(np.uint8)


def _png_bytes(rgb: np.ndarray) -> bytes:
    """RGB配列をPNGバイト列にする（matplotlibの画像書き出しを使う）。"""
    from matplotlib import image as mpimg

    buffer = io.BytesIO()
    mpimg.imsave(buffer, rgb)
    return buffer.getvalue()


def _nice_scale_length(width_m: float, panel_width_px: float) -> tuple[float, float]:
    """縮尺バーの長さ（m）と画面上の長さ（px）を選ぶ。"""
    meters_per_px = width_m / panel_width_px
    for length in (100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0, 20000.0):
        if length / meters_per_px >= 70:
            return length, length / meters_per_px
    return 50000.0, 50000.0 / meters_per_px


def _scale_label(length_m: float) -> str:
    return f"{length_m / 1000:.0f} km" if length_m >= 1000 else f"{length_m:.0f} m"


def _stats(segment: RoadSegment) -> tuple[float, float, float, float]:
    """距離km・累積登り・累積下り・最高標高を返す。"""
    distance_km = sum(segment.distances) / 1000.0
    ascent = sum(
        max(0.0, b - a) for a, b in zip(segment.elevations, segment.elevations[1:])
    )
    descent = sum(
        max(0.0, a - b) for a, b in zip(segment.elevations, segment.elevations[1:])
    )
    return distance_km, ascent, descent, max(segment.elevations)


def _project(grid: TerrainGrid, lat: float, lon: float) -> tuple[float, float]:
    """緯度経度を地形図パネル内の座標にする。"""
    x0, y0, width, height = _MAP_RECT
    x = x0 + (lon - grid.min_lon) / (grid.max_lon - grid.min_lon) * width
    y = y0 + (grid.max_lat - lat) / (grid.max_lat - grid.min_lat) * height
    return x, y


def _text_width(text: str, font_size: float) -> float:
    """文字幅の概算（全角=1em、半角=0.55em）。重なり回避の判定用。"""
    width = 0.0
    for char in text:
        if char == " ":
            width += 0.3
        elif unicodedata.east_asian_width(char) in ("W", "F"):
            width += 1.0
        else:
            width += 0.55
    return width * font_size


def _truncate(text: str, font_size: float, max_width: float) -> str:
    """概算幅が上限を超える文字列を末尾省略する。"""
    if _text_width(text, font_size) <= max_width:
        return text
    while text and _text_width(text + "…", font_size) > max_width:
        text = text[:-1]
    return text + "…"


def _footer_lines(footer: str, attribution: str) -> tuple[str, str]:
    """フッター2行（左寄せの出典行、右寄せのWRGD行）を返す。

    長い出典URLとWRGDのURLが同じ行で重ならないよう、行を分け、
    URLはスキームを省いて短く表示する。
    """
    short_attribution = attribution.replace("https://", "").replace("http://", "")
    left = _truncate(f"{footer} / 出典: {short_attribution}", 17, CARD_WIDTH - 120)
    right = "WRGD " + VIEWER_URL.replace("https://", "").replace("http://", "")
    return left, right


def _markers(segment: RoadSegment, highest: float) -> list[tuple[int, str, str]]:
    """スタート／ゴール／一番高い所のマーカー一覧を返す。

    同じ地点に重なるもの（ゴール＝一番高い所など）はラベルを
    1つにまとめ、文字同士が重ならないようにする。
    """
    highest_index = max(
        range(len(segment.elevations)), key=lambda i: segment.elevations[i]
    )
    entries = (
        (0, "スタート", "#2ca02c"),
        (len(segment.coordinates) - 1, "ゴール", "#d62728"),
        (highest_index, f"一番高い所 {highest:.0f} m", _ACCENT),
    )
    merged: dict[int, tuple[list[str], str]] = {}
    for index, label, fill in entries:
        if index in merged:
            merged[index][0].append(label)
        else:
            merged[index] = ([label], fill)
    return [
        (index, "・".join(labels), fill) for index, (labels, fill) in merged.items()
    ]


def _label_positions(
    markers: list[tuple[int, str, str]],
    points: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    """マーカーラベルの左端xとベースラインyを決める。

    点（マーカー）と文字はできるだけ近くに置く。文字同士の重なりと
    パネル外へのはみ出しは避けるが、点と文字の重なりは許容する。
    近い候補が文字同士で重なる場合だけ、少し離れた候補へ逃がす。
    """
    x0, y0, width, height = _MAP_RECT
    font_size = 21.0
    placed: list[tuple[float, float, float, float]] = []
    positions: list[tuple[float, float]] = []
    for index, label, _ in markers:
        x, y = points[index]
        label_width = _text_width(label, font_size)
        candidates = (
            # 点のすぐ脇（右上・右下・左上・左下・真上・真下）。
            (x + 10, y - 6),
            (x + 10, y + 24),
            (x - 10 - label_width, y - 6),
            (x - 10 - label_width, y + 24),
            (x - label_width / 2, y - 14),
            (x - label_width / 2, y + 32),
            # 文字同士が重なるときの逃がし先（少し離れる）。
            (x + 14, y - 34),
            (x + 14, y + 52),
            (x - 14 - label_width, y - 34),
            (x - 14 - label_width, y + 52),
            (x - label_width / 2, y - 42),
            (x - label_width / 2, y + 60),
        )

        def overlap_area(candidate: tuple[float, float]) -> float:
            left, baseline = candidate
            box = (left, baseline - font_size, left + label_width, baseline + 6)
            area = 0.0
            # パネル外にはみ出す分を重なりとして数える。
            area += max(0.0, x0 + 4 - box[0]) * font_size
            area += max(0.0, box[2] - (x0 + width - 4)) * font_size
            area += max(0.0, y0 + 4 - box[1]) * label_width
            area += max(0.0, box[3] - (y0 + height - 4)) * label_width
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


def build_terrain_card_svg(
    segment: RoadSegment,
    title: str,
    elevation_fn: ElevationFunc,
    *,
    attribution: str = "標高データの出典は取得元によります",
    hide_location: bool = False,
) -> str:
    """地形図カードのSVG文字列を返す。

    hide_location=True ではタイトル・座標を入れず、場所を伏せる。
    """
    grid = sample_terrain_grid(segment.coordinates, elevation_fn)
    rgb = hillshade_rgb(grid)
    image = base64.b64encode(_png_bytes(rgb)).decode("ascii")
    x0, y0, width, height = _MAP_RECT
    distance_km, ascent, descent, highest = _stats(segment)
    shown_title = "地形図カード" if hide_location else (title or "地形図カード")
    if len(shown_title) > 24:
        shown_title = shown_title[:23] + "…"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_WIDTH}" '
        f'height="{CARD_HEIGHT}" viewBox="0 0 {CARD_WIDTH} {CARD_HEIGHT}" '
        "font-family=\"'Hiragino Sans','Noto Sans JP','Noto Sans CJK JP',"
        "'Yu Gothic',sans-serif\">",
        f'<rect width="{CARD_WIDTH}" height="{CARD_HEIGHT}" fill="{_BG}"/>',
        f'<text x="60" y="82" font-size="50" font-weight="bold" '
        f'fill="{_TEXT}">{escape(shown_title)}</text>',
        f'<text x="60" y="124" font-size="26" fill="{_SUBTEXT}">'
        "陰影起伏図にルートを重ねた地形図カード</text>",
        f'<image class="terrain-image" x="{x0:.0f}" y="{y0:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" '
        f'href="data:image/png;base64,{image}" preserveAspectRatio="none"/>',
        f'<rect x="{x0:.0f}" y="{y0:.0f}" width="{width:.0f}" '
        f'height="{height:.0f}" fill="none" stroke="{_SUBTEXT}" stroke-width="2"/>',
    ]
    # ルート（白の縁取り＋勾配色）。
    points = [_project(grid, lat, lon) for lat, lon in segment.coordinates]
    stride = max(1, math.ceil(len(points) / 1500))
    indexes = list(range(0, len(points), stride))
    if indexes[-1] != len(points) - 1:
        indexes.append(len(points) - 1)
    outline = " ".join(f"{points[i][0]:.1f},{points[i][1]:.1f}" for i in indexes)
    parts.append(
        f'<polyline class="route-outline" points="{outline}" fill="none" '
        'stroke="#ffffff" stroke-width="7" stroke-linejoin="round" '
        'stroke-linecap="round" opacity="0.85"/>'
    )
    for start, end in zip(indexes, indexes[1:]):
        gradient = segment.gradients[start] if start < len(segment.gradients) else 0.0
        parts.append(
            f'<line class="route-segment" x1="{points[start][0]:.1f}" '
            f'y1="{points[start][1]:.1f}" x2="{points[end][0]:.1f}" '
            f'y2="{points[end][1]:.1f}" stroke="{_gradient_color(gradient)}" '
            'stroke-width="4" stroke-linecap="round"/>'
        )
    markers = _markers(segment, highest)
    for (index, label, fill), (label_x, label_y) in zip(
        markers, _label_positions(markers, points)
    ):
        x, y = points[index]
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{fill}" '
            f'stroke="#ffffff" stroke-width="3"/>'
            f'<text class="marker-label" x="{label_x:.1f}" y="{label_y:.1f}" '
            f'font-size="21" font-weight="bold" fill="{_TEXT}" '
            f'stroke="{_BG}" stroke-width="5" paint-order="stroke">'
            f"{escape(label)}</text>"
        )
    # 方位（北向き矢印）と縮尺バー。
    arrow_x, arrow_y = x0 + width - 36, y0 + 44
    parts.append(
        f'<g class="north-arrow"><line x1="{arrow_x:.0f}" y1="{arrow_y:.0f}" '
        f'x2="{arrow_x:.0f}" y2="{arrow_y - 26:.0f}" stroke="{_TEXT}" '
        f'stroke-width="3"/><text x="{arrow_x:.0f}" y="{arrow_y - 34:.0f}" '
        f'font-size="20" font-weight="bold" text-anchor="middle" '
        f'fill="{_TEXT}">N</text></g>'
    )
    scale_m, scale_px = _nice_scale_length(grid.width_m, width)
    scale_x, scale_y = x0 + 24, y0 + height - 22
    parts.append(
        f'<g class="scale-bar"><rect x="{scale_x:.0f}" y="{scale_y:.0f}" '
        f'width="{scale_px:.1f}" height="7" fill="{_TEXT}" '
        f'stroke="{_BG}"/><text x="{scale_x:.0f}" y="{scale_y - 8:.0f}" '
        f'font-size="19" fill="{_TEXT}" stroke="{_BG}" stroke-width="3" '
        f'paint-order="stroke">{_scale_label(scale_m)}</text></g>'
    )
    # 右パネル: 数値・凡例・出典。
    panel_x = 830.0
    parts.append(
        f'<rect x="{panel_x:.0f}" y="{y0:.0f}" width="330" height="{height:.0f}" '
        f'rx="16" fill="{_PANEL}"/>'
    )
    stats = (
        ("距離", f"{distance_km:.1f} km"),
        ("登った高さ", f"{ascent:.0f} m"),
        ("下った高さ", f"{descent:.0f} m"),
        ("一番高い所", f"{highest:.0f} m"),
        ("等高線間隔", f"{contour_interval(grid.elevations):.0f} m"),
    )
    y = y0 + 46
    for label, value in stats:
        parts.append(
            f'<text x="{panel_x + 28:.0f}" y="{y:.0f}" font-size="23" '
            f'fill="{_SUBTEXT}">{label}</text>'
            f'<text x="{panel_x + 302:.0f}" y="{y:.0f}" font-size="27" '
            f'font-weight="bold" text-anchor="end" fill="{_TEXT}">{value}</text>'
        )
        y += 42
    y += 6
    parts.append(
        f'<text x="{panel_x + 28:.0f}" y="{y:.0f}" font-size="22" '
        f'fill="{_SUBTEXT}">線の色＝坂のキツさ</text>'
    )
    y += 14
    for color, label in _LEGEND:
        y += 28
        parts.append(
            f'<rect class="legend-swatch" x="{panel_x + 28:.0f}" y="{y - 18:.0f}" '
            f'width="34" height="14" fill="{color}"/>'
            f'<text x="{panel_x + 76:.0f}" y="{y:.0f}" font-size="22" '
            f'fill="{_TEXT}">{label}</text>'
        )
    low = float(np.min(grid.elevations))
    high = float(np.max(grid.elevations))
    parts.append(
        f'<text x="{panel_x + 28:.0f}" y="{y0 + height - 14:.0f}" '
        f'font-size="20" fill="{_SUBTEXT}">地形の標高 {low:.0f}〜{high:.0f} m</text>'
    )
    if hide_location:
        footer = "場所を伏せています（地名・座標は入れていません）"
    else:
        center_lat = (grid.min_lat + grid.max_lat) / 2.0
        center_lon = (grid.min_lon + grid.max_lon) / 2.0
        footer = f"中心 {center_lat:.4f}, {center_lon:.4f}"
    footer_left, footer_right = _footer_lines(footer, attribution)
    parts.append(
        f'<text class="footer" x="60" y="596" font-size="17" '
        f'fill="{_SUBTEXT}">{escape(footer_left)}</text>'
        f'<text class="footer" x="1140" y="618" font-size="17" '
        f'text-anchor="end" fill="{_SUBTEXT}">{escape(footer_right)}</text>'
        "</svg>"
    )
    return "".join(parts)


def _write_png(
    segment: RoadSegment,
    path: Path,
    title: str,
    elevation_fn: ElevationFunc,
    *,
    attribution: str,
    hide_location: bool,
) -> None:
    """地形図カードをPNGで書き出す（SVGと同じ要素）。"""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    grid = sample_terrain_grid(segment.coordinates, elevation_fn)
    rgb = hillshade_rgb(grid)
    distance_km, ascent, descent, highest = _stats(segment)
    shown_title = "地形図カード" if hide_location else (title or "地形図カード")
    if len(shown_title) > 24:
        shown_title = shown_title[:23] + "…"
    from matplotlib import font_manager

    available = {font.name for font in font_manager.fontManager.ttflist}
    for candidate in (
        "Hiragino Sans",
        "Noto Sans JP",
        "Noto Sans CJK JP",
        "Yu Gothic",
        "DejaVu Sans",
    ):
        if candidate in available:
            plt.rcParams["font.family"] = candidate
            break
    figure = plt.figure(figsize=(12, 6.3), dpi=100)
    figure.patch.set_facecolor(_BG)
    x0, y0, width, height = _MAP_RECT
    axes = figure.add_axes(
        (
            x0 / CARD_WIDTH,
            1 - (y0 + height) / CARD_HEIGHT,
            width / CARD_WIDTH,
            height / CARD_HEIGHT,
        )
    )
    axes.imshow(
        rgb,
        extent=(grid.min_lon, grid.max_lon, grid.min_lat, grid.max_lat),
        origin="upper",
        aspect="auto",
        interpolation="bilinear",
    )
    lats = [lat for lat, _ in segment.coordinates]
    lons = [lon for _, lon in segment.coordinates]
    axes.plot(lons, lats, color="white", linewidth=4.5, alpha=0.85)
    for i in range(len(lons) - 1):
        gradient = segment.gradients[i] if i < len(segment.gradients) else 0.0
        axes.plot(
            lons[i : i + 2],
            lats[i : i + 2],
            color=_gradient_color(gradient),
            linewidth=2.6,
        )
    from matplotlib import patheffects

    points = [_project(grid, lat, lon) for lat, lon in segment.coordinates]
    markers = _markers(segment, highest)
    for (index, label, color), (label_x, label_y) in zip(
        markers, _label_positions(markers, points)
    ):
        axes.plot(
            lons[index],
            lats[index],
            "o",
            color=color,
            markeredgecolor="white",
            markersize=9,
            zorder=5,
        )
        # カード座標（px）で決めた位置を、ポイント単位のオフセットに換算する
        # （図は12インチ=1200pxなので 1pt = 100/72 px）。
        offset_x = (label_x - points[index][0]) * 72 / 100
        offset_y = (points[index][1] - label_y) * 72 / 100
        axes.annotate(
            label,
            (lons[index], lats[index]),
            color="white",
            # SVG版の21pxに合わせる（100dpiでは約15.75pt）。
            # 小さいと左置きラベルが点から離れて見える。
            fontsize=15.75,
            fontweight="bold",
            xytext=(offset_x, offset_y),
            textcoords="offset points",
            ha="left",
            va="baseline",
            zorder=6,
            path_effects=[patheffects.withStroke(linewidth=3, foreground=_BG)],
        )
    axes.set_xlim(grid.min_lon, grid.max_lon)
    axes.set_ylim(grid.min_lat, grid.max_lat)
    axes.set_xticks([])
    axes.set_yticks([])
    for spine in axes.spines.values():
        spine.set_color(_SUBTEXT)
    # 方位と縮尺（データ座標で描く）。
    axes.annotate(
        "N",
        xy=(0.965, 0.96),
        xycoords="axes fraction",
        color="white",
        fontsize=12,
        fontweight="bold",
        ha="center",
        arrowprops={"arrowstyle": "->", "color": "white"},
        xytext=(0.965, 0.88),
        textcoords="axes fraction",
    )
    scale_m, _ = _nice_scale_length(grid.width_m, width)
    scale_lon = scale_m / grid.width_m * (grid.max_lon - grid.min_lon)
    scale_y = grid.min_lat + 0.045 * (grid.max_lat - grid.min_lat)
    axes.plot(
        [grid.min_lon + 0.03 * (grid.max_lon - grid.min_lon)] * 1
        + [grid.min_lon + 0.03 * (grid.max_lon - grid.min_lon) + scale_lon],
        [scale_y, scale_y],
        color="white",
        linewidth=4,
    )
    axes.text(
        grid.min_lon + 0.03 * (grid.max_lon - grid.min_lon),
        scale_y + 0.02 * (grid.max_lat - grid.min_lat),
        _scale_label(scale_m),
        color="white",
        fontsize=10,
    )
    figure.text(0.05, 0.90, shown_title, color=_TEXT, fontsize=28, fontweight="bold")
    figure.text(
        0.05,
        0.845,
        "陰影起伏図にルートを重ねた地形図カード",
        color=_SUBTEXT,
        fontsize=14,
    )
    panel = figure.add_axes(
        (
            830 / CARD_WIDTH,
            1 - (y0 + height) / CARD_HEIGHT,
            330 / CARD_WIDTH,
            height / CARD_HEIGHT,
        )
    )
    panel.axis("off")
    panel.add_patch(
        plt.Rectangle(
            (0, 0), 1, 1, transform=panel.transAxes, facecolor=_PANEL, edgecolor="none"
        )
    )
    stats = [
        ("距離", f"{distance_km:.1f} km"),
        ("登った高さ", f"{ascent:.0f} m"),
        ("下った高さ", f"{descent:.0f} m"),
        ("一番高い所", f"{highest:.0f} m"),
        ("等高線間隔", f"{contour_interval(grid.elevations):.0f} m"),
    ]
    y = 0.92
    for label, value in stats:
        panel.text(0.08, y, label, color=_SUBTEXT, fontsize=12, va="center")
        panel.text(
            0.92,
            y,
            value,
            color=_TEXT,
            fontsize=14,
            fontweight="bold",
            va="center",
            ha="right",
        )
        y -= 0.09
    y -= 0.02
    panel.text(0.08, y, "線の色＝坂のキツさ", color=_SUBTEXT, fontsize=12, va="center")
    for color, label in _LEGEND:
        y -= 0.065
        panel.add_patch(
            plt.Rectangle(
                (0.08, y - 0.018),
                0.10,
                0.036,
                transform=panel.transAxes,
                facecolor=color,
                edgecolor="none",
            )
        )
        panel.text(0.22, y, label, color=_TEXT, fontsize=12, va="center")
    panel.text(
        0.08,
        0.045,
        f"地形の標高 {float(np.min(grid.elevations)):.0f}〜"
        f"{float(np.max(grid.elevations)):.0f} m",
        color=_SUBTEXT,
        fontsize=11,
        va="center",
    )
    footer = (
        "場所を伏せています（地名・座標は入れていません）"
        if hide_location
        else f"中心 {(grid.min_lat + grid.max_lat) / 2:.4f}, "
        f"{(grid.min_lon + grid.max_lon) / 2:.4f}"
    )
    footer_left, footer_right = _footer_lines(footer, attribution)
    figure.text(
        60 / CARD_WIDTH,
        1 - 596 / CARD_HEIGHT,
        footer_left,
        color=_SUBTEXT,
        fontsize=11,
        va="baseline",
    )
    figure.text(
        1140 / CARD_WIDTH,
        1 - 618 / CARD_HEIGHT,
        footer_right,
        color=_SUBTEXT,
        fontsize=11,
        ha="right",
        va="baseline",
    )
    figure.savefig(path, facecolor=_BG)
    plt.close(figure)


def write_terrain_card(
    segment: RoadSegment,
    path: Path,
    title: str,
    elevation_fn: ElevationFunc,
    *,
    attribution: str = "標高データの出典は取得元によります",
    hide_location: bool = False,
) -> Path:
    """地形図カードをSVGまたはPNGで書き出し、パスを返す。"""
    suffix = path.suffix.lower()
    if suffix not in (".svg", ".png"):
        raise ValueError("地形図カードの出力は .svg または .png にしてください。")
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".svg":
        path.write_text(
            build_terrain_card_svg(
                segment,
                title,
                elevation_fn,
                attribution=attribution,
                hide_location=hide_location,
            ),
            encoding="utf-8",
        )
    else:
        _write_png(
            segment,
            path,
            title,
            elevation_fn,
            attribution=attribution,
            hide_location=hide_location,
        )
    return path
