#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost - License: MIT
"""SNMP check for per-outlet power on APC rack PDUs.

Check plugin name: apc_rackpdu_outlet_power. One service per metered outlet.
The service item is the full description:

    Meter Outlet 12 Server A
    Meter Outlet 1.12 Server A     (module display id, when more than one PDU is present)

Power, current and energy come from PowerNet-MIB rPDU2OutletMeteredStatusTable.
On a switched metered-by-outlet PDU the switched status table adds on/off state.
The summary is "Power: 123 W, Current: 0.6 A, Energy: 45.6 kWh".
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from cmk.agent_based.v2 import (
    CheckPlugin,
    CheckResult,
    DiscoveryResult,
    Metric,
    OIDEnd,
    Result,
    Service,
    SNMPSection,
    SNMPTree,
    State,
    StringTable,
    all_of,
    any_of,
    check_levels,
    exists,
    matches,
    startswith,
)

CHECK_NAME = "apc_rackpdu_outlet_power"
DISCOVERY_RULESET = "apc_rackpdu_outlet_power_discovery"

# rPDU2OutletMeteredStatusEntry. The table node itself is one level up.
_METERED_STATUS = ".1.3.6.1.4.1.318.1.1.26.9.4.3.1"
# rPDU2OutletSwitchedStatusEntry. On/off only; no power columns.
_SWITCHED_STATUS = ".1.3.6.1.4.1.318.1.1.26.9.2.3.1"
# rPDU2OutletMeteredTableSize.0 — present on rack PDUs that implement outlet metering.
_METERED_OUTLET_COUNT = ".1.3.6.1.4.1.318.1.1.26.9.3.0"
_SYS_OBJECT_ID = ".1.3.6.1.2.1.1.2.0"
_SYS_DESCR = ".1.3.6.1.2.1.1.1.0"
_APC_ENTERPRISE = ".1.3.6.1.4.1.318"
_RPDU2_SYS_OBJECT = ".1.3.6.1.4.1.318.1.3.4.5"

# rPDU2OutletMeteredStatusState
STATE_LOW_LOAD = 1
STATE_NORMAL = 2
STATE_NEAR_OVERLOAD = 3
STATE_OVERLOAD = 4

# rPDU2OutletSwitchedStatusState / rPDU2OutletSwitchedStatusCommandPending
SWITCH_OFF = 1
SWITCH_ON = 2
COMMAND_PENDING = 1
COMMAND_NONE = 2
COMMAND_UNKNOWN = 3

# MIB scales. Power and peak power are whole watts. Current is tenths of an
# ampere. Energy is tenths of a kilowatt-hour; Checkmk's energy metric is Wh.
CURRENT_SCALE = 0.1
ENERGY_KWH_SCALE = 0.1

CHECK_DEFAULT_PARAMETERS: dict[str, object] = {
    "power_levels_upper": ("no_levels", None),
    "power_levels_lower": ("no_levels", None),
    "current_levels_upper": ("no_levels", None),
    "current_levels_lower": ("no_levels", None),
}
DISCOVERY_DEFAULT_PARAMETERS: dict[str, object] = {
    "skip_zero_power": False,
    "skip_unnamed": False,
    "skip_switched_off": False,
}

_LOAD_STATUS = {
    STATE_LOW_LOAD: "low load",
    STATE_NORMAL: "normal",
    STATE_NEAR_OVERLOAD: "near overload",
    STATE_OVERLOAD: "overload",
}
_ALARM = {
    STATE_NEAR_OVERLOAD: (State.WARN, "Near overload"),
    STATE_OVERLOAD: (State.CRIT, "Overload"),
}
_SWITCH_STATUS = {
    SWITCH_OFF: "off",
    SWITCH_ON: "on",
}
_ITEM = re.compile(r"^Meter Outlet (?:(?P<module>\d+)\.)?(?P<number>\d+)(?: (?P<name>.*))?$")


@dataclass(frozen=True)
class Outlet:
    index: str
    module: str
    name: str
    number: str
    load_state: int | None
    current_raw: int | None
    power_raw: int | None
    peak_raw: int | None
    energy_raw: int | None
    switch_state: int | None = None
    command_pending: int | None = None


Section = dict[str, Outlet]


def _parse_int(value: object) -> int | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _cells(row: Sequence[object], width: int) -> list[str]:
    cells = [str(cell).strip() for cell in row]
    cells += [""] * (width - len(cells))
    return cells


def _reading(raw: int | None) -> int | None:
    """Drop an empty or negative SNMP integer. APC uses negatives for 'not supported'."""
    if raw is None or raw < 0:
        return None
    return raw


def _parse_metered(rows: StringTable) -> dict[str, Outlet]:
    outlets: dict[str, Outlet] = {}
    for row in rows:
        cells = _cells(row, 9)
        index = cells[0].lstrip(".")
        if not index:
            continue
        outlets[index] = Outlet(
            index=index,
            module=cells[1],
            name=cells[2].strip(),
            number=cells[3],
            load_state=_parse_int(cells[4]),
            current_raw=_reading(_parse_int(cells[5])),
            power_raw=_reading(_parse_int(cells[6])),
            peak_raw=_reading(_parse_int(cells[7])),
            energy_raw=_reading(_parse_int(cells[8])),
        )
    return outlets


def _parse_switched(rows: StringTable) -> dict[str, tuple[int | None, int | None]]:
    """Map 'module/number' and, separately, the row index to (switch state, command)."""
    found: dict[str, tuple[int | None, int | None]] = {}
    for row in rows:
        cells = _cells(row, 6)
        index = cells[0].lstrip(".")
        module, number = cells[1], cells[3]
        state = (_parse_int(cells[4]), _parse_int(cells[5]))
        if index:
            found[f"index:{index}"] = state
        if module and number:
            found[f"outlet:{module}/{number}"] = state
    return found


def _with_switch(
    outlet: Outlet, switched: Mapping[str, tuple[int | None, int | None]]
) -> Outlet:
    state = switched.get(f"outlet:{outlet.module}/{outlet.number}")
    if state is None:
        state = switched.get(f"index:{outlet.index}")
    if state is None:
        return outlet
    return Outlet(
        index=outlet.index,
        module=outlet.module,
        name=outlet.name,
        number=outlet.number,
        load_state=outlet.load_state,
        current_raw=outlet.current_raw,
        power_raw=outlet.power_raw,
        peak_raw=outlet.peak_raw,
        energy_raw=outlet.energy_raw,
        switch_state=state[0],
        command_pending=state[1],
    )


def parse_apc_rackpdu_outlet_power(string_table: Sequence[StringTable]) -> Section | None:
    """Parse [metered status table, switched status table].

    The switched table may be missing or empty. Metered rows are required:
    a switched-only PDU has no per-outlet power to report.
    """
    if not string_table:
        return None
    metered_rows = string_table[0]
    switched_rows = string_table[1] if len(string_table) > 1 else []
    switched = _parse_switched(switched_rows)
    outlets = {
        index: _with_switch(outlet, switched)
        for index, outlet in _parse_metered(metered_rows).items()
    }
    return outlets or None


def _param(params: Mapping[str, object], key: str, default: object = None) -> object:
    if key in params:
        return params[key]
    return default


def _flag(params: Mapping[str, object], key: str) -> bool:
    return bool(_param(params, key, False))


def _sort_key(outlet: Outlet) -> tuple[tuple[int, int | str], tuple[int, int | str], str]:
    def piece(text: str) -> tuple[int, int | str]:
        try:
            return (0, int(text))
        except ValueError:
            return (1, text)

    return (piece(outlet.module), piece(outlet.number or outlet.index), outlet.index)


def multiple_modules(section: Section) -> bool:
    """True when the walk contains more than one PDU display id (daisy chain, up to 32)."""
    return len({outlet.module for outlet in section.values()}) > 1


def service_item(outlet: Outlet, multiple: bool) -> str:
    number = outlet.number or outlet.index
    if multiple and outlet.module:
        head = f"Meter Outlet {outlet.module}.{number}"
    else:
        head = f"Meter Outlet {number}"
    if outlet.name:
        return f"{head} {outlet.name}"
    return head


def _include(outlet: Outlet, params: Mapping[str, object]) -> bool:
    if _flag(params, "skip_zero_power") and outlet.power_raw == 0:
        return False
    if _flag(params, "skip_unnamed") and not outlet.name:
        return False
    # Off is rPDU2OutletSwitchedStatusState off (1). No switched row means keep the outlet.
    if _flag(params, "skip_switched_off") and outlet.switch_state == SWITCH_OFF:
        return False
    return True


def discover_apc_rackpdu_outlet_power(
    params: Mapping[str, object], section: Section
) -> DiscoveryResult:
    multiple = multiple_modules(section)
    seen: set[str] = set()
    for outlet in sorted(section.values(), key=_sort_key):
        if not _include(outlet, params):
            continue
        item = service_item(outlet, multiple)
        if item in seen:
            item = f"{item} [{outlet.index}]"
        seen.add(item)
        yield Service(
            item=item,
            parameters={
                "snmp_index": outlet.index,
                "module": outlet.module,
                "outlet_number": outlet.number,
            },
        )


def _levels(value: object) -> tuple[str, object] | None:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        return None
    kind, payload = value
    if kind == "no_levels":
        return ("no_levels", None)
    if kind == "fixed" and isinstance(payload, (tuple, list)) and len(payload) == 2:
        try:
            return ("fixed", (float(payload[0]), float(payload[1])))
        except (TypeError, ValueError):
            return None
    return None


def _render_power(value: float) -> str:
    if float(value).is_integer():
        return f"{int(value)} W"
    return f"{value:.1f} W"


def _render_current(value: float) -> str:
    return f"{value:.1f} A"


def _render_energy(value: float) -> str:
    return f"{value:.1f} kWh"


def _find_outlet(item: str, params: Mapping[str, object], section: Section) -> Outlet | None:
    index = str(_param(params, "snmp_index", "")).strip().lstrip(".")
    if index and index in section:
        return section[index]
    match = _ITEM.match(item)
    if match is None:
        return None
    module = match.group("module")
    number = match.group("number")
    name = (match.group("name") or "").strip()
    found: list[Outlet] = []
    for outlet in section.values():
        if (outlet.number or outlet.index) != number:
            continue
        if module is not None and outlet.module != module:
            continue
        if module is None and multiple_modules(section) and outlet.module:
            continue
        if name and outlet.name != name:
            continue
        found.append(outlet)
    if len(found) == 1:
        return found[0]
    return None


def _details(outlet: Outlet) -> str:
    parts = [
        f"SNMP index {outlet.index}",
        f"module {outlet.module or '-'}",
        f"outlet {outlet.number or '-'}",
        f"name {outlet.name or '-'}",
    ]
    if outlet.peak_raw is not None:
        parts.append(f"peak power {_render_power(float(outlet.peak_raw))}")
    load = _LOAD_STATUS.get(outlet.load_state, "not reported") if outlet.load_state is not None else "not reported"
    parts.append(f"device status {load}")
    switch = _SWITCH_STATUS.get(outlet.switch_state) if outlet.switch_state is not None else None
    if switch is not None:
        parts.append(f"switch {switch}")
    return ", ".join(parts)


def check_apc_rackpdu_outlet_power(
    item: str, params: Mapping[str, object], section: Section
) -> CheckResult:
    outlet = _find_outlet(item, params, section)
    if outlet is None:
        yield Result(state=State.UNKNOWN, summary="Outlet disappeared from the SNMP table")
        return

    reported = False
    if outlet.power_raw is not None:
        reported = True
        yield from check_levels(
            float(outlet.power_raw),
            levels_upper=_levels(_param(params, "power_levels_upper")),  # type: ignore[arg-type]
            levels_lower=_levels(_param(params, "power_levels_lower")),  # type: ignore[arg-type]
            metric_name="power",
            render_func=_render_power,
            label="Power",
            boundaries=(0.0, None),
        )
    if outlet.current_raw is not None:
        reported = True
        yield from check_levels(
            outlet.current_raw * CURRENT_SCALE,
            levels_upper=_levels(_param(params, "current_levels_upper")),  # type: ignore[arg-type]
            levels_lower=_levels(_param(params, "current_levels_lower")),  # type: ignore[arg-type]
            metric_name="current",
            render_func=_render_current,
            label="Current",
            boundaries=(0.0, None),
        )
    if outlet.energy_raw is not None:
        reported = True
        # Summary stays in kWh, which is how the PDU shows the counter.
        # The metric uses Checkmk's builtin energy unit, watt-hours.
        yield Result(
            state=State.OK,
            summary=f"Energy: {_render_energy(outlet.energy_raw * ENERGY_KWH_SCALE)}",
        )
        yield Metric(
            "energy",
            # tenths of kWh × 100 = Wh, which is Checkmk's energy unit.
            float(outlet.energy_raw * 100),
            boundaries=(0.0, None),
        )
    if outlet.peak_raw is not None:
        yield Metric("peak_power", float(outlet.peak_raw), boundaries=(0.0, None))

    alarm = _ALARM.get(outlet.load_state) if outlet.load_state is not None else None
    if alarm is not None:
        reported = True
        yield Result(state=alarm[0], summary=alarm[1])
    if outlet.command_pending == COMMAND_UNKNOWN:
        reported = True
        yield Result(state=State.WARN, summary="Switch command state unknown")

    if not reported:
        yield Result(state=State.UNKNOWN, summary="No power, current or energy reading")
    yield Result(state=State.OK, notice=_details(outlet))


snmp_section_apc_rackpdu_outlet_power = SNMPSection(
    name=CHECK_NAME,
    detect=all_of(
        any_of(
            startswith(_SYS_OBJECT_ID, _RPDU2_SYS_OBJECT),
            all_of(
                startswith(_SYS_OBJECT_ID, _APC_ENTERPRISE),
                any_of(
                    matches(_SYS_DESCR, "(?i).*rPDU.*"),
                    matches(_SYS_DESCR, "(?i).*rack[- ]pdu.*"),
                ),
            ),
        ),
        exists(_METERED_OUTLET_COUNT),
    ),
    fetch=[
        SNMPTree(
            base=_METERED_STATUS,
            oids=[
                OIDEnd(),
                "2",  # module, display id in a daisy chain
                "3",  # outlet name
                "4",  # outlet number on that PDU
                "5",  # load state: low load, normal, near overload, overload
                "6",  # current, tenths of A
                "7",  # power, W
                "8",  # peak power, W
                "11",  # energy, tenths of kWh
            ],
        ),
        SNMPTree(
            base=_SWITCHED_STATUS,
            oids=[
                OIDEnd(),
                "2",  # module
                "3",  # outlet name
                "4",  # outlet number
                "5",  # switch state: off, on
                "6",  # command pending
            ],
        ),
    ],
    parse_function=parse_apc_rackpdu_outlet_power,
)

check_plugin_apc_rackpdu_outlet_power = CheckPlugin(
    name=CHECK_NAME,
    sections=[CHECK_NAME],
    service_name="%s",
    discovery_function=discover_apc_rackpdu_outlet_power,
    discovery_default_parameters=DISCOVERY_DEFAULT_PARAMETERS,
    discovery_ruleset_name=DISCOVERY_RULESET,
    check_function=check_apc_rackpdu_outlet_power,
    check_default_parameters=CHECK_DEFAULT_PARAMETERS,
    check_ruleset_name=CHECK_NAME,
)
