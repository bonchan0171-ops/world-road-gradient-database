"""Command-line interface for WRGD."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import rasterio.errors

from wrgd.analysis.climbing import (
    DISCLAIMER as CLIMBING_DISCLAIMER,
)
from wrgd.analysis.climbing import analyze_climbing
from wrgd.analysis.climbs import detect_climbs
from wrgd.analysis.corners import analyze_corners
from wrgd.analysis.difficulty import calculate_difficulty
from wrgd.analysis.hike import analyze_hike, format_course_time
from wrgd.analysis.orienteering import (
    DISCLAIMER as ORIENTEERING_DISCLAIMER,
)
from wrgd.analysis.orienteering import (
    analyze_orienteering,
    format_duration,
    load_gpx_orienteering_inputs,
)
from wrgd.analysis.orienteering import (
    format_pace as format_orienteering_pace,
)
from wrgd.analysis.run import SLOPE_BANDS as RUN_SLOPE_BANDS
from wrgd.analysis.run import analyze_run, analyze_trail
from wrgd.analysis.score import calculate_score
from wrgd.analysis.ski import SLOPE_BANDS, analyze_ski
from wrgd.app import (
    analyze_network_route,
    load_route,
    print_report,
    to_builder_coordinates,
)
from wrgd.demo import demo_orienteering_summary, run_demo
from wrgd.depression import build_depression_grid, plan_grid
from wrgd.ekiden import (
    ATTRIBUTION as EKIDEN_ATTRIBUTION,
)
from wrgd.ekiden import (
    DISCLAIMER as EKIDEN_DISCLAIMER,
)
from wrgd.ekiden import (
    GRADIENT_BANDS,
    analyze_section,
    find_race,
    find_section,
    format_pace,
    format_time,
    hakone_fifth_section,
    load_races,
    parse_pace,
    simulate_section,
)
from wrgd.gelande import (
    ATTRIBUTION as GELANDE_ATTRIBUTION,
)
from wrgd.gelande import (
    analyze_course,
    find_resort,
    load_resorts,
)
from wrgd.io import (
    write_network_route_geojson,
    write_network_route_json,
    write_road_network_geojson,
    write_road_network_summary_json,
    write_road_network_topology_json,
)
from wrgd.io.csv_writer import write_csv
from wrgd.io.dem_fetch import bounds_for_coordinates, fetch_dem
from wrgd.io.dem_loader import DEMLoader
from wrgd.io.geojson_writer import GeoJSONWriter
from wrgd.io.gpkg_writer import GeoPackageWriter
from wrgd.io.gsi_dem import ATTRIBUTION as GSI_ATTRIBUTION
from wrgd.io.gsi_dem import DEPRESSION_LEVELS, GSIDEMLoader
from wrgd.io.json_writer import write_json
from wrgd.models.orienteering import OrienteeringSummary
from wrgd.network import (
    OSMReader,
    analyze_network_topology,
    summarize_road_network,
)
from wrgd.profile import ElevationProfile
from wrgd.rally import (
    ATTRIBUTION as RALLY_ATTRIBUTION,
)
from wrgd.rally import (
    DISCLAIMER as RALLY_DISCLAIMER,
)
from wrgd.rally import (
    analyze_stage,
    find_stage,
    load_stages,
)
from wrgd.recap import (
    FUJI_HEIGHT_M,
    TOKYO_TOWER_HEIGHT_M,
    build_recap,
    city_distance_label,
    load_activity,
)
from wrgd.recap import (
    PRIVACY_NOTE as RECAP_PRIVACY_NOTE,
)
from wrgd.road.builder import RoadSegmentBuilder
from wrgd.road.segment import RoadSegment
from wrgd.route_check import (
    ATTRIBUTION as ROUTE_ATTRIBUTION,
)
from wrgd.route_check import (
    DISCLAIMER as ROUTE_DISCLAIMER,
)
from wrgd.route_check import (
    RouteAssessment,
    RouteCheckClient,
    analyze_route,
    bridge_exclude_polygons,
    depression_exclude_polygons,
    haversine_m,
    rank_assessments,
    resample_points,
)
from wrgd.timeline import (
    PRIVACY_NOTE as TIMELINE_PRIVACY_NOTE,
)
from wrgd.timeline import (
    cumulative_ascent,
    filter_period,
    load_timeline,
    parse_time,
    summarize,
    thin_segments,
)
from wrgd.tour_climbs import format_tour_comparison
from wrgd.visualization.leaflet import export_leaflet_map
from wrgd.visualization.share_card import write_share_card
from wrgd.visualization.terrain_card import write_terrain_card

SUPPORTED_ROAD_TYPES = sorted(OSMReader.SUPPORTED_HIGHWAYS)


def run_map(args) -> None:
    output_path = Path(args.output)
    output_dir = output_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    geojson_path = output_dir / "segments.geojson"

    coordinates = load_route(Path(args.route))
    builder_coordinates = to_builder_coordinates(coordinates)

    dem_loader = DEMLoader(Path(args.dem))
    dem_loader.load()

    road_segment = RoadSegmentBuilder(dem_loader).build(builder_coordinates)

    writer = GeoJSONWriter(geojson_path)
    writer.write_segments(road_segment)

    export_leaflet_map(
        geojson_path=str(geojson_path),
        html_path=str(output_path),
    )

    print("WRGD Interactive Map")
    print("====================")
    print(f"Route    : {args.route}")
    print(f"DEM      : {args.dem}")
    print(f"Segments : {len(road_segment.segments)}")
    print(f"HTML     : {output_path}")


def print_climbs(road_segment: RoadSegment) -> None:
    """検出した登り区間の一覧を表示する。"""
    climbs = detect_climbs(road_segment)
    print()
    print("Climbs (category is an estimate):")
    if not climbs:
        print("  (none detected)")
        return
    for number, climb in enumerate(climbs, start=1):
        category = (
            "HC"
            if climb.category == "HC"
            else (
                f"Cat {climb.category}"
                if climb.category != "uncategorized"
                else "uncategorized"
            )
        )
        print(
            f"  {number}. start {climb.start_distance_m / 1000:.2f} km, "
            f"{climb.distance_m / 1000:.2f} km, "
            f"+{climb.elevation_gain_m:.0f} m, "
            f"avg {climb.average_gradient_pct:.1f} %, "
            f"max {climb.max_gradient_pct:.1f} %, {category}"
        )
        print(f"      {format_tour_comparison(climb)}")
    print(
        "  （ツール比較は目安。有名峠の数値は公開情報に基づく概略値で、"
        "規模は距離比と獲得標高比の幾何平均）"
    )


def print_corners(road_segment: RoadSegment) -> None:
    """コーナー集計（ライダー向け）を表示する。"""
    summary = analyze_corners(road_segment.coordinates)
    counts = summary.category_counts()
    print()
    print("Corners (category is an estimate):")
    print(
        f"  total {summary.total_count} "
        f"(left {summary.left_count}, right {summary.right_count}), "
        f"hairpins {summary.hairpin_count}, "
        f"sharp {counts['sharp']}, medium {counts['medium']}, "
        f"gentle {counts['gentle']}"
    )
    print(f"  winding: {summary.winding_per_km:.1f} corners/km")
    notable = [
        corner for corner in summary.corners if corner.category in ("sharp", "hairpin")
    ]
    for corner in notable[:20]:
        print(
            f"  {corner.category} {corner.direction} at "
            f"{corner.distance_m / 1000:.2f} km, "
            f"{corner.angle_deg:.0f} deg, radius ~{corner.radius_m:.0f} m"
        )
    if len(notable) > 20:
        print(f"  ... and {len(notable) - 20} more sharp/hairpin corners")


def print_hike(road_segment: RoadSegment) -> None:
    """山の記録（ハイカー向け）を表示する。判定・推定は目安。"""
    hike = analyze_hike(road_segment)
    print()
    print("山の記録（登頂判定・コースタイムは目安です）:")
    if hike.summit_reached:
        print(
            f"  登頂！ 標高{hike.summit_elevation_m:.0f} m"
            f"（{hike.summit_distance_m / 1000:.2f} km地点、"
            f"緯度{hike.summit_latitude:.5f}・経度{hike.summit_longitude:.5f}）"
        )
    else:
        print(
            f"  最高点 {hike.highest_elevation_m:.0f} m"
            f"（{hike.summit_distance_m / 1000:.2f} km地点）"
            " ※登って下る形ではないため登頂とは判定していません"
        )
    print(
        f"  距離 {hike.distance_m / 1000:.2f} km / "
        f"登った高さ {hike.ascent_m:.0f} m / "
        f"下った高さ {hike.descent_m:.0f} m / "
        f"最低点 {hike.lowest_elevation_m:.0f} m"
    )
    if hike.steepest_section is not None:
        steepest = hike.steepest_section
        print(
            f"  一番キツい登り: {steepest.start_distance_m / 1000:.2f} km地点から"
            f"{steepest.distance_m:.0f} mの間、"
            f"平均{steepest.average_gradient_pct:.1f} %の登り"
        )
    print(f"  急登区間（平均15 %以上）: {len(hike.steep_sections)} か所")
    print(
        f"  コースタイム目安: {format_course_time(hike.course_time_hours)}"
        "（平地4 km/h＋登り300 mごとに1時間、休憩なし）"
    )
    print(
        f"  登った高さは東京タワー（333 m）約{hike.tokyo_tower_count:.1f}個分"
        f"／富士山（3776 m）約{hike.fuji_count:.2f}個分"
    )


def print_ski(road_segment: RoadSegment) -> None:
    """滑走の記録（スキー／スノーボード向け）を表示する。判定・区分は目安。"""
    ski = analyze_ski(road_segment)
    print()
    print("滑走の記録（本数の判定・斜度の区分は目安です）:")
    if ski.run_count == 0:
        print("  滑走とみなせる下り区間が見つかりませんでした")
        return
    print(
        f"  滑走 {ski.run_count} 本（リフト等 {ski.lift_count} 回）/ "
        f"滑った距離 {ski.ski_distance_m / 1000:.2f} km / "
        f"滑り降りた高さ {ski.vertical_drop_m:.0f} m"
    )
    if ski.steepest_slope is not None:
        steepest = ski.steepest_slope
        print(
            f"  一番急だった斜面: {steepest.start_distance_m / 1000:.2f} km地点から"
            f"{steepest.distance_m:.0f} mの間、"
            f"平均斜度{steepest.average_angle_deg:.0f} 度"
            f"（勾配{steepest.average_gradient_pct:.0f} %、{steepest.level}の目安）"
        )
    shares = " / ".join(
        f"{band} {ski.slope_shares[band] * 100:.0f} %" for band in SLOPE_BANDS
    )
    print(f"  斜度分布（距離の割合）: {shares}")
    if ski.longest_run is not None:
        longest = ski.longest_run
        print(
            f"  一番長い1本: {longest.distance_m / 1000:.2f} km、"
            f"標高差 {longest.vertical_drop_m:.0f} m"
            f"（平均斜度{longest.average_angle_deg:.0f} 度）"
        )


def print_run(road_segment: RoadSegment) -> None:
    """坂道トレーニングの記録（ランナー向け）を表示する。評価・区分は目安。"""
    run = analyze_run(road_segment)
    print()
    print("坂道トレーニングの記録（評価・坂の区分は目安です）:")
    print(
        f"  距離 {run.distance_m / 1000:.2f} km / "
        f"累積登り {run.ascent_m:.0f} m / "
        f"累積下り {run.descent_m:.0f} m"
    )
    if run.steepest_climb is not None:
        steepest = run.steepest_climb
        print(
            f"  一番キツい坂: {steepest.start_distance_m / 1000:.2f} km地点から"
            f"{steepest.distance_m:.0f} mの間、"
            f"平均{steepest.average_gradient_pct:.1f} %の登り"
        )
    shares = " / ".join(
        f"{band} {run.slope_shares[band] * 100:.0f} %" for band in RUN_SLOPE_BANDS
    )
    print(f"  坂の分布（距離の割合）: {shares}")
    print(
        f"  坂道トレーニング評価: {run.training_level}"
        f"（1 kmあたり登り{run.ascent_per_km:.0f} m）"
    )
    print(f"  登った高さは東京タワー（333 m）約{run.tokyo_tower_count:.1f}個分")


def print_trail(road_segment: RoadSegment) -> None:
    """トレイルランの記録を表示する。山モードと違い累積標高と
    エフォートkmが主役。"""
    trail = analyze_trail(road_segment)
    print()
    print("トレイルランの記録:")
    print(
        f"  距離 {trail.distance_m / 1000:.2f} km / "
        f"累積標高（登り） {trail.ascent_m:.0f} m / "
        f"累積下り {trail.descent_m:.0f} m"
    )
    print(
        f"  エフォートkm {trail.effort_km:.1f} km"
        "（距離＋累積標高÷100、トレイルランニングで一般的な実質距離）"
    )
    print(
        f"  最高点 {trail.highest_elevation_m:.0f} m"
        f"（{trail.highest_distance_m / 1000:.2f} km地点）"
    )
    if trail.steepest_climb is not None:
        steepest = trail.steepest_climb
        print(
            f"  一番キツい登り: {steepest.start_distance_m / 1000:.2f} km地点から"
            f"{steepest.distance_m:.0f} mの間、"
            f"平均{steepest.average_gradient_pct:.1f} %の登り"
        )
    if trail.steepest_descent is not None:
        descent = trail.steepest_descent
        print(
            f"  一番急な下り（脚に来る下り）: "
            f"{descent.start_distance_m / 1000:.2f} km地点から"
            f"{descent.distance_m:.0f} mの間、"
            f"平均{abs(descent.average_gradient_pct):.1f} %の下り"
        )


def print_climbing(road_segment: RoadSegment) -> None:
    """クライミングの記録（アプローチと岩壁）を表示する。推定・目安。"""
    climbing = analyze_climbing(road_segment)
    print()
    print("クライミングの記録（アプローチと岩壁の推定）:")
    print(
        f"  アプローチ: 距離 {climbing.approach_distance_m / 1000:.2f} km / "
        f"累積登り {climbing.approach_ascent_m:.0f} m / "
        f"累積下り {climbing.approach_descent_m:.0f} m"
    )
    if climbing.approach_steepest is not None:
        steepest = climbing.approach_steepest
        print(
            f"  アプローチで一番キツい所: "
            f"{steepest.start_distance_m / 1000:.2f} km地点から"
            f"{steepest.distance_m:.0f} mの間、"
            f"平均{steepest.average_gradient_pct:.1f} %の登り"
        )
    print(
        f"  アプローチ所要時間目安: "
        f"{format_course_time(climbing.approach_time_hours)}"
        "（平地3 km/h＋登り300 mごとに1時間、休憩なし）"
    )
    if climbing.wall is None:
        print(
            "  岩壁とみなせる急な区間（勾配100 %以上の登りが連続し"
            "標高差5 m以上）が見つかりませんでした"
        )
    else:
        wall = climbing.wall
        print(
            f"  岩壁（推定）: {wall.start_distance_m / 1000:.2f} km地点から、"
            f"高さ {wall.height_m:.0f} m / 水平距離 "
            f"{wall.horizontal_distance_m:.0f} m / 傾き約{wall.angle_deg:.0f} 度"
            f"（{wall.category}の目安）"
        )
        print(
            f"  壁の高さは東京タワー（333 m）約"
            f"{climbing.wall_tokyo_tower_count:.2f}個分"
        )
    print(f"  注意: {CLIMBING_DISCLAIMER}")


def print_orienteering(summary: OrienteeringSummary) -> None:
    """オリエンテーリングの振り返りを表示する（試算）。"""
    print()
    print("オリエンテーリングの記録（試算）:")
    line = (
        f"  走った距離 {summary.distance_m / 1000:.2f} km / "
        f"累積登り {summary.ascent_m:.0f} m / "
        f"累積下り {summary.descent_m:.0f} m"
    )
    if summary.duration_s is not None:
        line += f" / 所要時間 {format_duration(summary.duration_s)}"
    if summary.pace_s_per_km is not None:
        line += f" / 平均ペース {format_orienteering_pace(summary.pace_s_per_km)}"
    print(line)
    if not summary.legs:
        print(
            "  コントロール（GPXのウェイポイント）がないため、"
            "レッグ解析はしていません（全体集計のみ）。"
        )
    else:
        print(
            f"  コントロール {summary.control_count} 個 / "
            f"{len(summary.legs)} レッグ / "
            f"直線距離の合計 {summary.straight_distance_m / 1000:.2f} km"
            + (
                f" / 全体の迂回率 ×{summary.overall_detour_ratio:.2f}"
                if summary.overall_detour_ratio is not None
                else ""
            )
        )
        for leg in summary.legs:
            leg_line = (
                f"  レッグ{leg.index} {leg.from_name}→{leg.to_name}: "
                f"直線 {leg.straight_distance_m:.0f} m / "
                f"走行 {leg.run_distance_m:.0f} m"
            )
            if leg.detour_ratio is not None:
                leg_line += f" / 迂回率 ×{leg.detour_ratio:.2f}"
            leg_line += f" / 登り {leg.ascent_m:.0f} m"
            if leg.duration_s is not None:
                leg_line += f" / {format_duration(leg.duration_s)}"
            if leg.pace_s_per_km is not None:
                leg_line += f" / {format_orienteering_pace(leg.pace_s_per_km)}"
            print(leg_line)
        if summary.most_detoured_leg is not None:
            leg = summary.most_detoured_leg
            print(
                f"  一番迂回したレッグ: レッグ{leg.index} "
                f"{leg.from_name}→{leg.to_name}"
                f"（迂回率 ×{leg.detour_ratio:.2f}）"
            )
        if summary.toughest_leg is not None:
            leg = summary.toughest_leg
            print(
                f"  一番キツかったレッグ: レッグ{leg.index} "
                f"{leg.from_name}→{leg.to_name}"
                f"（1 kmあたり登り{leg.climb_per_km:.0f} m、目安）"
            )
    print(f"  注意: {ORIENTEERING_DISCLAIMER}")


def run_gelande(args: argparse.Namespace) -> None:
    """ゲレンデ下調べ: ゲレンデとコースの一覧、斜度の解析を表示する。"""
    if args.resort is None:
        print("ゲレンデ下調べ（対象ゲレンデ）:")
        for resort in load_resorts():
            print(
                f"  {resort.resort_id:8s} {resort.name}"
                f"（{len(resort.courses)}コース）"
            )
        print("使い方: wrgd gelande --resort happo [--course コース名]")
        print(GELANDE_ATTRIBUTION)
        return
    resort = find_resort(args.resort)
    if resort is None:
        print(f"Error: ゲレンデが見つかりません: {args.resort}")
        return
    if args.course is None:
        print(f"{resort.name} のコース（{len(resort.courses)}コース）:")
        for course in resort.courses:
            difficulty = course.difficulty or "-"
            print(f"  {course.name}（OSM難易度: {difficulty}）")
        print(GELANDE_ATTRIBUTION)
        return
    course = next((c for c in resort.courses if c.name == args.course), None)
    if course is None:
        print(f"Error: コースが見つかりません: {args.course}")
        return
    print("Downloading GSI elevation tiles (cached)...")
    loader = GSIDEMLoader(args.dem_cache)
    coordinates = [point for line in course.lines for point in line]
    loader.prepare(coordinates)
    slope = analyze_course(course, loader.get_elevation)
    print(f"{resort.name} / {course.name}（斜度の区分は目安です）")
    print(f"  距離      : {slope.distance_m / 1000:.2f} km")
    print(f"  標高差    : {slope.drop_m:.0f} m")
    print(f"  平均斜度  : {slope.average_angle_deg:.0f} 度")
    print(
        f"  一番急な斜面: 約100 m平均で{slope.steepest_angle_deg:.0f} 度"
        f"（{slope.level}の目安）"
    )
    print(f"  標高データ: {loader.source_label}（{loader.tile_count}タイル）")
    print(f"出典  : {GSI_ATTRIBUTION}")
    print(GELANDE_ATTRIBUTION)


def _print_route_assessment(index: int, assessment: RouteAssessment, mode: str) -> None:
    candidate = assessment.candidate
    minutes = candidate.duration_sec / 60.0
    print(
        f"候補{index}: 距離 {candidate.distance_m / 1000:.2f} km / "
        f"徒歩目安 約{minutes:.0f} 分 / 累積登り {assessment.ascent_m:.0f} m / "
        f"累積下り {assessment.descent_m:.0f} m"
    )
    print(
        f"  一番急な坂: {assessment.steepest_distance_m / 1000:.2f} km地点付近、"
        f"約100 m平均で{assessment.steepest_gradient_pct:.1f} %"
    )
    print(
        f"  坂の割合: 5 %以下 {assessment.gentle_share * 100:.0f} % / "
        f"約8.3 %超 {assessment.steep_share * 100:.0f} %"
        "（歩道・傾斜路の整備基準を目安にした区分です）"
    )
    if assessment.bridges is None:
        print("  橋: 照合できませんでした（不明）")
    else:
        print(f"  橋: {len(assessment.bridges)} か所")
        for bridge in assessment.bridges:
            name = bridge.name or "名前不明の橋"
            print(
                f"    - {bridge.distance_m / 1000:.2f} km地点 {name}"
                f"（約{bridge.length_m:.0f} m）"
            )
    if assessment.steps_count is None:
        print("  階段: 照合できませんでした（不明）")
    else:
        print(f"  階段: {assessment.steps_count} 区間（OSM登録分）")
    if assessment.low_spot_source == "depression":
        print(
            "  水がたまりやすいかもしれない窪地（地形からの推定）: "
            f"{len(assessment.low_spots)} か所"
        )
        for spot in assessment.low_spots:
            print(
                f"    - {spot.distance_m / 1000:.2f} km地点 "
                f"標高約{spot.elevation_m:.1f} m"
                f"（窪地の深さの目安 約{spot.depth_m:.1f} m）"
            )
    else:
        print(
            "  低い区間（冠水しやすい可能性の目安・推定）: "
            f"{len(assessment.low_spots)} か所"
        )
        for spot in assessment.low_spots:
            print(
                f"    - {spot.distance_m / 1000:.2f} km地点 "
                f"標高約{spot.elevation_m:.1f} m"
                f"（周囲より約{spot.depth_m:.1f} m低い）"
            )
    if mode == "wheelchair" and assessment.steep_share > 0:
        print("  ※ 約8.3 %超の区間があります。現地の状況を確認してください。")


def run_route_check(args: argparse.Namespace) -> None:
    """帰宅/避難ルート確認・車椅子/ベビーカールートの下調べを表示する。"""
    print(ROUTE_DISCLAIMER)
    client = RouteCheckClient()
    avoid_depressions = getattr(args, "avoid_depressions", False)
    try:
        start = client.resolve_place(args.from_place)
        goal = client.resolve_place(args.to_place, near=start)
        print(f"出発地: {start.name}（{start.lat:.5f}, {start.lon:.5f}）")
        print(f"目的地: {goal.name}（{goal.lat:.5f}, {goal.lon:.5f}）")
        if haversine_m((start.lat, start.lon), (goal.lat, goal.lon)) > 50_000:
            raise RuntimeError(
                "出発地と目的地が50 km以上離れています。同名の場所を"
                "取り違えている可能性があるため、地名に市名を付けるか"
                "「緯度,経度」で指定してください。"
            )
        title = (
            "車椅子/ベビーカールート（緩やかな順）"
            if args.mode == "wheelchair"
            else "帰宅/避難ルート確認（橋・窪地が少ない順）"
        )
        print(f"{title}: {args.from_place} → {args.to_place}")
        print("Downloading GSI elevation tiles (cached)...")
        loader = GSIDEMLoader(args.dem_cache)
        depression_loader = GSIDEMLoader(
            args.dem_cache, levels=DEPRESSION_LEVELS, max_tiles=1024
        )

        def assess(candidates):
            """候補を評価する。窪地グリッドが作れなければ従来判定を使う。"""
            sampled = [resample_points(list(c.points)) for c in candidates]
            all_points = [point for points in sampled for point in points]
            loader.prepare(all_points)
            grid = None
            try:
                planned = plan_grid(all_points)
                depression_loader.prepare(
                    planned.boundary_points() + all_points,
                    require_finite=False,
                )
                grid = build_depression_grid(
                    all_points, depression_loader.get_elevation
                )
            except (ValueError, RuntimeError):
                grid = None
            assessments = []
            for candidate, points in zip(candidates, sampled):
                elevations = [loader.get_elevation(lat, lon) for lat, lon in points]
                matched = client.fetch_bridges_and_steps(candidate)
                bridges, steps = matched if matched else (None, None)
                assessments.append(
                    analyze_route(
                        candidate,
                        points,
                        elevations,
                        bridges,
                        steps,
                        depression_grid=grid,
                    )
                )
            return assessments, grid

        candidates = client.fetch_routes(start, goal, args.mode)
        exclude_polygons: list = []
        if args.avoid_bridges:
            first = client.fetch_bridges_and_steps(candidates[0])
            bridges = first[0] if first else []
            if bridges:
                print(
                    f"橋を避けるため、最初の候補の橋{len(bridges)}か所を"
                    "除外して再検索します。"
                )
                exclude_polygons += bridge_exclude_polygons(bridges)
            else:
                print("最初の候補に橋が見つからないため、そのまま表示します。")
        if avoid_depressions:
            initial, _grid = assess(candidates)
            best = rank_assessments(initial, args.mode)[0]
            if best.low_spots:
                label = "窪地" if best.low_spot_source == "depression" else "低い区間"
                print(
                    f"{label}を避けるため、おすすめ候補の{label}"
                    f"{len(best.low_spots)}か所を除外して再検索します。"
                )
                exclude_polygons += depression_exclude_polygons(list(best.low_spots))
            else:
                print("おすすめ候補に窪地が見つからないため、そのまま表示します。")
        if exclude_polygons:
            candidates = client.fetch_routes(
                start, goal, args.mode, exclude_polygons=exclude_polygons
            )
        assessments, grid = assess(candidates)
        for index, assessment in enumerate(
            rank_assessments(assessments, args.mode), start=1
        ):
            _print_route_assessment(index, assessment, args.mode)
        print(f"標高データ: {loader.source_label}（{loader.tile_count}タイル）")
        if grid is not None:
            print(
                f"窪地判定: {depression_loader.source_label}を"
                f"約{grid.spacing_m:.0f} m間隔のグリッドで取得し、"
                "水がたまる窪地を推定（地形のみ）"
            )
        else:
            print("窪地判定: グリッドを取得できないため従来の低い区間判定を使用")
        print(f"出典  : {GSI_ATTRIBUTION}")
        print(ROUTE_ATTRIBUTION)
    except (ValueError, RuntimeError) as error:
        print(f"Error: {error}")


def run_ekiden(args: argparse.Namespace) -> None:
    """駅伝コース下調べと山登り5区シミュレーターを表示する。"""
    if args.pace is not None:
        section = hakone_fifth_section()
        try:
            pace = parse_pace(args.pace)
            result = simulate_section(section, pace)
        except ValueError as error:
            print(f"Error: {error}")
            return
        print("山登り5区シミュレーター（箱根駅伝5区 小田原→芦ノ湖、目安）")
        print(f"  平地ペース: {format_pace(result.flat_pace_sec_per_km)}")
        print(
            f"  試算タイム: {format_time(result.total_time_sec)}"
            f"（概略線{result.distance_m / 1000:.1f} km、"
            f"累積登り約{result.ascent_m:.0f} m）"
        )
        print(
            f"  一番遅い1km: {result.slowest_km} km目"
            f"（{format_pace(result.slowest_pace_sec_per_km)}）"
        )
        print("  1kmラップ:")
        for index, split in enumerate(result.km_splits_sec, start=1):
            print(f"    {index:2d} km: {format_time(split)}")
        print(
            "  推定モデル: Minetti et al. (2002) の勾配-エネルギーコスト式。"
            "風・気温・体調などで実際のタイムは変わります。"
        )
        print(EKIDEN_DISCLAIMER)
        print(EKIDEN_ATTRIBUTION)
        return
    if args.race is None:
        print("駅伝コース下調べ（対象大会）:")
        for race in load_races():
            total_km = sum(s.official_km for s in race.sections)
            print(
                f"  {race.race_id:14s} {race.name}"
                f"（{len(race.sections)}区間・公式{total_km:.1f} km）"
            )
        print("使い方: wrgd ekiden --race hakone [--section 5区]")
        print("山登り5区シミュレーター: wrgd ekiden --pace 4:30")
        print(EKIDEN_DISCLAIMER)
        print(EKIDEN_ATTRIBUTION)
        return
    race = find_race(args.race)
    if race is None:
        print(f"Error: 大会が見つかりません: {args.race}")
        return
    if args.section is None:
        print(f"{race.name} の区間（格付けは目安です）:")
        for section in race.sections:
            analysis = analyze_section(section)
            print(
                f"  {section.name} {section.start}→{section.goal}"
                f" 公式{section.official_km:.1f} km"
                f" 累積登り約{analysis.ascent_m:.0f} m"
                f" 格付け{analysis.category}"
            )
        print(EKIDEN_DISCLAIMER)
        print(EKIDEN_ATTRIBUTION)
        return
    section = find_section(race, args.section)
    if section is None:
        print(f"Error: 区間が見つかりません: {args.section}")
        return
    analysis = analyze_section(section)
    print(f"{race.name} {section.name} {section.start}→{section.goal}（推定）")
    print(
        f"  距離      : 公式{analysis.official_km:.1f} km"
        f"（概略線{analysis.distance_m / 1000:.1f} km）"
    )
    print(
        f"  累積登り/下り: 約{analysis.ascent_m:.0f} m / "
        f"約{analysis.descent_m:.0f} m"
    )
    print(
        f"  標高      : 約{analysis.min_elevation_m:.0f}〜"
        f"{analysis.max_elevation_m:.0f} m"
    )
    print(
        f"  一番キツい坂: {analysis.steepest_at_m / 1000:.1f} km地点付近、"
        f"約300 m平均で{analysis.steepest_gradient_pct:.1f} %"
    )
    bands = " / ".join(
        f"{label} {share * 100:.0f}%"
        for (label, _limit), share in zip(
            GRADIENT_BANDS, analysis.band_shares, strict=True
        )
    )
    print(f"  勾配分布  : {bands}")
    print(f"  格付け    : {analysis.category}（目安、公式ではありません）")
    print(EKIDEN_DISCLAIMER)
    print(EKIDEN_ATTRIBUTION)


def run_rally(args: argparse.Namespace) -> None:
    """ラリーコース下調べ: SS一覧と坂・コーナー解析を表示する。"""
    if args.stage is None:
        print("ラリーコース下調べ（収録ステージ、格付けは目安です）:")
        for stage in load_stages():
            analysis = analyze_stage(stage)
            print(
                f"  {stage.stage_id:12s} {stage.rally} {stage.name}"
                f"（{stage.surface}、公式{stage.official_km:.2f} km、"
                f"コーナー{analysis.corner_count}個、"
                f"キツさ{analysis.grade}）"
            )
        print("使い方: wrgd rally --stage turini")
        print(RALLY_DISCLAIMER)
        print(RALLY_ATTRIBUTION)
        return
    stage = find_stage(args.stage)
    if stage is None:
        print(f"Error: ステージが見つかりません: {args.stage}")
        return
    analysis = analyze_stage(stage)
    print(f"{stage.rally} {stage.name}（{stage.country}、推定）")
    print(f"  {stage.description}")
    print(f"  路面        : {stage.surface}")
    print(f"  区間        : {stage.start} → {stage.goal}")
    print(
        f"  距離        : 公式{analysis.official_km:.2f} km"
        f"（概略線{analysis.distance_m / 1000:.1f} km）"
    )
    print(f"  公式距離の出典: {stage.reference}")
    print(
        f"  累積登り/下り: 約{analysis.ascent_m:.0f} m / "
        f"約{analysis.descent_m:.0f} m"
    )
    print(
        f"  標高        : 約{analysis.min_elevation_m:.0f}〜"
        f"{analysis.max_elevation_m:.0f} m"
    )
    print(
        f"  一番キツい坂: {analysis.steepest_at_m / 1000:.1f} km地点付近、"
        f"約300 m平均で{analysis.steepest_gradient_pct:.1f} %"
    )
    bands = " / ".join(
        f"{label} {share * 100:.0f}%"
        for (label, _limit), share in zip(
            GRADIENT_BANDS, analysis.band_shares, strict=True
        )
    )
    print(f"  勾配分布    : {bands}")
    print(
        f"  コーナー    : {analysis.corner_count} 個"
        f"（ヘアピン{analysis.hairpin_count}個、"
        f"左{analysis.left_count}/右{analysis.right_count}、"
        f"ワインディング度{analysis.winding_per_km:.1f} 個/km）"
    )
    print(
        f"  クレスト    : 約{analysis.crest_count} か所"
        "（跳ねるかもしれない起伏の推定）"
    )
    print(
        f"  キツさ格付け: {analysis.grade}"
        f"（スコア{analysis.grade_score:.1f}、目安、公式ではありません）"
    )
    print(f"  標高データ  : {stage.elevation_source}")
    print(RALLY_DISCLAIMER)
    print(RALLY_ATTRIBUTION)


def run_timeline(args: argparse.Namespace) -> None:
    """Googleマップ タイムライン履歴を取り込んで集計する。"""
    path = Path(args.file)
    if not path.exists():
        print(f"Error: timeline file not found: {path}")
        return
    try:
        data = load_timeline(path)
        start = parse_time(args.date_from) if args.date_from else None
        end = parse_time(args.date_to) if args.date_to else None
        if args.date_from and start is None:
            print("Error: --from は YYYY-MM-DD 形式で指定してください。")
            return
        if args.date_to and end is None:
            print("Error: --to は YYYY-MM-DD 形式で指定してください。")
            return
        if end is not None:
            end = end.replace(hour=23, minute=59, second=59)
        data = filter_period(data, start, end)
        if not data.segments:
            print("指定期間に移動経路がありませんでした。")
            return
        summary = summarize(data)
        print("Googleマップ タイムライン履歴")
        print(f"形式        : {summary.format_name}")
        if summary.start and summary.end:
            print(f"期間        : {summary.start.date()} 〜 {summary.end.date()}")
        print(f"移動日数    : {summary.active_days} 日")
        print(f"経路のまとまり: {summary.segment_count} 件")
        print(f"滞在の記録  : {summary.visit_count} 件（場所は表示しません）")
        print(f"総距離      : {summary.distance_m / 1000:.1f} km")
        print(f"経路点      : {summary.point_count} 点")
        if args.dem:
            segments = thin_segments(data.segments, max_points=5000)
            coordinates = [
                (point.latitude, point.longitude)
                for segment in segments
                for point in segment
            ]
            if args.dem == "gsi":
                print(
                    "注意: 標高タイル取得のため、経路の座標範囲が"
                    "国土地理院のサーバーへ送られます。"
                )
                gsi_loader = GSIDEMLoader(args.dem_cache)
                gsi_loader.prepare(coordinates)
                dem_loader: DEMLoader | GSIDEMLoader = gsi_loader
                print(f"標高データ  : {gsi_loader.source_label}")
                print(f"出典        : {GSI_ATTRIBUTION}")
            else:
                file_loader = DEMLoader(Path(args.dem))
                file_loader.load()
                dem_loader = file_loader
            ascent = descent = 0.0
            for segment in segments:
                elevations = [
                    dem_loader.get_elevation(point.latitude, point.longitude)
                    for point in segment
                ]
                seg_ascent, seg_descent = cumulative_ascent(elevations)
                ascent += seg_ascent
                descent += seg_descent
            print(f"累積登り    : {ascent:.0f} m（推定）")
            print(f"累積下り    : {descent:.0f} m（推定）")
        print(f"プライバシー: {TIMELINE_PRIVACY_NOTE}")
    except (ValueError, RuntimeError, rasterio.errors.RasterioIOError) as error:
        print(f"Error: {error}")


def run_recap(args: argparse.Namespace) -> None:
    """複数GPX＋タイムライン履歴をまとめて年間ふりかえりを集計する。"""
    paths = [Path(name) for name in args.files]
    missing = [path for path in paths if not path.exists()]
    if missing:
        for path in missing:
            print(f"Error: file not found: {path}")
        return
    try:
        activities = [load_activity(path) for path in paths]
        elevation_fn = None
        if args.dem:
            if args.dem == "gsi":
                print(
                    "注意: 標高タイル取得のため、経路の座標範囲が"
                    "国土地理院のサーバーへ送られます。"
                )
                gsi_loader = GSIDEMLoader(args.dem_cache)
                coordinates = [
                    (point.latitude, point.longitude)
                    for activity in activities
                    for segment in activity.segments
                    for point in segment
                    if point.elevation_m is None
                ]
                if coordinates:
                    gsi_loader.prepare(coordinates)
                print(f"標高データ  : {gsi_loader.source_label}")
                print(f"出典        : {GSI_ATTRIBUTION}")
                elevation_fn = gsi_loader.get_elevation
            else:
                file_loader = DEMLoader(Path(args.dem))
                file_loader.load()
                elevation_fn = file_loader.get_elevation
        recap = build_recap(activities, year=args.year, elevation_fn=elevation_fn)
        title = f"{args.year}年のふりかえり" if args.year else "活動のふりかえり"
        print(title)
        print(f"ファイル    : {recap.file_count} 件（GPX {recap.gpx_file_count} 件）")
        print(f"活動日数    : {recap.active_days} 日")
        distance_km = recap.distance_m / 1000.0
        city = city_distance_label(distance_km)
        print(f"総距離      : {distance_km:.1f} km" + (f"（{city}）" if city else ""))
        if recap.has_elevation:
            print(f"累積登り    : {recap.ascent_m:.0f} m（推定）")
            print(
                f"  富士山 {recap.ascent_m / FUJI_HEIGHT_M:.1f} 個分 / "
                f"東京タワー {recap.ascent_m / TOKYO_TOWER_HEIGHT_M:.1f} 個分"
            )
            print(f"累積下り    : {recap.descent_m:.0f} m（推定）")
            if recap.highest_m is not None:
                print(f"最高到達点  : {recap.highest_m:.0f} m")
            if recap.steepest_gradient_percent is not None:
                print(
                    "一番キツい坂: "
                    f"約300m平均 {recap.steepest_gradient_percent:.1f}%（推定）"
                )
        else:
            print("累積登り    : 標高データがありません（--dem 指定で推定できます）")
        if recap.gpx_file_count:
            print(
                f"コーナー    : {recap.corner_count} 個"
                f"（うちヘアピン {recap.hairpin_count} 個、GPX分・推定）"
            )
        if recap.titles:
            print(f"称号（目安）: {' / '.join(recap.titles)}")
        if recap.months:
            print("月別内訳    :")
            for month in recap.months:
                print(
                    f"  {month.month:2d}月: {month.distance_m / 1000:.1f} km / "
                    f"登り {month.ascent_m:.0f} m / {month.active_days} 日"
                )
        if recap.timeless_points:
            print(
                f"注意: 時刻の無い点 {recap.timeless_points} 点は"
                "年の絞り込みで除外しました。"
            )
        print("換算・称号は楽しむための目安で、公式の格付けではありません。")
        print(f"プライバシー: {RECAP_PRIVACY_NOTE}")
    except (ValueError, RuntimeError, rasterio.errors.RasterioIOError) as error:
        print(f"Error: {error}")


def run_demo_command(args: argparse.Namespace) -> None:
    """合成データによるゼロセットアップデモを実行する。"""
    result = run_demo(
        Path(args.output_dir),
        card_path=args.share_card,
        mode=args.mode,
        terrain_card_path=args.terrain_card,
    )
    statistics = result.segment.statistics()
    difficulty = calculate_difficulty(statistics)
    score = calculate_score(statistics)

    print("WRGD Demo (synthetic data)")
    print("==========================")
    print("No input files needed: route and DEM are generated synthetically.")
    print(f"Points: {result.segment.point_count()}")
    print_report(result.segment)
    print(f"Difficulty        : {difficulty.name}")
    print(f"Difficulty Level  : {difficulty.level}")
    print(f"Evaluation Score  : {score:.1f}")
    if args.mode == "hike":
        print_hike(result.segment)
    elif args.mode in ("ski", "snowboard"):
        print_ski(result.segment)
    elif args.mode == "run":
        print_run(result.segment)
    elif args.mode == "trail":
        print_trail(result.segment)
    elif args.mode == "orienteering":
        print_orienteering(demo_orienteering_summary(result.segment))
    elif args.mode == "climbing":
        print_climbing(result.segment)
    else:
        print_climbs(result.segment)
        print_corners(result.segment)
    print()
    print(f"Elevation profile : {result.profile_path}")
    print(f"Segments GeoJSON  : {result.geojson_path}")
    print(f"Gradient map      : {result.map_path}")
    print(f"Share card (SVG)  : {result.card_path}")
    if result.terrain_card_path is not None:
        print(f"Terrain card      : {result.terrain_card_path}")


def run_network(args: argparse.Namespace) -> None:
    """Load and analyze an OSM road network or route."""
    network_file = Path(args.network)

    has_start_node = args.start_node is not None
    has_end_node = args.end_node is not None

    if has_start_node != has_end_node:
        print("Error: --start-node and --end-node must be specified together.")
        return

    route_mode = has_start_node and has_end_node
    if route_mode and args.topology_json:
        print("Error: --topology-json is only available in Network-only mode.")
        return

    has_route_filters = (
        args.avoid_bridges or args.avoid_tunnels or args.road_types is not None
    )
    if not route_mode and has_route_filters:
        print("Error: Network Route filters require --start-node and --end-node.")
        return
    if not route_mode and args.csv:
        print("Error: --csv is not available in Network-only mode.")
        return

    if route_mode and args.dem is None:
        print("Error: --dem is required for Network Route mode.")
        return

    if route_mode and args.output is None:
        print("Error: --output is required for Network Route mode.")
        return

    if not network_file.exists():
        print(f"Error: network file not found: {network_file}")
        return

    try:
        network = OSMReader(network_file).read()
        dem_loader: DEMLoader | None = None

        if args.dem:
            dem_file = Path(args.dem)
            if not dem_file.exists():
                print(f"Error: DEM file not found: {dem_file}")
                return

            dem_loader = DEMLoader(dem_file)
            dem_loader.load()
            network.apply_elevation(dem_loader)
        else:
            network.apply_elevation()

        if route_mode:
            path = network.shortest_route(
                args.start_node,
                args.end_node,
                avoid_bridges=args.avoid_bridges,
                avoid_tunnels=args.avoid_tunnels,
                allowed_road_types=args.road_types,
            )
            if path is None:
                print("Error: no route found between the specified nodes.")
                return

            if dem_loader is None:
                print("Error: --dem is required for Network Route mode.")
                return

            analysis = analyze_network_route(network, path, dem_loader)
            summary = analysis.summary
            statistics = analysis.statistics

            if args.csv or args.json:
                difficulty = calculate_difficulty(statistics)
                score = calculate_score(statistics)

                if args.csv:
                    write_csv(
                        statistics,
                        Path(args.csv),
                        difficulty=difficulty,
                        score=score,
                    )

                if args.json:
                    write_network_route_json(
                        analysis,
                        Path(args.json),
                        difficulty=difficulty,
                        score=score,
                    )

            write_network_route_geojson(
                network,
                path,
                analysis,
                Path(args.output),
            )
            print("WRGD Network Route")
            print(f"Network: {network_file}")
            print(f"Start  : {args.start_node}")
            print(f"End    : {args.end_node}")
            print("Route summary")
            print(f"distance: {summary.distance:.1f} m")
            print(f"edge_count: {summary.edge_count}")
            print(f"bridge_count: {summary.bridge_count}")
            print(f"tunnel_count: {summary.tunnel_count}")
            print(f"road_type_counts: {summary.road_type_counts}")
            print("Road statistics")
            print(f"distance: {statistics.distance:.1f} m")
            print(f"ascent: {statistics.ascent:.1f} m")
            print(f"descent: {statistics.descent:.1f} m")
            print(f"highest_elevation: {statistics.highest_elevation:.1f} m")
            print(f"lowest_elevation: {statistics.lowest_elevation:.1f} m")
            print(f"max_gradient: {statistics.max_gradient:.2f} %")
            print(f"average_gradient: {statistics.average_gradient:.2f} %")
            print(f"average_curvature: {statistics.average_curvature:.6f}")
            print(f"max_curvature: {statistics.max_curvature:.6f}")
            print(f"min_radius: {statistics.min_radius:.1f} m")
            print(f"average_radius: {statistics.average_radius}")
            print(f"sharp_curve_count: {statistics.sharp_curve_count}")
            print(f"Output : {args.output}")
            return

        print("WRGD Road Network")
        print(f"Network: {network_file}")
        print(f"Nodes: {network.node_count()}")
        print(f"Edges: {network.edge_count()}")
        summary = summarize_road_network(network)
        print("Road Network Summary")
        print(f"node_count: {summary.node_count}")
        print(f"edge_count: {summary.edge_count}")
        print(f"total_distance: {summary.total_distance:.1f} m")
        print(f"road_type_counts: {summary.road_type_counts}")
        print(f"road_type_distances: {summary.road_type_distances}")
        print(f"bridge_edge_count: {summary.bridge_edge_count}")
        print(f"tunnel_edge_count: {summary.tunnel_edge_count}")
        print(f"oneway_edge_count: {summary.oneway_edge_count}")
        if args.output:
            output_path = Path(args.output)
            write_road_network_geojson(network, output_path)
            print(f"GeoJSON: {output_path}")
        if args.json:
            output_path = Path(args.json)
            write_road_network_summary_json(summary, output_path)
            print(f"JSON: {output_path}")
        if args.topology_json:
            topology_summary = analyze_network_topology(network)
            output_path = Path(args.topology_json)
            write_road_network_topology_json(topology_summary, output_path)
            print("Road Network Topology")
            print(f"component_count: {topology_summary.component_count}")
            print(f"isolated_node_count: {len(topology_summary.isolated_node_ids)}")
            print(f"dead_end_node_count: {len(topology_summary.dead_end_node_ids)}")
            print(
                "intersection_candidate_count: "
                f"{len(topology_summary.intersection_node_ids)}"
            )
            print(f"Topology JSON: {output_path}")
    except (
        KeyError,
        ValueError,
        RuntimeError,
        rasterio.errors.RasterioIOError,
    ) as error:
        print(f"Error: {error}")


def write_interactive_outputs(
    road_segment,
    output_dir: Path,
    difficulty,
    score: float,
) -> None:
    """Write the segment GeoJSON and interactive map to a directory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    geojson_path = output_dir / "segments.geojson"
    html_path = output_dir / "interactive_map.html"

    GeoJSONWriter(geojson_path).write_segments(
        road_segment,
        difficulty=difficulty,
        score=score,
    )
    export_leaflet_map(
        geojson_path=str(geojson_path),
        html_path=str(html_path),
    )


