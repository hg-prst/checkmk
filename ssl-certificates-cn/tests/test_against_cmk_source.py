#!/usr/bin/env python3
"""Validate the plug-ins and the built .mkp against a Checkmk 2.4 source checkout.

Needs a checkout of https://github.com/Checkmk/checkmk (branch 2.4.0) and pydantic:
    git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
    pip install pydantic
    CMK_SRC=/tmp/cmk python3 tests/test_against_cmk_source.py
"""

import importlib
import os
import stat
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMK_SRC = Path(os.environ.get("CMK_SRC", "/tmp/cmk"))
for pkg in ("cmk-agent-based", "cmk-rulesets", "cmk-mkp-tool"):
    sys.path.insert(0, str(CMK_SRC / "packages" / pkg))
sys.path.append(str(CMK_SRC))

sys.path.insert(0, str(ROOT))
import build_mkp  # noqa: E402

from cmk.agent_based.v2 import RuleSetType, entry_point_prefixes as ab_prefixes  # noqa: E402
from cmk.discover_plugins import (  # noqa: E402
    PluginGroup,
    discover_modules,
    discover_plugins_from_modules,
)
from cmk.mkp_tool._mkp import Manifest, PackagePart, extract_manifest, extract_mkp  # noqa: E402
from cmk.rulesets.v1 import entry_point_prefixes as rs_prefixes  # noqa: E402


