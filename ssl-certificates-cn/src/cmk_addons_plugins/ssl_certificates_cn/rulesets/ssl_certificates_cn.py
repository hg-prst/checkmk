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
# Discovery offers the subject common name, the first subject alternative
# name, or the file path / thumbprint, plus an optional issuer suffix.

"""Rulesets for ssl_certificates_cn.

Check parameters and the agent bakery rule share the short name
``ssl_certificates_cn``. Checkmk stores them as
``checkgroup_parameters:ssl_certificates_cn`` and
``agent_config:ssl_certificates_cn``. Discovery is
``ssl_certificates_cn_discovery``.
"""

from cmk.rulesets.v1 import Help, Label, Message, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    FieldSize,
    Integer,
    InputHint,
    LevelDirection,
    List,
    SimpleLevels,
    SingleChoice,
    SingleChoiceElement,
    String,
    TimeMagnitude,
    TimeSpan,
    migrate_to_float_simple_levels,
    validators,
)
from cmk.rulesets.v1.rule_specs import (
    AgentConfig,
    CheckParameters,
    DiscoveryParameters,
    HostAndItemCondition,
    Topic,
)


def _migrate_ignore(value: object) -> object:
    if isinstance(value, tuple):
        return {"after": value[0], "reason": value[1]}
    return value


def _as_float(model: object) -> float:
    return float(str(model))


def _default_check_values(param: object) -> object:
    if isinstance(param, dict) and "warnalgo" not in param:
        param["warnalgo"] = ["md5WithRSAEncryption", "sha1WithRSAEncryption"]
    return param


def _check_form() -> Dictionary:
    return Dictionary(
        migrate=_default_check_values,
        elements={
            "age": DictElement(
                parameter_form=SimpleLevels(
                    title=Title("Remaining lifetime"),
                    help_text=Help(
                        "Warn and critical thresholds for the time left until the "
                        "certificate expires. The warning threshold is the higher number."
                    ),
                    migrate=lambda model: migrate_to_float_simple_levels(model, scale=86400.0),
                    level_direction=LevelDirection.LOWER,
                    form_spec_template=TimeSpan(
                        displayed_magnitudes=[TimeMagnitude.DAY, TimeMagnitude.HOUR],
                    ),
                    prefill_fixed_levels=InputHint(value=(90 * 86400.0, 60 * 86400.0)),
                )
            ),
            "warnalgo": DictElement(
                parameter_form=List(
                    title=Title("Signature algorithms that generate a WARN"),
                    help_text=Help(
                        "The default list is md5WithRSAEncryption and sha1WithRSAEncryption. "
                        "The Linux agent reports the OpenSSL name. The Windows agent reports "
                        "the same name for the common RSA OIDs."
                    ),
                    element_template=String(),
                    editable_order=False,
                )
            ),
            "ignore": DictElement(
                parameter_form=Dictionary(
                    title=Title("Ignore certificates that have been expired for a long time"),
                    help_text=Help(
                        "After this many days past the expiry date the service stays OK. "
                        "A reason is required and is shown in the summary."
                    ),
                    migrate=_migrate_ignore,
                    elements={
                        "after": DictElement(
                            required=True,
                            parameter_form=Integer(
                                title=Title("Ignore after"),
                                unit_symbol="days",
                                prefill=DefaultValue(365),
                            ),
                        ),
                        "reason": DictElement(
                            required=True,
                            parameter_form=String(
                                title=Title("Reason"),
                                custom_validate=[validators.LengthInRange(min_value=10)],
                                field_size=FieldSize.LARGE,
                            ),
                        ),
                    },
                )
            ),
        },
        ignored_elements=("cert_id",),
    )


rule_spec_ssl_certificates_cn = CheckParameters(
    name="ssl_certificates_cn",
    topic=Topic.APPLICATIONS,
    parameter_form=_check_form,
    title=Title("SSL certificates (CN naming)"),
    help_text=Help(
        "Thresholds for certificates discovered by the ssl_certificates_cn check. "
        "The service item is chosen by the discovery rule and can be a common name, "
        "a subject alternative name, or a file path / thumbprint."
    ),
    condition=HostAndItemCondition(
        item_title=Title("Certificate"),
        item_form=String(
            help_text=Help(
                "The service item. Parentheses in an issuer suffix are regular-expression "
                "characters, so www.example.com (R11) is written as "
                "www\\.example\\.com \\(R11\\)."
            ),
        ),
    ),
    create_enforced_service=False,
)


