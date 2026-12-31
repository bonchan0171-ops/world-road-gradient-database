"""WRGD analysis utilities."""

from .climbing import analyze_climbing, estimate_approach_time_hours, wall_category
from .climbs import categorize_climb, climb_score, detect_climbs
from .corners import analyze_corners, categorize_corner, detect_corners
from .difficulty import calculate_difficulty
from .hike import analyze_hike, estimate_course_time_hours, format_course_time
from .orienteering import analyze_orienteering, load_gpx_orienteering_inputs
from .run import analyze_run, analyze_trail, effort_km, training_level
from .score import calculate_score
from .ski import analyze_ski, slope_level
from .statistics import calculate_statistics

__all__ = [
    "analyze_climbing",
    "estimate_approach_time_hours",
    "wall_category",
    "categorize_climb",
    "climb_score",
    "detect_climbs",
    "analyze_corners",
    "categorize_corner",
    "detect_corners",
    "calculate_difficulty",
    "analyze_hike",
    "analyze_orienteering",
    "load_gpx_orienteering_inputs",
    "estimate_course_time_hours",
    "format_course_time",
    "analyze_run",
    "analyze_trail",
    "effort_km",
    "training_level",
    "calculate_score",
    "analyze_ski",
    "slope_level",
    "calculate_statistics",
]
