"""SNS等に貼れるシェアカード画像（SVG）の生成。

解析結果を1枚のカードにまとめ、達成感のある形で共有できるようにする。
ブラウザ版ビューア（docs/viewer/index.html）のCanvas生成PNGと
同じ要素・同じ言い回しを使う。地図タイルは含めず、標高プロファイルと
数字で構成する。
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from wrgd.analysis.climbs import detect_climbs
from wrgd.analysis.corners import analyze_corners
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


def _profile_paths(segment: RoadSegment) -> tuple[str, list[str]]:
    """標高プロファイルの塗りつぶしパスと勾配色の線分を返す。"""
    left, top, width, height = 60.0, 180.0, 1080.0, 210.0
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
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{_gradient_color(gradient)}" stroke-width="5" '
            f'stroke-linecap="round"/>'
        )
    return area, segments


def _stat_box(x: float, label: str, value: str) -> str:
    """数値1件分の表示（ラベル＋大きな数字）を返す。"""
    return (
        f'<text x="{x:.0f}" y="478" font-size="26" fill="{_SUBTEXT}">'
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
        SVG文字列。距離・登った高さ・一番高い所・坂のキツさ（最大勾配）・
        コーナー数・ヘアピン数、峠の格付けバッジ（あれば）、
        標高プロファイル、WRGD名とビューアURLを含む。
    """
    if segment.point_count() < 2:
        raise ValueError("share card needs at least 2 points.")
    statistics = segment.statistics()
    corners = analyze_corners(segment.coordinates)
    badge = _climb_badge(segment)
    area, profile_lines = _profile_paths(segment)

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
font-family="'Hiragino Sans', 'Noto Sans JP', sans-serif">
<rect width="{CARD_WIDTH}" height="{CARD_HEIGHT}" fill="{_BG}"/>
<text x="60" y="92" font-size="54" font-weight="bold" fill="{_TEXT}">\
{escape(display_title)}</text>
<text x="60" y="140" font-size="28" fill="{_SUBTEXT}">\
峠とコーナーの記録</text>
{badge_svg}
<rect x="40" y="160" width="1120" height="250" rx="16" fill="{_PANEL}"/>
<path d="{area}" fill="#2ec4b6" fill-opacity="0.25"/>
{chr(10).join(profile_lines)}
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