def _discovery_form() -> Dictionary:
    return Dictionary(
        title=Title("SSL certificate discovery"),
        help_text=Help(
            "Chooses the service item for each certificate. The service is called "
            "'SSL Certificate <item>'. Run service discovery again after changing this rule."
        ),
        elements={
            "service_name": DictElement(
                required=True,
                parameter_form=SingleChoice(
                    title=Title("Service name"),
                    help_text=Help(
                        "Common Name (CN) is the first CN in the certificate subject. "
                        "First Subject Alternative Name is the first SAN, which is a "
                        "different field from the subject. File path or thumbprint is the "
                        "path on Linux and the certificate thumbprint on Windows. "
                        "A certificate without the chosen name falls back to the file path "
                        "or thumbprint."
                    ),
                    elements=[
                        SingleChoiceElement(
                            name="cn",
                            title=Title("Common Name (CN)"),
                        ),
                        SingleChoiceElement(
                            name="san",
                            title=Title("First Subject Alternative Name"),
                        ),
                        SingleChoiceElement(
                            name="file",
                            title=Title("File path or thumbprint"),
                        ),
                    ],
                    prefill=DefaultValue("cn"),
                ),
            ),
            "append_issuer": DictElement(
                required=True,
                parameter_form=BooleanChoice(
                    title=Title("Issuer suffix"),
                    label=Label("Append the issuer in parentheses"),
                    help_text=Help(
                        "Adds the issuer at the end of the item, for example "
                        "'www.example.com (R11)'. The issuer common name is used when "
                        "the certificate has one. Otherwise the issuer organization (O) "
                        "is used, and if that is missing too, the full issuer distinguished "
                        "name. Leave this off to keep the shorter name. If two certificates "
                        "on the same host would still get the same item, the issuer is "
                        "appended for that clash even when this box is clear, and a "
                        "remaining clash is numbered ' #2', ' #3', and so on. The certificate "
                        "that expires latest keeps the name without a number."
                    ),
                    prefill=DefaultValue(False),
                ),
            ),
            "min_lifetime": DictElement(
                parameter_form=TimeSpan(
                    title=Title("Minimum lifetime of a certificate"),
                    displayed_magnitudes=[TimeMagnitude.DAY, TimeMagnitude.HOUR],
                    prefill=InputHint(864000.0),
                    migrate=_as_float,
                    help_text=Help(
                        "Certificates whose total lifetime (not after minus not before) "
                        "is shorter than this are not discovered."
                    ),
                )
            ),
        },
    )


rule_spec_ssl_certificates_cn_discovery = DiscoveryParameters(
    name="ssl_certificates_cn_discovery",
    topic=Topic.APPLICATIONS,
    title=Title("SSL certificates (CN naming) discovery"),
    help_text=Help(
        "Selects which certificates are discovered and how each service is named. "
        "Without a rule the service item is the subject common name and the issuer "
        "is not appended."
    ),
    parameter_form=_discovery_form,
)


def _migrate_bakery(param: object) -> object:
    if isinstance(param, dict) and param == {}:
        param = {"deploy": True}
    if isinstance(param, bool):
        param = {"deploy": param}
    if not param:
        param = {"deploy": False}
    if isinstance(param, dict) and "deploy" not in param:
        param["deploy"] = True
    return param


def _bakery_form() -> Dictionary:
    return Dictionary(
        migrate=_migrate_bakery,
        elements={
            "deploy": DictElement(
                required=True,
                parameter_form=BooleanChoice(
                    label=Label("Deploy the SSL certificates (CN naming) plug-in"),
                    prefill=DefaultValue(True),
                ),
            ),
            "interval": DictElement(
                parameter_form=TimeSpan(
                    title=Title("Run asynchronously"),
                    label=Label("Interval for collecting data"),
                    migrate=_as_float,
                    prefill=DefaultValue(3600.0),
                    displayed_magnitudes=[TimeMagnitude.HOUR, TimeMagnitude.MINUTE],
                )
            ),
            "directories": DictElement(
                parameter_form=List(
                    title=Title("Directories or certificate store locations"),
                    help_text=Help(
                        "Linux path patterns must start with /. The plug-in searches each "
                        "directory and also accepts one file path. Windows certificate store "
                        "locations must start with Cert:. A rule that only lists Linux paths "
                        "leaves the Windows default stores in place, and the other way around."
                    ),
                    element_template=String(
                        field_size=FieldSize.LARGE,
                        custom_validate=[
                            validators.MatchRegex(
                                regex=r"^(/\S+$|Cert:.+)",
                                error_msg=Message(
                                    "On Linux a path must begin with / and must not contain "
                                    "spaces. On Windows a certificate store location must "
                                    "begin with Cert:."
                                ),
                            ),
                        ],
                    ),
                    editable_order=False,
                )
            ),
        },
    )


rule_spec_ssl_certificates_cn_bakery = AgentConfig(
    name="ssl_certificates_cn",
    title=Title("SSL certificates (CN naming) agent plug-in"),
    help_text=Help(
        "Deploys the agent plug-in ssl_certificates_cn. The Linux script is "
        "ssl_certificates_cn and the Windows script is ssl_certificates_cn.ps1. "
        "They write the agent section ssl_certificates_cn and do not replace the "
        "files of the sslcertificates package."
    ),
    topic=Topic.APPLICATIONS,
    parameter_form=_bakery_form,
)
