"""
WRGD data models.
"""

from .climb import Climb
from .coordinate import Coordinate
from .corner import Corner, CornerSummary
from .difficulty import DifficultyLevel
from .hike import HikeSummary, SteepSection
from .network_edge import NetworkEdge
from .network_node import NetworkNode
from .network_path import NetworkPath
from .network_route_analysis import NetworkRouteAnalysis
from .road_network_summary import RoadNetworkSummary
from .road_network_topology_summary import RoadNetworkTopologySummary
from .road_statistics import RoadStatistics
from .ski import SkiRun, SkiSummary, SlopeSection

__all__ = [
    "Climb",
    "Coordinate",
    "Corner",
    "CornerSummary",
    "DifficultyLevel",
    "HikeSummary",
    "SteepSection",
    "NetworkEdge",
    "NetworkNode",
    "NetworkPath",
    "NetworkRouteAnalysis",
    "RoadNetworkSummary",
    "RoadNetworkTopologySummary",
    "RoadStatistics",
    "SkiRun",
    "SkiSummary",
    "SlopeSection",
]
