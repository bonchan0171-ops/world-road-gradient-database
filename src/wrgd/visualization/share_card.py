"""SNS等に貼れるシェアカード画像（SVG）の生成。

解析結果を1枚のカードにまとめ、達成感のある形で共有できるようにする。
主役は真上から見たルートの平面図で、コーナーのクネクネが一目で分かる。
線の色は勾配（坂のキツさ）で色分けし、標高プロファイルは小さく併記する。
ブラウザ版ビューア（docs/viewer/index.html）のCanvas生成PNGと
同じ要素・同じ言い回しを使う。地図タイルは含めない。
"""

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

from wrgd.analysis.climbs import detect_climbs
from wrgd.analysis.corners import analyze_corners
from wrgd.models.corner import CornerSummary
from wrgd.road.segment import RoadSegment

CARD_WIDTH = 1200
CARD_HEIGHT = 630
VIEWER_URL = "https://bonchan0171-ops.github.io/world-road-gradient-database/viewer/"

# カードの配色。ビューアの勾配色（緑→黄→橙→赤）と合わせる。
_BG = "#10222e"
_PANEL = "#1a3444"
_TEXT = "#ffffff"
_SUBTEXT = "#b8cdd8"
_ACCENT = "#ffb454"

# 平面図パネルと右パネル（プロファイル＋凡例）の配置。
_PLAN_PANEL = (40.0, 160.0, 730.0, 260.0)  # x, y, 幅, 高さ
_SIDE_PANEL = (790.0, 160.0, 370.0, 260.0)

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


def _climb_badge(segment: RoadSegment) -> str | None:
    """一番格の高い峠のバッジ文言を返す。なければ None。

    格付けは推定（距離km × 平均勾配% のスコア）である。
    """
    climbs = [c for c in detect_climbs(segment) if c.category != "uncategorized"]
    if not climbs:
        return None
    best = max(climbs, key=lambda climb: climb.score)
    label = "HC級" if best.category == "HC" else f"{best.category}級"
    return f"{label}の峠を制覇！"


def _project_plan(
    coordinates: list[tuple[float, float]],
    reference: list[tuple[float, float]] | None = None,
) -> tuple[list[tuple[float, float]], float]:
    """緯度経度を平面図パネル内の座標へ投影する。

    経度は平均緯度のコサインで縮め、縦横比を保ってパネルに収める。
    Returns:
        (パネル内座標の一覧, 1ピクセルあたりのメートル数)
    """
    panel_x, panel_y, panel_w, panel_h = _PLAN_PANEL
    # ラベルや縮尺表示の分だけ内側に余白を取る。
    left, top = panel_x + 36, panel_y + 42
    width, height = panel_w - 72, panel_h - 66
    bounds = reference or coordinates
    mean_lat = sum(lat for lat, _ in bounds) / len(bounds)
    lon_scale = math.cos(math.radians(mean_lat))
    bound_xs = [lon * lon_scale for _, lon in bounds]
    bound_ys = [lat for lat, _ in bounds]
    xs = [lon * lon_scale for _, lon in coordinates]
    ys = [lat for lat, _ in coordinates]
    span_x = (max(bound_xs) - min(bound_xs)) or 1e-9
    span_y = (max(bound_ys) - min(bound_ys)) or 1e-9
    scale = min(width / span_x, height / span_y)  # 度あたりピクセル
    drawn_w, drawn_h = span_x * scale, span_y * scale
    offset_x = left + (width - drawn_w) / 2
    offset_y = top + (height - drawn_h) / 2
    points = [
        (
            offset_x + (x - min(bound_xs)) * scale,
            offset_y + (max(bound_ys) - y) * scale,  # 北を上にする
        )
        for x, y in zip(xs, ys)
    ]
    meters_per_pixel = 111_320.0 / scale  # 緯度1度 ≒ 111.32km
    return points, meters_per_pixel


def _marker(x: float, y: float, label: str, fill: str) -> str:
    """平面図上の地点マーカー（丸＋ラベル）を返す。"""
    panel_x, panel_y, panel_w, panel_h = _PLAN_PANEL
    # ラベルがパネルからはみ出さないよう左右・上下を調整する。
    anchor = "end" if x > panel_x + panel_w - 170 else "start"
    label_x = x - 14 if anchor == "end" else x + 14
    label_y = min(max(y + 8, panel_y + 34), panel_y + panel_h - 14)
    # ラベルは縁取り用と本文用の2回描きで、線の上でも読めるようにする。
    label_attrs = (
        f'x="{label_x:.1f}" y="{label_y:.1f}" font-size="24" '
        f'font-weight="bold" text-anchor="{anchor}"'
    )
    return (
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="{fill}" '
        f'stroke="{_TEXT}" stroke-width="3"/>'
        f'<text {label_attrs} fill="none" stroke="{_BG}" '
        f'stroke-width="5" stroke-linejoin="round">{escape(label)}</text>'
        f'<text {label_attrs} fill="{_TEXT}">{escape(label)}</text>'
    )


