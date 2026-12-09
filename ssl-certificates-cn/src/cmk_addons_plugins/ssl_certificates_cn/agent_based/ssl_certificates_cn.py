#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost
# Based on sslcertificates by Heinlein Support GmbH.
# Copyright (C) 2013 Heinlein Support GmbH
#          Robert Sander <r.sander@heinlein-support.de>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program. If not, see <https://www.gnu.org/licenses/>.
#
# Modified 2026-12-09, Hugo Proost:
# Renamed so this package can be installed beside the original
# sslcertificates package. Service items can be the subject common name,
# the first subject alternative name, or the file path / thumbprint.
# An optional issuer suffix keeps duplicate names apart. The service
# details list every subject alternative name.

"""SSL certificate check with common-name service items.

The agent section, check, discovery ruleset and check ruleset are all called
``ssl_certificates_cn``. The metric ``lifetime_remaining`` is Checkmk's
built-in metric; this package does not define a metric of its own.
"""

import json
import re
import time
from collections.abc import Mapping, Sequence
from typing import Any

from cmk.agent_based.v2 import (
    AgentSection,
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Result,
    RuleSetType,
    Service,
    ServiceLabel,
    State,
    StringTable,
    check_levels,
    render,
)

SECTION_NAME = "ssl_certificates_cn"
CHECK_NAME = "ssl_certificates_cn"
DISCOVERY_RULESET = "ssl_certificates_cn_discovery"
CHECK_RULESET = "ssl_certificates_cn"
METRIC_LIFETIME = "lifetime_remaining"

SERVICE_NAME_CN = "cn"
SERVICE_NAME_SAN = "san"
SERVICE_NAME_FILE = "file"

DISCOVERY_DEFAULT_PARAMETERS: dict[str, object] = {
    "service_name": SERVICE_NAME_CN,
    "append_issuer": False,
}
CHECK_DEFAULT_PARAMETERS: dict[str, object] = {
    "age": ("fixed", (90 * 86400.0, 60 * 86400.0)),
    "warnalgo": ["md5WithRSAEncryption", "sha1WithRSAEncryption"],
}

_DN_SPLIT = re.compile(r"\s*(?<!\\),\s*")
_LABEL_KEYS = (
    ("subject_cn", "ssl_certificates_cn/common_name"),
    ("subj", "ssl_certificates_cn/subject"),
    ("issuer_cn", "ssl_certificates_cn/issuer_cn"),
    ("issuer_o", "ssl_certificates_cn/issuer_o"),
    ("issuer", "ssl_certificates_cn/issuer"),
    ("issuer_hash", "ssl_certificates_cn/issuer_hash"),
    ("algosign", "ssl_certificates_cn/algorithm"),
    ("template", "ssl_certificates_cn/template"),
)