def main() -> None:
    """Run the WRGD command-line interface."""

    parser = argparse.ArgumentParser(
        prog="wrgd",
        description="World Road Geometry Database",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )
    analyze = subparsers.add_parser(
        "analyze",
        help="Analyze a route",
    )

    input_group = analyze.add_mutually_exclusive_group(required=True)
    input_group.add_argument(
        "--route",
        help="Route file (.gpx or .geojson)",
    )
    input_group.add_argument(
        "--network",
        help="OSM road network file (.osm)",
    )

    analyze.add_argument(
        "--start-node",
        type=int,
        help="Start node ID for Network Route mode",
    )

    analyze.add_argument(
        "--end-node",
        type=int,
        help="End node ID for Network Route mode",
    )

    analyze.add_argument(
        "--avoid-bridges",
        action="store_true",
        help="Exclude bridge edges from Network Route mode",
    )

    analyze.add_argument(
        "--avoid-tunnels",
        action="store_true",
        help="Exclude tunnel edges from Network Route mode",
    )

    analyze.add_argument(
        "--road-types",
        nargs="+",
        choices=SUPPORTED_ROAD_TYPES,
        metavar="TYPE",
        help="Restrict Network Route mode to these OSM highway types",
    )

    analyze.add_argument(
        "--dem",
        help=(
            "DEM file (.tif), 'auto' to download Copernicus DEM GLO-30 "
            "tiles, or 'gsi' to use GSI (Geospatial Information Authority "
            "of Japan) elevation tiles (DEM1A about 1 m where available); "
            "required with --route"
        ),
    )

    analyze.add_argument(
        "--dem-cache",
        type=Path,
        default=Path.home() / ".cache" / "wrgd" / "dem",
        help="Cache directory for --dem auto/gsi (default: ~/.cache/wrgd/dem)",
    )

    analyze.add_argument(
        "--csv",
        help="Optional output CSV path for road statistics",
    )

    analyze.add_argument(
        "--json",
        help=(
            "Optional JSON output path for RoadStatistics (--route), "
            "Network Summary (network-only), or Full Analysis (Network Route)"
        ),
    )

    analyze.add_argument(
        "--topology-json",
        help=(
            "Optional output JSON path for physical topology analysis "
            "(--network only)"
        ),
    )

    analyze.add_argument(
        "--output",
        help=(
            "PNG output for --route or GeoJSON output for --network "
            "(required in Network Route mode)"
        ),
    )

    analyze.add_argument(
        "--interactive",
        type=Path,
        help="Optional directory for interactive map outputs",
    )

    analyze.add_argument(
        "--share-card",
        type=Path,
        help="Optional SVG share-card output path (--route only)",
    )

    analyze.add_argument(
        "--terrain-card",
        type=Path,
        help=(
            "Optional terrain-card output path (.svg or .png; hillshade "
            "terrain with the route, legend, scale bar and attribution; "
            "--route only)"
        ),
    )

    analyze.add_argument(
        "--terrain-card-hide-location",
        action="store_true",
        help="Hide the title and coordinates on the terrain card",
    )

    analyze.add_argument(
        "--mode",
        choices=[
            "road",
            "hike",
            "ski",
            "snowboard",
            "run",
            "trail",
            "orienteering",
            "climbing",
        ],
        default="road",
        help=(
            "'hike' for a hiker's mountain record (summit check, steep "
            "sections, course-time estimate), 'ski'/'snowboard' for a run "
            "record (run count, steepest slope in degrees), 'run' for a "
            "runner's hill-training record, 'trail' for a trail-running "
            "record (cumulative ascent and effort km), 'orienteering' "
            "for a leg-by-leg review (GPX waypoints as controls, detour "
            "ratio per leg), 'climbing' for a rock-climbing "
            "record (approach and estimated wall height/angle); default "
            "'road' (climbs and corners)"
        ),
    )

    analyze.add_argument(
        "--gpkg",
        type=Path,
        help="Optional output GeoPackage path for road segments",
    )

    map_parser = subparsers.add_parser(
        "map",
        help="Generate interactive Leaflet map",
    )

    map_parser.add_argument("--route", required=True)
    map_parser.add_argument("--dem", required=True)
    map_parser.add_argument(
        "--output",
        default="output/gradient_map.html",
        help="Output HTML path",
    )

    gelande_parser = subparsers.add_parser(
        "gelande",
        help="ゲレンデ下調べ: 有名ゲレンデのコース斜度を調べる",
    )
    gelande_parser.add_argument(
        "--resort",
        help="ゲレンデIDまたは名前（省略で一覧表示）",
    )
    gelande_parser.add_argument(
        "--course",
        help="コース名（指定すると国土地理院標高タイルで斜度を解析）",
    )
    gelande_parser.add_argument(
        "--dem-cache",
        type=Path,
        default=Path.home() / ".cache" / "wrgd" / "dem",
        help="Cache directory for GSI tiles (default: ~/.cache/wrgd/dem)",
    )

    route_parser = subparsers.add_parser(
        "route",
        help="帰宅/避難ルート確認・車椅子/ベビーカールートの下調べ",
    )
    route_parser.add_argument(
        "--from",
        dest="from_place",
        required=True,
        help="出発地（地名または「緯度,経度」）",
    )
    route_parser.add_argument(
        "--to",
        dest="to_place",
        required=True,
        help="目的地（地名または「緯度,経度」）",
    )
    route_parser.add_argument(
        "--mode",
        choices=["evac", "wheelchair"],
        default="evac",
        help="evac=帰宅/避難、wheelchair=車椅子/ベビーカー",
    )
    route_parser.add_argument(
        "--avoid-bridges",
        action="store_true",
        help="最初の候補の橋を除外して再検索する",
    )
    route_parser.add_argument(
        "--avoid-depressions",
        action="store_true",
        help="おすすめ候補の窪地（水がたまりやすい箇所の推定）を除外して再検索する",
    )
    route_parser.add_argument(
        "--dem-cache",
        type=Path,
        default=Path.home() / ".cache" / "wrgd" / "dem",
        help="Cache directory for GSI tiles (default: ~/.cache/wrgd/dem)",
    )

    timeline_parser = subparsers.add_parser(
        "timeline",
        help="Googleマップ タイムライン履歴を取り込んで集計する",
    )
    timeline_parser.add_argument(
        "file",
        help="Timeline.json / location-history.json / Records.json 等",
    )
    timeline_parser.add_argument("--from", dest="date_from", help="開始日 YYYY-MM-DD")
    timeline_parser.add_argument("--to", dest="date_to", help="終了日 YYYY-MM-DD")
    timeline_parser.add_argument(
        "--dem",
        help=(
            "坂解析用のDEM（'gsi' または .tif）。指定した時だけ標高を"
            "取得します。'gsi' では座標範囲が国土地理院へ送られます"
        ),
    )
    timeline_parser.add_argument(
        "--dem-cache",
        type=Path,
        default=Path.home() / ".cache" / "wrgd" / "dem",
        help="Cache directory for GSI tiles (default: ~/.cache/wrgd/dem)",
    )

    recap_parser = subparsers.add_parser(
        "recap",
        help="複数GPX＋タイムライン履歴の年間ふりかえりを集計する",
    )
    recap_parser.add_argument(
        "files",
        nargs="+",
        help="GPXファイルとタイムライン履歴JSON（複数指定可）",
    )
    recap_parser.add_argument(
        "--year",
        type=int,
        help="集計する年（例: 2026。省略で全期間）",
    )
    recap_parser.add_argument(
        "--dem",
        help=(
            "標高の無い点への補完用DEM（'gsi' または .tif）。指定した時"
            "だけ標高を取得します。'gsi' では座標範囲が国土地理院へ"
            "送られます"
        ),
    )
    recap_parser.add_argument(
        "--dem-cache",
        type=Path,
        default=Path.home() / ".cache" / "wrgd" / "dem",
        help="Cache directory for GSI tiles (default: ~/.cache/wrgd/dem)",
    )

    ekiden_parser = subparsers.add_parser(
        "ekiden",
        help="駅伝コース下調べと山登り5区シミュレーター",
    )
    ekiden_parser.add_argument(
        "--race",
        help="大会IDまたは名前（省略で一覧表示。例: hakone）",
    )
    ekiden_parser.add_argument(
        "--section",
        help="区間名（例: 5区。指定すると坂を解析）",
    )
    ekiden_parser.add_argument(
        "--pace",
        help="平地ペース（例: 4:30）。箱根5区のタイムを試算する",
    )

    rally_parser = subparsers.add_parser(
        "rally",
        help="ラリーコース下調べ: 有名SSの坂・コーナー・起伏を調べる",
    )
    rally_parser.add_argument(
        "--stage",
        help="ステージIDまたは名前（省略で一覧表示。例: turini）",
    )

    demo_parser = subparsers.add_parser(
        "demo",
        help="Run a zero-setup demo with synthetic data (no input files needed)",
    )
    demo_parser.add_argument(
        "--share-card",
        type=Path,
        help="SVG share-card path (default: <output-dir>/share_card.svg)",
    )
    demo_parser.add_argument(
        "--terrain-card",
        type=Path,
        help="Terrain-card path (.svg or .png, synthetic terrain)",
    )

    demo_parser.add_argument(
        "--mode",
        choices=[
            "road",
            "hike",
            "ski",
            "snowboard",
            "run",
            "trail",
            "orienteering",
            "climbing",
        ],
        default="road",
        help=(
            "'hike' for a mountain record, 'ski'/'snowboard' for a run "
            "record, 'run' for hill training, 'trail' for trail running"
        ),
    )
    demo_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output/demo"),
        help="Directory for demo outputs (default: output/demo)",
    )

    argv = sys.argv[1:]
    # 後方互換: 先頭がオプションなら analyze 扱い。ただし単独の
    # -h/--help はサブコマンド一覧を表示する。
    if argv and argv[0].startswith("-") and argv not in (["-h"], ["--help"]):
        argv = ["analyze", *argv]

    args = parser.parse_args(argv)

    if args.command == "map":
        run_map(args)
        return

    if args.command == "demo":
        run_demo_command(args)
        return

    if args.command == "gelande":
        run_gelande(args)
        return

    if args.command == "route":
        run_route_check(args)
        return

    if args.command == "timeline":
        run_timeline(args)
        return

    if args.command == "ekiden":
        run_ekiden(args)
        return

    if args.command == "rally":
        run_rally(args)
        return

    if args.command == "recap":
        run_recap(args)
        return

    if args.topology_json and not args.network:
        print("Error: --topology-json requires --network in Network-only mode.")
        return

    if args.route and (
        args.avoid_bridges or args.avoid_tunnels or args.road_types is not None
    ):
        print("Error: Network Route filters cannot be used with --route.")
        return

    if (
        args.mode
        in ("hike", "ski", "snowboard", "run", "trail", "orienteering", "climbing")
        and args.network
    ):
        print(f"Error: --mode {args.mode} is only available with --route.")
        return

    if args.share_card and args.network:
        print("Error: --share-card is only available with --route.")
        return

    if args.terrain_card and args.network:
        print("Error: --terrain-card is only available with --route.")
        return

    if args.network:
        run_network(args)
        return

    if args.dem is None:
        parser.error("--dem is required with --route")

    route_file = Path(args.route)
    dem_file = Path(args.dem)

    if not route_file.exists():
        print(f"Error: route file not found: {route_file}")
        return

    if route_file.suffix.lower() not in {".gpx", ".geojson"}:
        print(
            "Error: unsupported route format: "
            f"{route_file.suffix or 'no extension'}; supported formats: GPX, GeoJSON"
        )
        return

    if args.dem not in ("auto", "gsi") and not dem_file.exists():
        print(f"Error: DEM file not found: {dem_file}")
        return

    try:
        coordinates = load_route(route_file)
        builder_coordinates = to_builder_coordinates(coordinates)

        dem_label = str(dem_file)
        if args.dem == "auto":
            print("Downloading Copernicus DEM GLO-30 tiles (cached)...")
            dem_file = fetch_dem(
                bounds_for_coordinates(builder_coordinates),
                args.dem_cache,
            )
            dem_label = str(dem_file)

        dem_loader: DEMLoader | GSIDEMLoader
        if args.dem == "gsi":
            print("Downloading GSI elevation tiles (cached)...")
            gsi_loader = GSIDEMLoader(args.dem_cache)
            gsi_loader.prepare(builder_coordinates)
            dem_loader = gsi_loader
            dem_label = (
                f"GSI elevation tiles: {gsi_loader.source_label} "
                f"({gsi_loader.tile_count} tiles)"
            )
        else:
            file_loader = DEMLoader(dem_file)
            file_loader.load()
            dem_loader = file_loader

        road_segment = RoadSegmentBuilder(dem_loader).build(builder_coordinates)
        orienteering_summary = None
        if args.mode == "orienteering":
            controls, times = (
                load_gpx_orienteering_inputs(route_file)
                if route_file.suffix.lower() == ".gpx"
                else ([], [])
            )
            orienteering_summary = analyze_orienteering(
                road_segment, controls=controls, times=times
            )
        statistics = road_segment.statistics()
        difficulty = calculate_difficulty(statistics)
        score = calculate_score(statistics)

        if args.csv:
            write_csv(
                statistics,
                Path(args.csv),
                difficulty=difficulty,
                score=score,
            )

        if args.json:
            write_json(
                statistics,
                Path(args.json),
                difficulty=difficulty,
                score=score,
            )

        if args.output:
            ElevationProfile(road_segment).save_image(Path(args.output))

        if args.interactive:
            write_interactive_outputs(
                road_segment,
                args.interactive,
                difficulty,
                score,
            )

        if args.gpkg:
            args.gpkg.parent.mkdir(parents=True, exist_ok=True)
            GeoPackageWriter(args.gpkg).write_segments(
                road_segment,
                difficulty=difficulty,
                score=int(score),
            )

        print("WRGD CLI")
        print(f"Route : {route_file}")
        print(f"DEM   : {dem_label}")
        if args.dem == "gsi":
            print(f"出典  : {GSI_ATTRIBUTION}")
        print(f"Points: {len(coordinates)}")
        print_report(road_segment)

        print(f"Difficulty        : {difficulty.name}")
        print(f"Difficulty Level  : {difficulty.level}")
        print(f"Evaluation Score  : {score:.1f}")
        if args.mode == "hike":
            print_hike(road_segment)
        elif args.mode in ("ski", "snowboard"):
            print_ski(road_segment)
        elif args.mode == "run":
            print_run(road_segment)
        elif args.mode == "trail":
            print_trail(road_segment)
        elif args.mode == "orienteering":
            assert orienteering_summary is not None
            print_orienteering(orienteering_summary)
        elif args.mode == "climbing":
            print_climbing(road_segment)
        else:
            print_climbs(road_segment)
            print_corners(road_segment)
        if args.share_card:
            write_share_card(
                road_segment,
                args.share_card,
                route_file.stem,
                mode=args.mode,
                orienteering=orienteering_summary,
            )
            print(f"Share card (SVG)  : {args.share_card}")
        if args.terrain_card:
            if args.dem == "gsi":
                attribution = GSI_ATTRIBUTION
            elif args.dem == "auto":
                attribution = "Copernicus DEM GLO-30"
            elif args.terrain_card_hide_location:
                attribution = "DEMファイル"
            else:
                attribution = f"DEMファイル（{dem_file.name}）"
            write_terrain_card(
                road_segment,
                args.terrain_card,
                route_file.stem,
                dem_loader.get_elevation,
                attribution=attribution,
                hide_location=args.terrain_card_hide_location,
            )
            print(f"Terrain card      : {args.terrain_card}")
    except (ValueError, RuntimeError, rasterio.errors.RasterioIOError) as error:
        print(f"Error: {error}")


if __name__ == "__main__":
    main()