def _scale_bar(meters_per_pixel: float) -> str:
    """平面図の縮尺バー（きりのよい長さ）を返す。"""
    panel_x, panel_y, _, panel_h = _PLAN_PANEL
    for meters in (10_000, 5_000, 2_000, 1_000, 500, 200, 100):
        if meters / meters_per_pixel <= 150:
            break
    else:
        meters = 100
    length = meters / meters_per_pixel
    label = f"{meters // 1000} km" if meters >= 1000 else f"{meters} m"
    x, y = panel_x + 24, panel_y + panel_h - 24
    return (
        f'<line class="scale-bar" x1="{x:.0f}" y1="{y:.0f}" '
        f'x2="{x + length:.1f}" y2="{y:.0f}" stroke="{_SUBTEXT}" '
        f'stroke-width="4"/>'
        f'<text x="{x + length / 2:.1f}" y="{y - 10:.0f}" font-size="20" '
        f'text-anchor="middle" fill="{_SUBTEXT}">{label}</text>'
    )


def _plan_view(segment: RoadSegment, corners: CornerSummary) -> str:
    """平面図（真上から見たルートの軌跡）のSVG断片を返す。"""
    panel_x, panel_y, panel_w, panel_h = _PLAN_PANEL
    points, meters_per_pixel = _project_plan(segment.coordinates)
    # 点が多い記録でもSVGが膨らまないよう間引く（色は区間開始点の勾配）。
    stride = max(1, math.ceil(len(points) / 1500))
    indexes = list(range(0, len(points), stride))
    if indexes[-1] != len(points) - 1:
        indexes.append(len(points) - 1)

    parts = [
        f'<rect x="{panel_x:.0f}" y="{panel_y:.0f}" width="{panel_w:.0f}" '
        f'height="{panel_h:.0f}" rx="16" fill="{_PANEL}"/>',
        f'<text x="{panel_x + 24:.0f}" y="{panel_y + 36:.0f}" '
        f'font-size="24" fill="{_SUBTEXT}">上から見た道の形</text>',
        f'<text x="{panel_x + panel_w - 24:.0f}" y="{panel_y + 36:.0f}" '
        f'font-size="24" text-anchor="end" fill="{_SUBTEXT}">N ↑</text>',
    ]
    # 下地の太い線（縁取り）の上に勾配色の線を重ねる。
    for width, casing in ((12, True), (7, False)):
        for start, end in zip(indexes, indexes[1:]):
            x1, y1 = points[start]
            x2, y2 = points[end]
            color = (
                "rgba(255,255,255,0.18)"
                if casing
                else _gradient_color(segment.gradients[start])
            )
            css_class = "plan-casing" if casing else "plan-segment"
            parts.append(
                f'<line class="{css_class}" x1="{x1:.1f}" y1="{y1:.1f}" '
                f'x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
                f'stroke-width="{width}" stroke-linecap="round"/>'
            )
    # 急カーブ・ヘアピンの場所にリングを付ける（ビューアの地図と同じ色）。
    corner_points, _ = _project_plan(
        [(c.latitude, c.longitude) for c in corners.corners],
        reference=segment.coordinates,
    )
    for corner, (x, y) in zip(corners.corners, corner_points):
        if corner.category not in ("sharp", "hairpin"):
            continue
        color = "#d62728" if corner.category == "hairpin" else "#ff7f0e"
        radius = 9 if corner.category == "hairpin" else 7
        parts.append(
            f'<circle class="corner-marker" cx="{x:.1f}" cy="{y:.1f}" '
            f'r="{radius}" fill="none" stroke="{color}" stroke-width="3"/>'
        )
    highest_index = max(
        range(len(segment.elevations)), key=lambda i: segment.elevations[i]
    )
    parts.append(_marker(*points[0], "スタート", "#2ca02c"))
    parts.append(_marker(*points[-1], "ゴール", "#ffffff"))
    parts.append(
        _marker(
            *points[highest_index],
            f"一番高い所 {segment.elevations[highest_index]:.0f} m",
            _ACCENT,
        )
    )
    parts.append(_scale_bar(meters_per_pixel))
    return "\n".join(parts)


def _profile_paths(segment: RoadSegment) -> tuple[str, list[str]]:
    """小さな標高プロファイルの塗りつぶしパスと勾配色の線分を返す。"""
    panel_x, panel_y, panel_w, _ = _SIDE_PANEL
    left, top = panel_x + 28, panel_y + 52
    width, height = panel_w - 56, 92.0
    elevations = segment.elevations
    cumulative = [0.0]
    for distance in segment.distances:
        cumulative.append(cumulative[-1] + distance)
    total = cumulative[-1] or 1.0
    low, high = min(elevations), max(elevations)
    pad = max(10.0, (high - low) * 0.1)
    low -= pad
    high += pad
    span = high - low or 1.0

    def point(index: int) -> tuple[float, float]:
        x = left + cumulative[index] / total * width
        y = top + height - (elevations[index] - low) / span * height
        return x, y

    points = [point(index) for index in range(len(elevations))]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    area = (
        f"M {left:.1f},{top + height:.1f} L {line.replace(' ', ' L ')} "
        f"L {left + width:.1f},{top + height:.1f} Z"
    )
    segments = []
    for index, gradient in enumerate(segment.gradients):
        x1, y1 = points[index]
        x2, y2 = points[index + 1]
        segments.append(
            f'<line class="profile-segment" x1="{x1:.1f}" y1="{y1:.1f}" '
            f'x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{_gradient_color(gradient)}" stroke-width="3" '
            f'stroke-linecap="round"/>'
        )
    return area, segments