def _text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _whole(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _unescape_dn(value: str) -> str:
    return (
        value.replace(r"\,", ",")
        .replace(r"\=", "=")
        .replace(r"\+", "+")
        .replace(r"\\", "\\")
    )


def dn_attributes(distinguished_name: str) -> list[tuple[str, str]]:
    """Return ``(ATTRIBUTE, value)`` pairs from an RFC2253 or Windows DN."""
    pairs: list[tuple[str, str]] = []
    for part in _DN_SPLIT.split(distinguished_name.strip()):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip().upper()
        value = value.strip()
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        value = _unescape_dn(value).strip()
        if key and value:
            pairs.append((key, value))
    return pairs


def first_dn_attribute(distinguished_name: str, *names: str) -> str:
    wanted = {name.upper() for name in names}
    for key, value in dn_attributes(distinguished_name):
        if key in wanted:
            return value
    return ""


def subject_alternative_names(value: object) -> list[str]:
    """Normalise SAN data from the agent to a list of strings.

    Windows PowerShell 5.1 serialises a one-element array as a JSON string.
    Both shapes are accepted.
    """
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        names: list[str] = []
        for entry in value:
            text = _text(entry)
            if text:
                names.append(text)
        return names
    return []


def issuer_label(data: Mapping[str, Any]) -> str:
    """Short issuer name: issuer CN, otherwise O, otherwise the full DN."""
    for key in ("issuer_cn", "issuer_o", "issuer"):
        text = _text(data.get(key))
        if text:
            return text
    return ""


def _san_item(name: str) -> str:
    if name.startswith("DNS:"):
        rest = name[4:].strip()
        return rest or name
    return name


def sanitize_item(value: str) -> str:
    cleaned = value.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    return re.sub(r" {2,}", " ", cleaned).strip()


def _append_issuer(name: str, data: Mapping[str, Any]) -> str:
    label = sanitize_item(issuer_label(data))
    if not label:
        return name
    suffix = f"({label})"
    if name.endswith(suffix):
        return name
    return f"{name} {suffix}"


def _base_name(cert_id: str, data: Mapping[str, Any], service_name: str) -> str:
    if service_name == SERVICE_NAME_FILE:
        return cert_id
    if service_name == SERVICE_NAME_SAN:
        names = subject_alternative_names(data.get("subjAltName"))
        if names:
            return _san_item(names[0])
        return cert_id
    common_name = _text(data.get("subject_cn"))
    if common_name:
        return common_name
    return cert_id


def _desired_name(
    cert_id: str,
    data: Mapping[str, Any],
    service_name: str,
    append_issuer: bool,
) -> str:
    name = sanitize_item(_base_name(cert_id, data, service_name)) or cert_id
    if append_issuer:
        name = sanitize_item(_append_issuer(name, data)) or name
    return name


def service_items(
    section: Mapping[str, Mapping[str, Any]],
    *,
    service_name: str,
    append_issuer: bool,
) -> list[tuple[str, str]]:
    """Return ``(item, cert_id)`` pairs. Items are unique.

    Certificates are ordered by expiry, latest first, then by cert id.
    When ``append_issuer`` is off and two certificates would share an item,
    the issuer is appended anyway. A remaining clash gets `` #2``, `` #3``, …
    """
    ordered = sorted(
        section.items(),
        key=lambda item: (-int(item[1].get("expires") or 0), item[0]),
    )
    preliminary = [
        (cert_id, _desired_name(cert_id, data, service_name, append_issuer))
        for cert_id, data in ordered
    ]
    counts: dict[str, int] = {}
    for _, name in preliminary:
        counts[name] = counts.get(name, 0) + 1

    expanded: list[tuple[str, str]] = []
    for cert_id, name in preliminary:
        if counts[name] > 1 and not append_issuer:
            name = sanitize_item(_append_issuer(name, section[cert_id])) or name
        expanded.append((cert_id, name))

    used: set[str] = set()
    result: list[tuple[str, str]] = []
    for cert_id, name in expanded:
        item = name
        number = 2
        while item in used:
            item = f"{name} #{number}"
            number += 1
        used.add(item)
        result.append((item, cert_id))
    return result


def _normalize(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    expires = _whole(raw.get("expires"))
    if expires is None:
        return None
    cert_id = _text(raw.get("file")) or _text(raw.get("thumb"))
    if not cert_id:
        return None

    subject = _text(raw.get("subj"))
    issuer = _text(raw.get("issuer"))
    subject_cn = _text(raw.get("subject_cn")) or first_dn_attribute(subject, "CN", "COMMONNAME")
    issuer_cn = _text(raw.get("issuer_cn")) or first_dn_attribute(issuer, "CN", "COMMONNAME")
    issuer_o = _text(raw.get("issuer_o")) or first_dn_attribute(
        issuer, "O", "ORGANIZATIONNAME"
    )

    data: dict[str, Any] = {
        "expires": expires,
        "cert_id": cert_id,
        "subjAltName": subject_alternative_names(raw.get("subjAltName")),
    }
    starts = _whole(raw.get("starts"))
    if starts is not None:
        data["starts"] = starts
    if subject:
        data["subj"] = subject
    if subject_cn:
        data["subject_cn"] = subject_cn
    if issuer:
        data["issuer"] = issuer
    if issuer_cn:
        data["issuer_cn"] = issuer_cn
    if issuer_o:
        data["issuer_o"] = issuer_o
    for key in ("file", "thumb", "algosign", "issuer_hash", "template"):
        text = _text(raw.get(key))
        if text:
            data[key] = text
    return data


def parse_ssl_certificates_cn(string_table: StringTable) -> dict[str, dict[str, Any]]:
    section: dict[str, dict[str, Any]] = {}
    for line in string_table:
        raw_line = " ".join(line).strip()
        if not raw_line.startswith("{"):
            continue
        try:
            parsed = json.loads(raw_line)
        except ValueError:
            continue
        if not isinstance(parsed, dict):
            continue
        data = _normalize(parsed)
        if data is None:
            continue
        section[str(data["cert_id"])] = data
    return dict(
        sorted(section.items(), key=lambda item: (-int(item[1]["expires"]), item[0]))
    )


agent_section_ssl_certificates_cn = AgentSection(
    name=SECTION_NAME,
    parse_function=parse_ssl_certificates_cn,
)


def _service_name_source(params: Mapping[str, object]) -> str:
    source = params.get("service_name", SERVICE_NAME_CN)
    if source in {SERVICE_NAME_CN, SERVICE_NAME_SAN, SERVICE_NAME_FILE}:
        return str(source)
    return SERVICE_NAME_CN


def _kept_for_lifetime(data: Mapping[str, Any], params: Mapping[str, object]) -> bool:
    minimum = params.get("min_lifetime")
    if minimum is None:
        return True
    starts = data.get("starts")
    expires = data.get("expires")
    if not isinstance(starts, int) or not isinstance(expires, int):
        return True
    try:
        limit = float(minimum)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return True
    return expires - starts >= limit


def _labels(data: Mapping[str, Any]) -> list[ServiceLabel]:
    labels: list[ServiceLabel] = []
    for key, label in _LABEL_KEYS:
        value = _text(data.get(key)).replace(":", "")
        if value:
            labels.append(ServiceLabel(label, value))
    return labels


def discover_ssl_certificates_cn(
    params: Mapping[str, object],
    section: Mapping[str, Mapping[str, Any]],
) -> DiscoveryResult:
    kept = {
        cert_id: data
        for cert_id, data in section.items()
        if _kept_for_lifetime(data, params)
    }
    items = service_items(
        kept,
        service_name=_service_name_source(params),
        append_issuer=bool(params.get("append_issuer")),
    )
    for item, cert_id in items:
        yield Service(
            item=item,
            labels=_labels(kept[cert_id]),
            parameters={"cert_id": cert_id},
        )


def _certificate(
    item: str,
    params: Mapping[str, object],
    section: Mapping[str, Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    cert_id = params.get("cert_id")
    if isinstance(cert_id, str) and cert_id in section:
        return section[cert_id]
    if item in section:
        return section[item]
    return None


def _utc(timestamp: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(timestamp))


def subject_alternative_names_text(names: Sequence[str]) -> str:
    if not names:
        return "Subject alternative names: none"
    return "Subject alternative names:\n" + "\n".join(names)


def check_ssl_certificates_cn(
    item: str,
    params: Mapping[str, object],
    section: Mapping[str, Mapping[str, Any]],
) -> CheckResult:
    data = _certificate(item, params, section)
    if data is None:
        yield Result(state=State.UNKNOWN, summary="Certificate not found in agent output")
        return

    common_name = _text(data.get("subject_cn"))
    yield Result(
        state=State.OK,
        summary=f"CN: {common_name}" if common_name else "CN: none",
    )

    expires = int(data["expires"])
    now = int(time.time())
    remaining = expires - now
    ignore = params.get("ignore")
    ignored = False
    if (
        isinstance(ignore, dict)
        and remaining < 0
        and -remaining > float(ignore.get("after", 0)) * 86400.0
    ):
        reason = _text(ignore.get("reason")) or "expired certificate"
        yield Result(
            state=State.OK,
            summary=(
                f"Expired {render.timespan(abs(remaining))} ago on {_utc(expires)}, "
                f'ignored because "{reason}"'
            ),
        )
        ignored = True
    elif remaining > 0:
        yield from check_levels(
            remaining,
            levels_lower=params.get("age"),  # type: ignore[arg-type]
            metric_name=METRIC_LIFETIME,
            label="Lifetime remaining",
            render_func=render.timespan,
        )
    else:
        yield from check_levels(
            remaining,
            levels_lower=params.get("age"),  # type: ignore[arg-type]
            metric_name=METRIC_LIFETIME,
            label="Expired",
            render_func=lambda age: f"{render.timespan(abs(age))} ago",
        )

    if "file" in data:
        yield Result(state=State.OK, notice=f"Location: {data['file']}")
    if "thumb" in data:
        yield Result(state=State.OK, notice=f"Thumbprint: {data['thumb']}")
    if "subj" in data:
        yield Result(state=State.OK, notice=f"Subject: {data['subj']}")

    label = issuer_label(data)
    full_issuer = _text(data.get("issuer"))
    if label and full_issuer and label != full_issuer:
        issuer_text = f"Issuer: {label} ({full_issuer})"
    elif label or full_issuer:
        issuer_text = f"Issuer: {label or full_issuer}"
    else:
        issuer_text = ""
    if issuer_text:
        yield Result(state=State.OK, notice=issuer_text)

    names = subject_alternative_names(data.get("subjAltName"))
    yield Result(state=State.OK, notice=subject_alternative_names_text(names))

    starts = data.get("starts")
    if isinstance(starts, int):
        yield Result(state=State.OK, notice=f"Not valid before: {_utc(starts)}")
    yield Result(state=State.OK, notice=f"Not valid after: {_utc(expires)}")

    algorithm = _text(data.get("algosign"))
    if algorithm:
        warned = params.get("warnalgo") or []
        state = State.OK
        if not ignored and isinstance(warned, list) and algorithm in warned:
            state = State.WARN
        yield Result(state=state, notice=f"Signature algorithm: {algorithm}")

    template = _text(data.get("template"))
    if template:
        yield Result(state=State.OK, notice=f"Template: {template}")


check_plugin_ssl_certificates_cn = CheckPlugin(
    name=CHECK_NAME,
    service_name="SSL Certificate %s",
    sections=[SECTION_NAME],
    discovery_function=discover_ssl_certificates_cn,
    discovery_default_parameters=DISCOVERY_DEFAULT_PARAMETERS,
    discovery_ruleset_name=DISCOVERY_RULESET,
    discovery_ruleset_type=RuleSetType.MERGED,
    check_function=check_ssl_certificates_cn,
    check_default_parameters=CHECK_DEFAULT_PARAMETERS,
    check_ruleset_name=CHECK_RULESET,
)
