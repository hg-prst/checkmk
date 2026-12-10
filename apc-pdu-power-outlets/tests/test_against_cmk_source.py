#!/usr/bin/env python3
"""Validate the plug-ins and the built .mkp against a Checkmk 2.4 source checkout.

Needs a checkout of https://github.com/Checkmk/checkmk (branch 2.4.0) and pydantic:
    git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
    pip install pydantic
    CMK_SRC=/tmp/cmk python3 tests/test_against_cmk_source.py
"""

import importlib
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMK_SRC = Path(os.environ.get("CMK_SRC", "/tmp/cmk"))
for pkg in ("cmk-agent-based", "cmk-rulesets", "cmk-graphing", "cmk-mkp-tool"):
    sys.path.insert(0, str(CMK_SRC / "packages" / pkg))
sys.path.append(str(CMK_SRC))

sys.path.insert(0, str(ROOT))
import build_mkp  # noqa: E402

from cmk.agent_based.v2 import entry_point_prefixes as ab_prefixes  # noqa: E402
from cmk.discover_plugins import (  # noqa: E402
    PluginGroup,
    discover_modules,
    discover_plugins_from_modules,
)
from cmk.graphing.v1 import entry_point_prefixes as graph_prefixes  # noqa: E402
from cmk.mkp_tool._mkp import Manifest, PackagePart, extract_manifest, extract_mkp  # noqa: E402
from cmk.rulesets.v1 import entry_point_prefixes as rs_prefixes  # noqa: E402
from cmk.rulesets.v1.form_specs import LevelsType  # noqa: E402


def _discovered(module, prefixes):
    return {
        name: obj
        for name, obj in vars(module).items()
        for typ, prefix in prefixes.items()
        if name.startswith(prefix) and isinstance(obj, typ)
    }


class TestAgainstCmk24(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.mkp = build_mkp.build(build_mkp.MANIFEST["version"], Path(cls.tmp.name) / "dist")
        cls.site_py3 = Path(cls.tmp.name, "site/local/lib/python3")
        cls.plugins_dir = cls.site_py3 / "cmk_addons/plugins"
        cls.manifest = extract_manifest(cls.mkp.read_bytes())
        extract_mkp(
            cls.manifest,
            cls.mkp.read_bytes(),
            lambda part: {PackagePart.CMK_ADDONS_PLUGINS: cls.plugins_dir}[part],
        )
        sys.path.insert(0, str(cls.site_py3))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_manifest(self):
        manifest = self.manifest
        self.assertIsInstance(manifest, Manifest)
        self.assertEqual((manifest.name, str(manifest.version)), ("apc_pdu_power_outlets", "1.1.0"))
        self.assertEqual(manifest.version_min_required, "2.4.0")
        self.assertEqual(manifest.version_packaged, "2.4.0")
        self.assertIsNone(manifest.version_usable_until)
        self.assertEqual(manifest.author, "Hugo Proost (h.proost[at]iubentium[dot]nl)")
        self.assertEqual(
            manifest.download_url,
            "https://github.com/hg-prst/checkmk/tree/main/apc-pdu-power-outlets",
        )
        with tarfile.open(self.mkp, "r:gz") as tgz:
            self.assertEqual(
                sorted(tgz.getnames()),
                ["cmk_addons_plugins.tar", "info", "info.json"],
            )
            json_manifest = Manifest.model_validate_json(tgz.extractfile("info.json").read())
        self.assertEqual(json_manifest, manifest)

    def test_ruleset_discovery_and_forms(self):
        module = importlib.import_module(
            "cmk_addons.plugins.apc_pdu_power_outlets.rulesets.apc_rackpdu_outlet_power"
        )
        found = _discovered(module, rs_prefixes())
        self.assertEqual(
            list(found),
            [
                "rule_spec_apc_rackpdu_outlet_power_discovery",
                "rule_spec_apc_rackpdu_outlet_power",
            ],
        )
        discovery = found["rule_spec_apc_rackpdu_outlet_power_discovery"]
        self.assertEqual(discovery.name, "apc_rackpdu_outlet_power_discovery")
        self.assertEqual(
            discovery.title.localize(lambda text: text),
            "APC rack PDU outlet discovery",
        )
        self.assertEqual(
            set(discovery.parameter_form().elements),
            {"skip_zero_power", "skip_unnamed", "skip_switched_off"},
        )
        switched_off = discovery.parameter_form().elements["skip_switched_off"].parameter_form
        self.assertFalse(switched_off.prefill.value)

        check = found["rule_spec_apc_rackpdu_outlet_power"]
        self.assertEqual(check.name, "apc_rackpdu_outlet_power")
        self.assertEqual(check.title.localize(lambda text: text), "APC rack PDU outlet power")
        self.assertFalse(check.create_enforced_service)
        form = check.parameter_form()
        self.assertEqual(
            set(form.elements),
            {
                "power_levels_upper",
                "power_levels_lower",
                "current_levels_upper",
                "current_levels_lower",
                "snmp_index",
                "module",
                "outlet_number",
            },
        )
        upper = form.elements["power_levels_upper"].parameter_form
        lower = form.elements["current_levels_lower"].parameter_form
        self.assertEqual(upper.prefill_levels_type.value, LevelsType.NONE)
        self.assertEqual(lower.prefill_levels_type.value, LevelsType.NONE)
        self.assertEqual(upper.prefill_fixed_levels.value, (1000.0, 1500.0))
        self.assertTrue(form.elements["snmp_index"].render_only)
        self.assertEqual(check.condition.item_title.localize(lambda text: text), "Service item")

    def test_real_checkmk_discovery(self):
        for group, prefixes, expected in (
            (
                PluginGroup.AGENT_BASED,
                ab_prefixes(),
                [
                    "check_plugin_apc_rackpdu_outlet_power",
                    "snmp_section_apc_rackpdu_outlet_power",
                ],
            ),
            (
                PluginGroup.RULESETS,
                rs_prefixes(),
                [
                    "rule_spec_apc_rackpdu_outlet_power",
                    "rule_spec_apc_rackpdu_outlet_power_discovery",
                ],
            ),
            (
                PluginGroup.GRAPHING,
                graph_prefixes(),
                [
                    "graph_apc_rackpdu_outlet_current",
                    "graph_apc_rackpdu_outlet_power",
                    "metric_peak_power",
                ],
            ),
        ):
            modules = [
                name
                for name in discover_modules(group, raise_errors=True)
                if ".apc_pdu_power_outlets." in name or name.endswith(".apc_rackpdu_outlet_power")
            ]
            self.assertEqual(len(modules), 1, modules)
            discovered = discover_plugins_from_modules(prefixes, modules, raise_errors=True)
            self.assertEqual(discovered.errors, [])
            self.assertEqual(sorted(location.name for location in discovered.plugins), expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