def _side_panel(segment: RoadSegment) -> str:
    """右パネル（標高プロファイル＋線の色の凡例）のSVG断片を返す。"""
    panel_x, panel_y, panel_w, panel_h = _SIDE_PANEL
    area, profile_lines = _profile_paths(segment)
    parts = [
        f'<rect x="{panel_x:.0f}" y="{panel_y:.0f}" width="{panel_w:.0f}" '
        f'height="{panel_h:.0f}" rx="16" fill="{_PANEL}"/>',
        f'<text x="{panel_x + 28:.0f}" y="{panel_y + 36:.0f}" '
        f'font-size="24" fill="{_SUBTEXT}">高さの変化（横から見た図）</text>',
        f'<path d="{area}" fill="#2ec4b6" fill-opacity="0.25"/>',
        *profile_lines,
        f'<text x="{panel_x + 28:.0f}" y="{panel_y + 186:.0f}" '
        f'font-size="24" fill="{_SUBTEXT}">'
        "線の色＝坂のキツさ</text>",
    ]
    for index, (color, label) in enumerate(_LEGEND):
        x = panel_x + 28 + (index % 2) * 178
        y = panel_y + 214 + (index // 2) * 34
        parts.append(
            f'<line class="legend-swatch" x1="{x:.0f}" y1="{y - 8:.0f}" '
            f'x2="{x + 34:.0f}" y2="{y - 8:.0f}" stroke="{color}" '
            f'stroke-width="7" stroke-linecap="round"/>'
            f'<text x="{x + 44:.0f}" y="{y:.0f}" font-size="22" '
            f'fill="{_TEXT}">{escape(label)}</text>'
        )
    return "\n".join(parts)


def _stat_box(x: float, label: str, value: str) -> str:
    """数値1件分の表示（ラベル＋大きな数字）を返す。"""
    return (
        f'<text x="{x:.0f}" y="478" font-size="23" fill="{_SUBTEXT}">'
        f"{escape(label)}</text>"
        f'<text x="{x:.0f}" y="528" font-size="46" font-weight="bold" '
        f'fill="{_TEXT}">{escape(value)}</text>'
    )


def build_share_card_svg(segment: RoadSegment, title: str) -> str:
    """解析結果のシェアカード（1200×630 SVG文字列）を生成する。

    Args:
        segment: 解析済みのルート。
        title: カードに載せるルート名（ファイル名など）。

    Returns:
        SVG文字列。平面図（勾配色の軌跡、スタート・ゴール・一番高い所の
        マーカー、急カーブ・ヘアピンのリング）、標高プロファイル、
        線の色の凡例、距離・登った高さ・一番高い所・坂のキツさ
        （最大勾配）・コーナー数・ヘアピン数、峠の格付けバッジ
        （あれば）、WRGD名とビューアURLを含む。
    """
    if segment.point_count() < 2:
        raise ValueError("share card needs at least 2 points.")
    statistics = segment.statistics()
    corners = analyze_corners(segment.coordinates)
    badge = _climb_badge(segment)

    stats = [
        ("距離", f"{statistics.distance / 1000:.1f} km"),
        ("登った高さ", f"{statistics.ascent:.0f} m"),
        ("一番高い所", f"{statistics.highest_elevation:.0f} m"),
        ("坂のキツさ 最大", f"{statistics.max_gradient:.1f} %"),
        ("コーナー", f"{corners.total_count} 個"),
        ("ヘアピン", f"{corners.hairpin_count} 個"),
    ]
    stat_svg = "\n".join(
        _stat_box(60 + index * 182, label, value)
        for index, (label, value) in enumerate(stats)
    )
    badge_svg = ""
    if badge is not None:
        badge_svg = (
            f'<rect x="800" y="48" width="340" height="64" rx="32" '
            f'fill="{_ACCENT}"/>'
            f'<text x="970" y="91" font-size="32" font-weight="bold" '
            f'text-anchor="middle" fill="#10222e">{escape(badge)}</text>'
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
峠とコーナーの記録</text>
{badge_svg}
{_plan_view(segment, corners)}
{_side_panel(segment)}
{stat_svg}
<text x="60" y="592" font-size="26" font-weight="bold" fill="{_ACCENT}">\
WRGD</text>
<text x="1140" y="592" font-size="22" text-anchor="end" fill="{_SUBTEXT}">\
{escape(VIEWER_URL)}</text>
</svg>
"""


def write_share_card(segment: RoadSegment, path: Path, title: str) -> Path:
    """シェアカードSVGをファイルに書き出す。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_share_card_svg(segment, title), encoding="utf-8")
    return path
