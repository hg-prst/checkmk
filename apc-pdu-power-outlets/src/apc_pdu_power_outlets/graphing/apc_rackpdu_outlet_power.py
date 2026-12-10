#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost - License: MIT
"""Graphs for check apc_rackpdu_outlet_power.

The check publishes Checkmk's builtin metrics ``power`` (W), ``current`` (A)
and ``energy`` (Wh). Those already have a unit and a perfometer. Do not register
``metric_`` or ``perfometer_`` objects for those names: an API metric replaces
the builtin metric site-wide, and an API perfometer is tried before the builtin
one for every service that has the metric.

``peak_power`` is not a builtin metric. It is defined here, in watts, and drawn
as a line on the power graph. Because that graph requires both ``power`` and
``peak_power``, it is used for this check and not for every other power service.

The current graph is the graph for the builtin ``current`` metric. It is not
used when ``battery_current`` is also present, so it does not add a second
current curve to the battery current graph.
"""

from cmk.graphing.v1 import Title
from cmk.graphing.v1.graphs import Graph, MinimalRange
from cmk.graphing.v1.metrics import AutoPrecision, Color, DecimalNotation, Metric, Unit

UNIT_WATT = Unit(DecimalNotation("W"), AutoPrecision(3))

metric_peak_power = Metric(
    name="peak_power",
    title=Title("Peak power"),
    unit=UNIT_WATT,
    color=Color.BROWN,
)

graph_apc_rackpdu_outlet_power = Graph(
    name="apc_rackpdu_outlet_power",
    title=Title("Power"),
    minimal_range=MinimalRange(0, 200),
    compound_lines=["power"],
    simple_lines=["peak_power"],
)

graph_apc_rackpdu_outlet_current = Graph(
    name="apc_rackpdu_outlet_current",
    title=Title("Current"),
    minimal_range=MinimalRange(0, 10),
    compound_lines=["current"],
    conflicting=["battery_current"],
)