def _man_page_fields(path: Path) -> dict[str, str]:
    """Same header rules as cmk.utils.man_pages._parse_to_raw."""
    parsed: dict[str, list[str]] = {}
    current: list[str] = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith(" "):
            current.append(line.strip())
            continue
        key, rest = line.split(":", 1)
        current = parsed.setdefault(key, [])
        current.append(rest.strip())
    return {key: "\n".join(value).strip() for key, value in parsed.items()}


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
        cls.agents_dir = Path(cls.tmp.name, "site/local/share/check_mk/agents")
        cls.lib_dir = Path(cls.tmp.name, "site/local/lib")
        cls.doc_dir = Path(cls.tmp.name, "site/local/share/doc")
        cls.manifest = extract_manifest(cls.mkp.read_bytes())
        extract_mkp(
            cls.manifest,
            cls.mkp.read_bytes(),
            lambda part: {
                PackagePart.CMK_ADDONS_PLUGINS: cls.plugins_dir,
                PackagePart.AGENTS: cls.agents_dir,
                PackagePart.LIB: cls.lib_dir,
                PackagePart.DOC: cls.doc_dir,
            }[part],
        )
        sys.path.insert(0, str(cls.site_py3))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_manifest(self):
        manifest = self.manifest
        self.assertIsInstance(manifest, Manifest)
        self.assertEqual((manifest.name, str(manifest.version)), ("ssl_certificates_cn", "1.0.0"))
        self.assertEqual(manifest.version_min_required, "2.4.0")
        self.assertEqual(manifest.version_packaged, "2.4.0")
        self.assertIsNone(manifest.version_usable_until)
        self.assertEqual(manifest.author, "Hugo Proost (h.proost[at]iubentium[dot]nl)")
        self.assertEqual(manifest.title, "SSL Certificates (CN naming)")
        self.assertEqual(
            manifest.download_url,
            "https://github.com/hg-prst/checkmk/tree/main/ssl-certificates-cn",
        )
        with tarfile.open(self.mkp, "r:gz") as tgz:
            self.assertEqual(
                sorted(tgz.getnames()),
                ["agents.tar", "cmk_addons_plugins.tar", "doc.tar", "info", "info.json", "lib.tar"],
            )
            json_manifest = Manifest.model_validate_json(tgz.extractfile("info.json").read())
        self.assertEqual(json_manifest, manifest)
        packaged = {
            part.ident: [str(path) for path in paths] for part, paths in manifest.files.items()
        }
        self.assertNotIn("sslcertificates", " ".join(path for paths in packaged.values() for path in paths))

    def test_agent_files_are_executable_and_renamed(self):
        linux = self.agents_dir / "plugins/ssl_certificates_cn"
        windows = self.agents_dir / "windows/plugins/ssl_certificates_cn.ps1"
        self.assertTrue(linux.stat().st_mode & stat.S_IXUSR, oct(linux.stat().st_mode))
        self.assertTrue(windows.stat().st_mode & stat.S_IXUSR, oct(windows.stat().st_mode))
        self.assertFalse((self.agents_dir / "plugins/sslcertificates").exists())
        self.assertFalse((self.agents_dir / "windows/plugins/sslcertificates.ps1").exists())
        script = linux.read_text()
        self.assertIn("<<<ssl_certificates_cn:sep(0)>>>", script)
        self.assertNotIn("<<<sslcertificates", script)
        self.assertIn("subject_cn", script)
        self.assertIn("issuer_cn", script)
        windows_script = windows.read_text()
        self.assertIn("<<<ssl_certificates_cn:sep(0)>>>", windows_script)
        self.assertNotIn("$cert.DnsNameList", windows_script)
        self.assertIn("subject_cn = Get-DnAttribute", windows_script)
        self.assertIn("2.5.29.17", windows_script)

    def test_ruleset_discovery_and_forms(self):
        module = importlib.import_module(
            "cmk_addons.plugins.ssl_certificates_cn.rulesets.ssl_certificates_cn"
        )
        found = _discovered(module, rs_prefixes())
        self.assertEqual(
            sorted(found),
            [
                "rule_spec_ssl_certificates_cn",
                "rule_spec_ssl_certificates_cn_bakery",
                "rule_spec_ssl_certificates_cn_discovery",
            ],
        )
        check = found["rule_spec_ssl_certificates_cn"]
        self.assertEqual(check.name, "ssl_certificates_cn")
        self.assertFalse(check.create_enforced_service)
        self.assertEqual(
            set(check.parameter_form().elements),
            {"age", "warnalgo", "ignore"},
        )
        self.assertEqual(check.parameter_form().ignored_elements, ("cert_id",))

        discovery = found["rule_spec_ssl_certificates_cn_discovery"]
        self.assertEqual(discovery.name, "ssl_certificates_cn_discovery")
        form = discovery.parameter_form()
        self.assertEqual(set(form.elements), {"service_name", "append_issuer", "min_lifetime"})
        choice = form.elements["service_name"].parameter_form
        self.assertEqual(choice.prefill.value, "cn")
        self.assertEqual(
            [(element.name, element.title.localize(lambda text: text)) for element in choice.elements],
            [
                ("cn", "Common Name (CN)"),
                ("san", "First Subject Alternative Name"),
                ("file", "File path or thumbprint"),
            ],
        )
        issuer = form.elements["append_issuer"].parameter_form
        self.assertFalse(issuer.prefill.value)
        self.assertIn("issuer common name", issuer.help_text.localize(lambda text: text))

        bakery = found["rule_spec_ssl_certificates_cn_bakery"]
        self.assertEqual(bakery.name, "ssl_certificates_cn")
        self.assertEqual(set(bakery.parameter_form().elements), {"deploy", "interval", "directories"})

    def test_real_checkmk_discovery(self):
        for group, prefixes, expected in (
            (
                PluginGroup.AGENT_BASED,
                ab_prefixes(),
                [
                    "agent_section_ssl_certificates_cn",
                    "check_plugin_ssl_certificates_cn",
                ],
            ),
            (
                PluginGroup.RULESETS,
                rs_prefixes(),
                [
                    "rule_spec_ssl_certificates_cn",
                    "rule_spec_ssl_certificates_cn_bakery",
                    "rule_spec_ssl_certificates_cn_discovery",
                ],
            ),
        ):
            modules = [
                name
                for name in discover_modules(group, raise_errors=True)
                if ".ssl_certificates_cn." in name
            ]
            self.assertEqual(len(modules), 1, modules)
            discovered = discover_plugins_from_modules(prefixes, modules, raise_errors=True)
            self.assertEqual(discovered.errors, [])
            self.assertEqual(sorted(location.name for location in discovered.plugins), expected)

        check = importlib.import_module(
            "cmk_addons.plugins.ssl_certificates_cn.agent_based.ssl_certificates_cn"
        ).check_plugin_ssl_certificates_cn
        self.assertEqual(check.name, "ssl_certificates_cn")
        self.assertEqual(check.service_name, "SSL Certificate %s")
        self.assertEqual(check.discovery_ruleset_name, "ssl_certificates_cn_discovery")
        self.assertEqual(check.check_ruleset_name, "ssl_certificates_cn")
        self.assertIs(check.discovery_ruleset_type, RuleSetType.MERGED)
        self.assertEqual(check.sections, ["ssl_certificates_cn"])

    def test_man_page(self):
        path = self.plugins_dir / "ssl_certificates_cn/checkman/ssl_certificates_cn"
        page = _man_page_fields(path)
        self.assertEqual(page["title"], "SSL certificate (CN naming)")
        agents = page["agents"].replace(" ", "").split(",")
        self.assertIn("linux", agents)
        self.assertIn("windows", agents)
        self.assertIn("common name", page["description"].lower())
        self.assertIn("subject alternative", page["description"].lower())
        for key in ("title", "agents", "catalog", "license", "distribution", "description"):
            self.assertTrue(page.get(key), key)
        copying = self.doc_dir / "ssl_certificates_cn/COPYING"
        self.assertIn("GNU GENERAL PUBLIC LICENSE", copying.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
