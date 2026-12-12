"""Compatibility import facade for the split Vertex architecture.
Use vertex_bullish_engine, vertex_bearish_engine, and vertex_direction_coordinator directly.
"""
from vertex_direction_coordinator import (
    STRATEGY_ID,
    COORDINATOR_ID,
    default_coordinator_state,
    coordinate_direction_signals,
    analyze_usa_vertex_detection_split,
)
