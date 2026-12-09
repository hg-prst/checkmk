#!/usr/bin/env python3
"""Naming, SAN details and Linux agent output for ssl_certificates_cn.

Needs the Checkmk 2.4 plugin API (a source checkout is enough) and OpenSSL:

    git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
    CMK_SRC=/tmp/cmk python3 tests/test_ssl_certificates_cn.py
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CMK_SRC = Path(os.environ.get("CMK_SRC", "/tmp/cmk"))
for pkg in ("cmk-agent-based", "cmk-rulesets"):
    sys.path.insert(0, str(CMK_SRC / "packages" / pkg))
sys.path.append(str(CMK_SRC))


def _load(name: str, relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent = _load(
    "ssl_certificates_cn_agent",
    "src/cmk_addons_plugins/ssl_certificates_cn/agent_based/ssl_certificates_cn.py",
)

from cmk.agent_based.v2 import Metric, Result, State  # noqa: E402


NOW = int(time.time())
DAY = 86400


def _cert(
    cert_id,
    *,
    cn="",
    subject="",
    sans=(),
    issuer_cn="",
    issuer_o="",
    issuer="",
    expires_in_days=200,
    lifetime_days=400,
    algosign="sha256WithRSAEncryption",
    file_path="",
    thumb="",
):
    expires = NOW + expires_in_days * DAY
    data = {
        "expires": expires,
        "starts": expires - lifetime_days * DAY,
        "subjAltName": list(sans),
        "algosign": algosign,
    }
    if file_path or (not thumb and cert_id.startswith("/")):
        data["file"] = file_path or cert_id
    if thumb or not str(cert_id).startswith("/"):
        data["thumb"] = thumb or cert_id
    if cn:
        data["subject_cn"] = cn
    if subject:
        data["subj"] = subject
    if issuer_cn:
        data["issuer_cn"] = issuer_cn
    if issuer_o:
        data["issuer_o"] = issuer_o
    if issuer:
        data["issuer"] = issuer
    return cert_id, data


def _section(*certs):
    return {cert_id: data for cert_id, data in certs}


def _items(section, service_name="cn", append_issuer=False):
    return agent.service_items(
        section, service_name=service_name, append_issuer=append_issuer
    )


def _discover(section, **params):
    merged = dict(agent.DISCOVERY_DEFAULT_PARAMETERS)
    merged.update(params)
    return list(agent.discover_ssl_certificates_cn(merged, section))


def _check(item, section, **params):
    merged = dict(agent.CHECK_DEFAULT_PARAMETERS)
    merged.update(params)
    return list(agent.check_ssl_certificates_cn(item, merged, section))


def _details(results):
    return "\n".join(result.details for result in results if isinstance(result, Result))


class NamingTest(unittest.TestCase):
    def test_common_name(self):
        section = _section(
            _cert(
                "/etc/ssl/certs/www.pem",
                cn="www.example.com",
                sans=("DNS:www.example.com", "DNS:example.com"),
                issuer_cn="R11",
            )
        )
        self.assertEqual(
            _items(section, service_name="cn"),
            [("www.example.com", "/etc/ssl/certs/www.pem")],
        )
        services = _discover(section)
        self.assertEqual(services[0].item, "www.example.com")
        self.assertEqual(services[0].parameters, {"cert_id": "/etc/ssl/certs/www.pem"})

    def test_common_name_with_issuer_suffix(self):
        section = _section(
            _cert(
                "/etc/ssl/certs/www.pem",
                cn="www.example.com",
                issuer_cn="R11",
                issuer="CN=R11,O=Let's Encrypt,C=US",
            )
        )
        self.assertEqual(
            _items(section, append_issuer=True),
            [("www.example.com (R11)", "/etc/ssl/certs/www.pem")],
        )

    def test_issuer_falls_back_to_organization_then_full_dn(self):
        organization = _section(
            _cert("/etc/ssl/certs/org.pem", cn="www.example.com", issuer_o="Example Org")
        )
        full_dn = _section(
            _cert("/etc/ssl/certs/dn.pem", cn="www.example.com", issuer="C=US,O=Widgets")
        )
        self.assertEqual(
            _items(organization, append_issuer=True)[0][0],
            "www.example.com (Example Org)",
        )
        self.assertEqual(
            _items(full_dn, append_issuer=True)[0][0],
            "www.example.com (C=US,O=Widgets)",
        )
        self.assertEqual(agent.issuer_label(organization["/etc/ssl/certs/org.pem"]), "Example Org")
        self.assertEqual(agent.issuer_label(full_dn["/etc/ssl/certs/dn.pem"]), "C=US,O=Widgets")

    def test_first_san_option_is_not_the_common_name(self):
        section = _section(
            _cert(
                "/etc/ssl/certs/www.pem",
                cn="cn.example.com",
                sans=("DNS:san.example.com", "DNS:other.example.com", "IP Address:192.0.2.10"),
            )
        )
        self.assertEqual(
            _items(section, service_name="san"),
            [("san.example.com", "/etc/ssl/certs/www.pem")],
        )
        ip_only = _section(
            _cert("/etc/ssl/certs/ip.pem", cn="cn.example.com", sans=("IP Address:192.0.2.10",))
        )
        self.assertEqual(_items(ip_only, service_name="san")[0][0], "IP Address:192.0.2.10")

    def test_file_option_uses_path_or_thumbprint(self):
        linux = _section(_cert("/etc/ssl/certs/www.pem", cn="www.example.com"))
        windows = _section(
            _cert("AABBCC", cn="www.example.com", thumb="AABBCC")
        )
        self.assertEqual(_items(linux, service_name="file")[0][0], "/etc/ssl/certs/www.pem")
        self.assertEqual(_items(windows, service_name="file")[0][0], "AABBCC")

    def test_missing_common_name_falls_back_to_the_file(self):
        section = _section(_cert("/etc/ssl/certs/no-cn.pem", subject="O=Only Org,C=US"))
        self.assertEqual(_items(section)[0][0], "/etc/ssl/certs/no-cn.pem")

    def test_duplicates_with_different_issuers(self):
        section = _section(
            _cert("/etc/ssl/certs/a.pem", cn="www.example.com", issuer_cn="R11", expires_in_days=100),
            _cert("/etc/ssl/certs/b.pem", cn="www.example.com", issuer_cn="R10", expires_in_days=400),
        )
        self.assertEqual(
            _items(section),
            [
                ("www.example.com (R10)", "/etc/ssl/certs/b.pem"),
                ("www.example.com (R11)", "/etc/ssl/certs/a.pem"),
            ],
        )
        self.assertEqual(
            _items(section, append_issuer=True),
            [
                ("www.example.com (R10)", "/etc/ssl/certs/b.pem"),
                ("www.example.com (R11)", "/etc/ssl/certs/a.pem"),
            ],
        )

    def test_duplicates_with_the_same_issuer_are_numbered(self):
        section = _section(
            _cert("/etc/ssl/certs/a.pem", cn="www.example.com", issuer_cn="R11", expires_in_days=100),
            _cert("/etc/ssl/certs/b.pem", cn="www.example.com", issuer_cn="R11", expires_in_days=400),
            _cert("/etc/ssl/certs/c.pem", cn="www.example.com", issuer_cn="R11", expires_in_days=200),
        )
        self.assertEqual(
            [item for item, _cert_id in _items(section, append_issuer=True)],
            [
                "www.example.com (R11)",
                "www.example.com (R11) #2",
                "www.example.com (R11) #3",
            ],
        )
        # The certificate that expires latest keeps the name without a number.
        self.assertEqual(_items(section, append_issuer=True)[0][1], "/etc/ssl/certs/b.pem")

    def test_duplicates_without_an_issuer_are_numbered(self):
        section = _section(
            _cert("/etc/ssl/certs/a.pem", cn="www.example.com", expires_in_days=10),
            _cert("/etc/ssl/certs/b.pem", cn="www.example.com", expires_in_days=20),
        )
        self.assertEqual(
            [item for item, _cert_id in _items(section)],
            ["www.example.com", "www.example.com #2"],
        )

    def test_san_duplicates_follow_the_same_rules(self):
        section = _section(
            _cert(
                "/etc/ssl/certs/a.pem",
                cn="other-a.example.com",
                sans=("DNS:shared.example.com",),
                issuer_cn="R11",
            ),
            _cert(
                "/etc/ssl/certs/b.pem",
                cn="other-b.example.com",
                sans=("DNS:shared.example.com", "DNS:extra.example.com"),
                issuer_cn="R10",
            ),
        )
        self.assertEqual(
            [item for item, _cert_id in _items(section, service_name="san")],
            ["shared.example.com (R11)", "shared.example.com (R10)"],
        )

    def test_common_name_is_parsed_from_the_subject_dn(self):
        parsed = agent.parse_ssl_certificates_cn(
            [[
                json.dumps(
                    {
                        "file": "/etc/ssl/certs/www.pem",
                        "expires": NOW + 10 * DAY,
                        "subj": r"CN=Example\, Inc.,O=Widgets",
                        "issuer": "CN=R11,O=Let's Encrypt,C=US",
                        "subjAltName": "DNS:example.com",
                    }
                )
            ]]
        )
        data = parsed["/etc/ssl/certs/www.pem"]
        self.assertEqual(data["subject_cn"], "Example, Inc.")
        self.assertEqual(data["issuer_cn"], "R11")
        self.assertEqual(data["issuer_o"], "Let's Encrypt")
        self.assertEqual(data["subjAltName"], ["DNS:example.com"])
        self.assertEqual(_items(parsed)[0][0], "Example, Inc.")

    def test_short_lived_certificates_are_skipped(self):
        section = _section(
            _cert("/etc/ssl/certs/short.pem", cn="short.example.com", lifetime_days=1),
            _cert("/etc/ssl/certs/long.pem", cn="long.example.com", lifetime_days=400),
        )
        services = _discover(section, min_lifetime=10 * DAY)
        self.assertEqual([service.item for service in services], ["long.example.com"])


class DetailsTest(unittest.TestCase):
    def _sample(self):
        cert_id, data = _cert(
            "/etc/ssl/certs/www.pem",
            cn="www.example.com",
            subject="CN=www.example.com,O=Example,C=DE",
            sans=("DNS:www.example.com", "DNS:example.com", "IP Address:192.0.2.10"),
            issuer_cn="R11",
            issuer="CN=R11,O=Let's Encrypt,C=US",
        )
        return _section((cert_id, data))

    def test_details_list_every_san_on_its_own_line(self):
        section = self._sample()
        services = _discover(section, append_issuer=True)
        self.assertEqual(services[0].item, "www.example.com (R11)")
        results = _check(
            services[0].item,
            section,
            cert_id=services[0].parameters["cert_id"],
        )
        details = _details(results)
        self.assertIn(
            "Subject alternative names:\nDNS:www.example.com\nDNS:example.com\nIP Address:192.0.2.10",
            details,
        )
        san_result = next(
            result for result in results
            if isinstance(result, Result) and "Subject alternative names" in result.details
        )
        self.assertEqual(san_result.summary, "")
        self.assertEqual(san_result.state, State.OK)
        summaries = ", ".join(result.summary for result in results if isinstance(result, Result) and result.summary)
        self.assertIn("CN: www.example.com", summaries)
        self.assertNotIn("DNS:example.com", summaries)
        self.assertIn("Issuer: R11 (CN=R11,O=Let's Encrypt,C=US)", details)
        metrics = [result for result in results if isinstance(result, Metric)]
        self.assertEqual(metrics[0].name, "lifetime_remaining")

    def test_no_sans_are_reported_explicitly(self):
        section = _section(_cert("/etc/ssl/certs/www.pem", cn="www.example.com"))
        results = _check("www.example.com", section, cert_id="/etc/ssl/certs/www.pem")
        self.assertIn("Subject alternative names: none", _details(results))

    def test_missing_certificate_is_unknown(self):
        results = _check("gone.example.com", {}, cert_id="/missing.pem")
        self.assertEqual(results[0].state, State.UNKNOWN)
        self.assertIn("not found", results[0].summary)

    def test_weak_signature_warns(self):
        section = _section(
            _cert(
                "/etc/ssl/certs/old.pem",
                cn="old.example.com",
                algosign="sha1WithRSAEncryption",
            )
        )
        results = _check("old.example.com", section, cert_id="/etc/ssl/certs/old.pem")
        algorithm = next(
            result for result in results
            if isinstance(result, Result) and "Signature algorithm" in result.details
        )
        self.assertEqual(algorithm.state, State.WARN)


class AgentPluginTest(unittest.TestCase):
    def test_linux_plugin_reports_cn_issuer_and_sans(self):
        openssl = shutil.which("openssl")
        if not openssl:
            self.skipTest("openssl is not installed")
        script = ROOT / "src/agents/plugins/ssl_certificates_cn"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            subprocess.run(
                [
                    openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", str(work / "ca.key"), "-out", str(work / "ca.pem"),
                    "-days", "365", "-subj", "/C=US/O=Let's Encrypt/CN=R11",
                ],
                check=True, capture_output=True,
            )
            subprocess.run(
                [
                    openssl, "req", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", str(work / "leaf.key"), "-out", str(work / "leaf.csr"),
                    "-subj", "/CN=cn.example.com",
                ],
                check=True, capture_output=True,
            )
            ext = work / "ext.cnf"
            ext.write_text("subjectAltName=DNS:san.example.com,DNS:other.example.com,IP:192.0.2.10\n")
            subprocess.run(
                [
                    openssl, "x509", "-req", "-in", str(work / "leaf.csr"),
                    "-CA", str(work / "ca.pem"), "-CAkey", str(work / "ca.key"),
                    "-CAcreateserial", "-out", str(work / "leaf.pem"), "-days", "200",
                    "-extfile", str(ext),
                ],
                check=True, capture_output=True,
            )
            subprocess.run(
                [
                    openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-keyout", str(work / "comma.key"), "-out", str(work / "comma.pem"),
                    "-days", "40", "-subj", "/CN=Example, Inc./O=Widgets",
                ],
                check=True, capture_output=True,
            )
            (work / "ssl_certificates_cn").write_text(
                f'CERT_DIRS="{work / "leaf.pem"} {work / "comma.pem"}"\n'
            )
            completed = subprocess.run(
                ["bash", str(script)],
                check=True,
                capture_output=True,
                text=True,
                env={**os.environ, "MK_CONFDIR": str(work)},
            )
        lines = [line for line in completed.stdout.splitlines() if line]
        self.assertEqual(lines[0], "<<<ssl_certificates_cn:sep(0)>>>")
        self.assertNotIn("<<<sslcertificates", completed.stdout)
        parsed = agent.parse_ssl_certificates_cn([[line] for line in lines[1:]])
        leaf = next(data for data in parsed.values() if data.get("subject_cn") == "cn.example.com")
        self.assertEqual(leaf["issuer_cn"], "R11")
        self.assertEqual(leaf["issuer_o"], "Let's Encrypt")
        self.assertEqual(
            leaf["subjAltName"],
            ["DNS:san.example.com", "DNS:other.example.com", "IP Address:192.0.2.10"],
        )
        comma = next(data for data in parsed.values() if data.get("subject_cn") == "Example, Inc.")
        self.assertEqual(comma["issuer_o"], "Widgets")

        services = _discover(parsed, service_name="cn")
        self.assertIn("cn.example.com", [service.item for service in services])
        services = _discover(parsed, service_name="cn", append_issuer=True)
        self.assertIn("cn.example.com (R11)", [service.item for service in services])
        services = _discover(parsed, service_name="san")
        self.assertIn("san.example.com", [service.item for service in services])

        leaf_id = leaf["cert_id"]
        results = _check("cn.example.com", parsed, cert_id=leaf_id)
        details = _details(results)
        self.assertIn("DNS:san.example.com", details)
        self.assertIn("DNS:other.example.com", details)
        self.assertIn("IP Address:192.0.2.10", details)
        self.assertIn("Subject alternative names:\n", details)


class BakeryNamesTest(unittest.TestCase):
    def test_bakery_deploys_the_renamed_plugins(self):
        captured = {}

        class OS:
            LINUX = "linux"
            WINDOWS = "windows"

        class Plugin:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)

        class PluginConfig:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)

        def bakery_plugin(**kwargs):
            captured["registration"] = kwargs

        module = types.ModuleType("cmk.base.plugins.bakery.bakery_api.v1")
        module.OS = OS
        module.Plugin = Plugin
        module.PluginConfig = PluginConfig
        module.FileGenerator = object
        module.register = types.SimpleNamespace(bakery_plugin=bakery_plugin)
        sys.modules["cmk.base.plugins.bakery.bakery_api.v1"] = module

        bakery = _load(
            "ssl_certificates_cn_bakery",
            "src/lib/python3/cmk/base/cee/plugins/bakery/ssl_certificates_cn.py",
        )
        self.assertEqual(captured["registration"]["name"], "ssl_certificates_cn")
        self.assertEqual(list(bakery.get_ssl_certificates_cn_files({"deploy": False})), [])
        files = list(
            bakery.get_ssl_certificates_cn_files(
                {
                    "deploy": True,
                    "interval": 3600.0,
                    "directories": ["/etc/ssl/private", "Cert:\\LocalMachine\\My"],
                }
            )
        )
        plugins = [item for item in files if isinstance(item, Plugin)]
        configs = [item for item in files if isinstance(item, PluginConfig)]
        self.assertEqual(
            [(item.base_os, str(item.source), item.interval) for item in plugins],
            [("linux", "ssl_certificates_cn", 3600), ("windows", "ssl_certificates_cn.ps1", 3600)],
        )
        self.assertEqual(str(configs[0].target), "ssl_certificates_cn")
        self.assertIn("/etc/ssl/private", configs[0].lines[0])
        self.assertEqual(str(configs[1].target), "ssl_certificates_cn_cfg.ps1")
        self.assertIn("Cert:\\LocalMachine\\My", configs[1].lines[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
