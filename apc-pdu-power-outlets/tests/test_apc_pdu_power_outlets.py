#!/usr/bin/env python3
"""Parse, discovery and check tests for apc_rackpdu_outlet_power.

Needs the Checkmk 2.4 plugin API (a source checkout is enough):

    git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
    pip install pydantic
    python3 tests/test_apc_pdu_power_outlets.py
"""

import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMK_SRC = Path(os.environ.get("CMK_SRC", "/tmp/cmk"))
for pkg in ("cmk-agent-based", "cmk-rulesets", "cmk-graphing"):
    sys.path.insert(0, str(CMK_SRC / "packages" / pkg))
sys.path.append(str(CMK_SRC))


def _load(name: str, relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent = _load(
    "apc_rackpdu_outlet_power_agent",
    "src/apc_pdu_power_outlets/agent_based/apc_rackpdu_outlet_power.py",
)
graphing = _load(
    "apc_rackpdu_outlet_power_graphing",
    "src/apc_pdu_power_outlets/graphing/apc_rackpdu_outlet_power.py",
)

from cmk.agent_based.v2 import Metric, Result, State  # noqa: E402


def _metered(index, module, name, number, load, current, power, peak, energy):
    return [
        str(index),
        str(module),
        name,
        str(number),
        str(load),
        str(current),
        str(power),
        str(peak),
        str(energy),
    ]


def _switched(index, module, name, number, switch, pending):
    return [str(index), str(module), name, str(number), str(switch), str(pending)]


# Two PDU modules. Outlet numbers restart on each module, the way a daisy chain does.
# Currents are tenths of an ampere, energy is tenths of a kilowatt-hour, power is watts.
METERED = [
    _metered(1, 1, "Server A", 1, 2, 6, 123, 200, 456),
    _metered(3, 1, "Spare", 12, 3, 100, 1800, 1900, 20),
    _metered(2, 1, "", 2, 2, 0, 0, 0, 10),
    _metered(4, 2, "Server B", 1, 4, 160, 2500, 2600, 80),
]
SWITCHED = [
    _switched(1, 1, "Server A", 1, 2, 2),
    _switched(3, 1, "Spare", 12, 1, 2),
    _switched(4, 2, "Server B", 1, 2, 3),
]
SAMPLE = [METERED, SWITCHED]


class ParseDiscoverCheckTest(unittest.TestCase):
    def setUp(self):
        self.section = agent.parse_apc_rackpdu_outlet_power(SAMPLE)
        self.assertIsNotNone(self.section)

    def test_parse_scales_and_joins_the_switched_table(self):
        self.assertEqual(set(self.section), {"1", "2", "3", "4"})
        server = self.section["1"]
        self.assertEqual(server.module, "1")
        self.assertEqual(server.number, "1")
        self.assertEqual(server.name, "Server A")
        self.assertEqual(server.power_raw, 123)
        self.assertEqual(server.current_raw, 6)
        self.assertEqual(server.energy_raw, 456)
        self.assertEqual(server.switch_state, 2)
        self.assertEqual(self.section["3"].switch_state, 1)
        self.assertEqual(self.section["4"].command_pending, 3)
        self.assertIsNone(self.section["2"].switch_state)
        self.assertIsNone(agent.parse_apc_rackpdu_outlet_power([[], SWITCHED]))
        self.assertIsNone(agent.parse_apc_rackpdu_outlet_power([]))

    def test_negative_readings_are_absent(self):
        section = agent.parse_apc_rackpdu_outlet_power([
            [_metered(1, 1, "Dead", 1, 2, -1, -1, -1, -1)],
            [],
        ])
        outlet = section["1"]
        self.assertIsNone(outlet.current_raw)
        self.assertIsNone(outlet.power_raw)
        self.assertIsNone(outlet.peak_raw)
        self.assertIsNone(outlet.energy_raw)

    def test_discovery_names_are_port_numbers_without_the_outlet_name(self):
        services = list(
            agent.discover_apc_rackpdu_outlet_power(agent.DISCOVERY_DEFAULT_PARAMETERS, self.section)
        )
        # Module 1 outlet 1 and module 2 outlet 1 share the item. Daisy chains are not renamed apart.
        self.assertEqual(
            [(service.item, service.parameters["snmp_index"]) for service in services],
            [
                ("Meter Outlet Port 1", "1"),
                ("Meter Outlet Port 2", "2"),
                ("Meter Outlet Port 12", "3"),
                ("Meter Outlet Port 1", "4"),
            ],
        )
        self.assertTrue(all("Server" not in service.item and "Spare" not in service.item for service in services))

    def test_single_module_uses_the_outlet_number_only(self):
        section = agent.parse_apc_rackpdu_outlet_power([
            [
                _metered(1, 1, "Server A", 1, 2, 6, 123, 200, 456),
                _metered(2, 1, "", 12, 2, 0, 0, 0, 0),
            ],
            [],
        ])
        items = [
            service.item
            for service in agent.discover_apc_rackpdu_outlet_power(
                agent.DISCOVERY_DEFAULT_PARAMETERS, section
            )
        ]
        self.assertEqual(items, ["Meter Outlet Port 1", "Meter Outlet Port 12"])

    def test_discovery_can_skip_zero_power_and_unnamed_outlets(self):
        zero = [
            service.item
            for service in agent.discover_apc_rackpdu_outlet_power(
                {"skip_zero_power": True}, self.section
            )
        ]
        self.assertEqual(zero, ["Meter Outlet Port 1", "Meter Outlet Port 12", "Meter Outlet Port 1"])

        unnamed = [
            service.item
            for service in agent.discover_apc_rackpdu_outlet_power(
                {"skip_unnamed": True}, self.section
            )
        ]
        self.assertNotIn("Meter Outlet Port 2", unnamed)
        self.assertIn("Meter Outlet Port 1", unnamed)
        self.assertIn("Meter Outlet Port 12", unnamed)

    def test_discovery_can_skip_switched_off_outlets(self):
        # Outlet index 3 (port 12) is switched off. Index 2 has no switched row. Index 1 is on.
        default = [
            service.item
            for service in agent.discover_apc_rackpdu_outlet_power(
                agent.DISCOVERY_DEFAULT_PARAMETERS, self.section
            )
        ]
        self.assertIn("Meter Outlet Port 12", default)
        self.assertIn("Meter Outlet Port 2", default)

        skipped = [
            service.item
            for service in agent.discover_apc_rackpdu_outlet_power(
                {"skip_switched_off": True}, self.section
            )
        ]
        self.assertNotIn("Meter Outlet Port 12", skipped)
        self.assertIn("Meter Outlet Port 1", skipped)
        # No switched status: still discovered.
        self.assertIn("Meter Outlet Port 2", skipped)

    def test_summary_scales_current_and_energy(self):
        params = {**agent.CHECK_DEFAULT_PARAMETERS, "snmp_index": "1"}
        summaries, metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power("Meter Outlet Port 1", params, self.section)
        )
        self.assertEqual(
            [item.summary for item in summaries],
            ["Server A", "Power: 123 W", "Current: 0.6 A", "Energy: 45.6 kWh"],
        )
        self.assertTrue(all(item.state is State.OK for item in summaries))
        by_name = {metric.name: metric for metric in metrics}
        self.assertEqual(by_name["power"].value, 123.0)
        self.assertAlmostEqual(by_name["current"].value, 0.6)
        self.assertEqual(by_name["energy"].value, 45600.0)
        self.assertEqual(by_name["peak_power"].value, 200.0)
        self.assertEqual(by_name["power"].levels, (None, None))

        unnamed = agent.parse_apc_rackpdu_outlet_power([
            [_metered(2, 1, "", 2, 2, 0, 0, 0, 10)],
            [],
        ])
        blank, _metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power(
                "Meter Outlet Port 2", agent.CHECK_DEFAULT_PARAMETERS, unnamed
            )
        )
        self.assertEqual(
            [item.summary for item in blank],
            ["Power: 0 W", "Current: 0.0 A", "Energy: 1.0 kWh"],
        )

    def test_upper_power_level_and_device_near_overload(self):
        params = {
            **agent.CHECK_DEFAULT_PARAMETERS,
            "snmp_index": "3",
            "power_levels_upper": ("fixed", (1500.0, 2000.0)),
        }
        summaries, metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power("Meter Outlet Port 12", params, self.section)
        )
        power = next(item for item in summaries if item.summary.startswith("Power:"))
        self.assertEqual(power.state, State.WARN)
        self.assertIn("warn/crit at", power.summary)
        self.assertIn("1500 W/2000 W", power.summary)
        alarm = next(item for item in summaries if item.summary == "Near overload")
        self.assertEqual(alarm.state, State.WARN)
        self.assertEqual(metrics_by_name(metrics)["power"].levels, (1500.0, 2000.0))

    def test_overload_is_critical_and_unknown_switch_command_is_warning(self):
        params = {**agent.CHECK_DEFAULT_PARAMETERS, "snmp_index": "4"}
        summaries, _metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power("Meter Outlet Port 1", params, self.section)
        )
        by_summary = {item.summary: item.state for item in summaries}
        self.assertEqual(by_summary["Server B"], State.OK)
        self.assertEqual(by_summary["Power: 2500 W"], State.OK)
        self.assertEqual(by_summary["Current: 16.0 A"], State.OK)
        self.assertEqual(by_summary["Energy: 8.0 kWh"], State.OK)
        self.assertEqual(by_summary["Overload"], State.CRIT)
        self.assertEqual(by_summary["Switch command state unknown"], State.WARN)

    def test_lower_current_level(self):
        params = {
            **agent.CHECK_DEFAULT_PARAMETERS,
            "snmp_index": "1",
            "current_levels_lower": ("fixed", (1.0, 0.5)),
        }
        summaries, _metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power("Meter Outlet Port 1", params, self.section)
        )
        current = next(item for item in summaries if item.summary.startswith("Current:"))
        # 0.6 A is below the warning of 1.0 A and not below the critical of 0.5 A.
        self.assertEqual(current.state, State.WARN)
        self.assertIn("warn/crit below", current.summary)

    def test_missing_outlet_is_unknown_and_item_name_finds_the_row(self):
        (result,) = [
            item
            for item in agent.check_apc_rackpdu_outlet_power(
                "Meter Outlet Port 99",
                {**agent.CHECK_DEFAULT_PARAMETERS, "snmp_index": "99"},
                self.section,
            )
            if isinstance(item, Result) and item.summary
        ]
        self.assertEqual(result.state, State.UNKNOWN)
        self.assertIn("disappeared", result.summary)

        # Port 12 is unique in the sample, so the item alone finds the row.
        summaries, metrics = _summaries_and_metrics(
            agent.check_apc_rackpdu_outlet_power(
                "Meter Outlet Port 12", agent.CHECK_DEFAULT_PARAMETERS, self.section
            )
        )
        self.assertEqual(summaries[0].summary, "Spare")
        self.assertEqual(summaries[1].summary, "Power: 1800 W")
        self.assertEqual(metrics_by_name(metrics)["power"].value, 1800.0)

        # Two modules both have outlet 1, so the item alone is ambiguous.
        (ambiguous,) = [
            item
            for item in agent.check_apc_rackpdu_outlet_power(
                "Meter Outlet Port 1", agent.CHECK_DEFAULT_PARAMETERS, self.section
            )
            if isinstance(item, Result) and item.summary
        ]
        self.assertEqual(ambiguous.state, State.UNKNOWN)

    def test_no_reading_is_unknown(self):
        section = agent.parse_apc_rackpdu_outlet_power([
            [_metered(1, 1, "Dead", 1, 2, -1, -1, -1, -1)],
            [],
        ])
        results = [
            item
            for item in agent.check_apc_rackpdu_outlet_power(
                "Meter Outlet Port 1", agent.CHECK_DEFAULT_PARAMETERS, section
            )
            if isinstance(item, Result) and item.summary
        ]
        self.assertEqual(results[0].summary, "Dead")
        unknown = next(item for item in results if item.state is State.UNKNOWN)
        self.assertIn("No power", unknown.summary)

    def test_detect_targets_apc_pdus_and_the_metered_columns(self):
        detect = agent.snmp_section_apc_rackpdu_outlet_power.detect
        clauses = [tuple(clause) for clause in detect]
        self.assertIn(
            (".1.3.6.1.2.1.1.2.0", r"\.1\.3\.6\.1\.4\.1\.318\.1\.3\.4\.5.*", True),
            clauses[0],
        )
        for clause in clauses:
            oids = [oid for oid, _pattern, _expected in clause]
            self.assertIn(".1.3.6.1.4.1.318.1.1.26.9.3.0", oids)
        patterns = [pattern for clause in clauses for _oid, pattern, _expected in clause]
        self.assertTrue(any("rPDU" in pattern for pattern in patterns))

        metered, switched = agent.snmp_section_apc_rackpdu_outlet_power.fetch
        self.assertEqual(metered.base, ".1.3.6.1.4.1.318.1.1.26.9.4.3.1")
        self.assertEqual(switched.base, ".1.3.6.1.4.1.318.1.1.26.9.2.3.1")
        self.assertEqual(
            [oid.column for oid in metered.oids],
            [0, "2", "3", "4", "5", "6", "7", "8", "11"],
        )
        self.assertEqual(agent.check_plugin_apc_rackpdu_outlet_power.name, "apc_rackpdu_outlet_power")
        self.assertEqual(agent.check_plugin_apc_rackpdu_outlet_power.service_name, "%s")

    def test_graphs_use_builtin_metrics_and_define_peak_power(self):
        self.assertEqual(graphing.graph_apc_rackpdu_outlet_power.compound_lines, ["power"])
        self.assertEqual(graphing.graph_apc_rackpdu_outlet_power.simple_lines, ["peak_power"])
        self.assertEqual(graphing.graph_apc_rackpdu_outlet_current.compound_lines, ["current"])
        self.assertIn("battery_current", graphing.graph_apc_rackpdu_outlet_current.conflicting)
        self.assertEqual(graphing.metric_peak_power.name, "peak_power")
        self.assertEqual(graphing.metric_peak_power.unit.notation.symbol, "W")
        registered = [
            name
            for name in vars(graphing)
            if name.startswith(("metric_", "graph_", "perfometer_"))
        ]
        self.assertEqual(
            sorted(registered),
            [
                "graph_apc_rackpdu_outlet_current",
                "graph_apc_rackpdu_outlet_power",
                "metric_peak_power",
            ],
        )


def _summaries_and_metrics(items):
    results = list(items)
    summaries = [item for item in results if isinstance(item, Result) and item.summary]
    metrics = [item for item in results if isinstance(item, Metric)]
    return summaries, metrics


def metrics_by_name(metrics):
    return {metric.name: metric for metric in metrics}


if __name__ == "__main__":
    unittest.main(verbosity=2)
