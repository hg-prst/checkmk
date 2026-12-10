#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost
# Based on sslcertificates by Heinlein Support GmbH.
# Copyright (C) 2020 Heinlein Support GmbH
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
# Deploys ssl_certificates_cn and ssl_certificates_cn.ps1, and writes
# ssl_certificates_cn / ssl_certificates_cn_cfg.ps1. The bakery plug-in
# name matches the agent ruleset ssl_certificates_cn.

"""Agent bakery plug-in for ssl_certificates_cn."""

import shlex
from collections.abc import Mapping
from pathlib import Path

from cmk.base.plugins.bakery.bakery_api.v1 import (
    FileGenerator,
    OS,
    Plugin,
    PluginConfig,
    register,
)


def get_ssl_certificates_cn_files(conf: Mapping[str, object]) -> FileGenerator:
    if not conf.get("deploy"):
        return

    interval = conf.get("interval")
    interval_kwargs: dict[str, int] = {}
    if isinstance(interval, (int, float)) and int(interval) > 0:
        interval_kwargs["interval"] = int(interval)

    yield Plugin(
        base_os=OS.LINUX,
        source=Path("ssl_certificates_cn"),
        **interval_kwargs,
    )
    yield Plugin(
        base_os=OS.WINDOWS,
        source=Path("ssl_certificates_cn.ps1"),
        **interval_kwargs,
    )

    directories = conf.get("directories")
    if not isinstance(directories, list):
        return

    linux_dirs = [directory for directory in directories if str(directory).startswith("/")]
    windows_dirs = [directory for directory in directories if str(directory).startswith("Cert:")]
    if linux_dirs:
        yield PluginConfig(
            base_os=OS.LINUX,
            lines=[f"CERT_DIRS={shlex.quote(' '.join(str(directory) for directory in linux_dirs))}"],
            target=Path("ssl_certificates_cn"),
            include_header=True,
        )
    if windows_dirs:
        quoted = ", ".join(
            '"' + str(directory).replace('"', '`"') + '"' for directory in windows_dirs
        )
        yield PluginConfig(
            base_os=OS.WINDOWS,
            lines=[f"$CertLocations = {quoted}"],
            target=Path("ssl_certificates_cn_cfg.ps1"),
            include_header=True,
        )


register.bakery_plugin(
    name="ssl_certificates_cn",
    files_function=get_ssl_certificates_cn_files,
)
