"""シェアカード（SVG）生成のテスト。"""

import math
import re
from pathlib import Path

import pytest

from wrgd.road.segment import RoadSegment
from wrgd.visualization.share_card import (
    VIEWER_URL,
    build_share_card_svg,
    write_share_card,
)


def _mountain_segment() -> RoadSegment:
    """つづら折りで登る合成ルート（峠とコーナーが検出される）。"""
    coordinates = []
    elevations = []
    for index in range(61):
        ratio = index / 60
        coordinates.append(
            (34.985 + 0.10 * ratio, 138.0 + 0.012 * math.sin(6.0 * math.pi * ratio))
        )
        elevations.append(400.0 + 380.0 * math.exp(-(((ratio - 0.5) / 0.2) ** 2)))
    distances = [300.0] * 60
    gradients = [
        (elevations[i + 1] - elevations[i]) / distances[i] * 100 for i in range(60)
    ]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=distances,
        gradients=gradients,
    )


def test_share_card_contains_key_numbers() -> None:
    """カードに主要数値・バッジ・URLが含まれる。"""
    segment = _mountain_segment()
    svg = build_share_card_svg(segment, "テスト峠")

    assert svg.startswith("<svg")
    assert 'width="1200"' in svg
    assert 'height="630"' in svg
    assert "テスト峠" in svg
    assert "峠とコーナーの記録" in svg
    # 距離 18.0 km（300m × 60区間）
    assert "18.0 km" in svg
    assert "登った高さ" in svg
    assert "一番高い所" in svg
    assert "坂のキツさ 最大" in svg
    assert "コーナー" in svg
    assert "ヘアピン" in svg
    assert "級・目安）" in svg  # カテゴリは副題に
    assert "%スケール！" in svg  # ツール比較バッジ
    assert "WRGD" in svg
    assert VIEWER_URL in svg
    # 鳥瞰図（標高で持ち上げた勾配色のリボン）が描かれている
    assert "斜め上から見た道の形" in svg
    assert 'class="north-arrow"' in svg
    assert svg.count('class="bird-segment"') == 60
    assert svg.count('class="bird-wall"') == 60
    assert svg.count('class="bird-ground"') == 60
    # 高さの強調倍率が明記されている
    assert "倍に強調" in svg
    # スタート・ゴール・一番高い所のマーカー
    assert "スタート" in svg
    assert "ゴール" in svg
    assert "一番高い所 780 m" in svg
    # 線の色の凡例（4色）
    assert "線の色＝坂のキツさ" in svg
    for label in ("ゆるやか", "そこそこ", "きつい", "とてもきつい"):
        assert label in svg
    assert svg.count('class="legend-swatch"') == 4


def test_share_card_escapes_title_and_truncates() -> None:
    """ルート名はエスケープされ、長すぎる場合は切り詰められる。"""
    segment = _mountain_segment()
    svg = build_share_card_svg(segment, "<script>" + "あ" * 40)
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg
    assert "…" in svg


def test_share_card_flat_route_has_no_badge() -> None:
    """平坦なルートでは峠バッジが付かない。"""
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(11)]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=[100.0] * 11,
        distances=[111.0] * 10,
        gradients=[0.0] * 10,
    )
    svg = build_share_card_svg(segment, "平坦ルート")
    assert "制覇" not in svg
    # 高低差がなければ強調の注記は出ない
    assert "倍に強調" not in svg
    assert "0 個" in svg  # コーナー・ヘアピンとも0


def test_share_card_requires_two_points() -> None:
    """点が1つだけではエラーになる。"""
    segment = RoadSegment(coordinates=[(35.0, 137.0)], elevations=[100.0])
    with pytest.raises(ValueError, match="at least 2 points"):
        build_share_card_svg(segment, "x")


def test_write_share_card(tmp_path: Path) -> None:
    """SVGファイルが書き出される（親ディレクトリも作られる）。"""
    path = write_share_card(_mountain_segment(), tmp_path / "sub" / "card.svg", "峠")
    assert path.is_file()
    assert path.read_text(encoding="utf-8").startswith("<svg")


def test_share_card_bird_view_stays_in_panel() -> None:
    """東西に長いルートでも鳥瞰図がパネル内に収まる。"""
    coordinates = [(35.0 + 0.01 * math.sin(i / 5), 137.0 + 0.01 * i) for i in range(41)]
    elevations = [100.0 + 10 * i for i in range(41)]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=[900.0] * 40,
        gradients=[1.1] * 40,
    )
    svg = build_share_card_svg(segment, "東西ルート")
    bird_lines = re.findall(
        r'class="bird-segment" x1="([\d.]+)" y1="([\d.]+)" '
        r'x2="([\d.]+)" y2="([\d.]+)"',
        svg,
    )
    assert len(bird_lines) == 40
    for x1, y1, x2, y2 in bird_lines:
        for x in (float(x1), float(x2)):
            assert 40 <= x <= 1160
        for y in (float(y1), float(y2)):
            assert 160 <= y <= 412


def test_share_card_marks_hairpin_corners() -> None:
    """ヘアピンの場所にリングが描かれる。"""
    # 往路と復路がほぼ重なる折り返しルート（ヘアピン検出用）。
    coordinates = [(35.0 + 0.001 * i, 137.0) for i in range(21)]
    coordinates += [(35.02 - 0.001 * i, 137.0005) for i in range(1, 21)]
    count = len(coordinates)
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=[100.0 + i for i in range(count)],
        distances=[111.0] * (count - 1),
        gradients=[0.9] * (count - 1),
    )
    svg = build_share_card_svg(segment, "折り返し")
    assert 'class="corner-marker"' in svg


def _climbing_segment() -> RoadSegment:
    """ゴールが一番高い所になる登りっぱなしのルート。"""
    coordinates = [(35.0 + 0.001 * i, 137.0 + 0.0005 * i) for i in range(21)]
    elevations = [100.0 + 25.0 * i for i in range(21)]
    return RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=[125.0] * 20,
        gradients=[20.0] * 20,
    )


def test_share_card_merges_goal_and_highest_labels() -> None:
    """ゴール＝一番高い所ならラベルは1つにまとまる。"""
    svg = build_share_card_svg(_climbing_segment(), "登りっぱなし")
    assert "ゴール・一番高い所 600 m" in svg
    # マーカーラベルはスタートと統合ラベルの2つだけ（縁取り含め2倍）。
    assert svg.count('class="marker-label"') == 4


def test_share_card_merges_start_and_goal_on_loop() -> None:
    """周回コースではスタート・ゴールが1つにまとまる。"""
    coordinates = [
        (
            35.0 + 0.01 * math.sin(2 * math.pi * i / 40),
            137.0 + 0.01 * math.cos(2 * math.pi * i / 40),
        )
        for i in range(41)
    ]
    elevations = [100.0 + 50.0 * math.sin(math.pi * i / 40) for i in range(41)]
    segment = RoadSegment(
        coordinates=coordinates,
        elevations=elevations,
        distances=[160.0] * 40,
        gradients=[0.0] * 40,
    )
    svg = build_share_card_svg(segment, "周回")
    assert "スタート・ゴール" in svg


def test_share_card_badge_font_fits_pill() -> None:
    """長い峠名のバッジでも文字がピル幅に収まるサイズになる。"""
    from wrgd.visualization.share_card import _badge_font_size, _text_width_units

    badge = "クロワ・ド・フェールの約33%スケール！"
    size = _badge_font_size(badge)
    assert _text_width_units(badge) * size <= 316
    # 短いバッジは最大サイズのまま。
    assert _badge_font_size("標高599m 登頂！") == 32
