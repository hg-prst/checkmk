#!/usr/bin/env python3
# Copyright (C) 2026 Hugo Proost - License: MIT
"""Levels for apc_rackpdu_outlet_power, and an optional discovery filter.

Checkmk 2.4 cannot put discovery parameters and check parameters in the same
ruleset. Which outlets are discovered is chosen in
apc_rackpdu_outlet_power_discovery. Upper and lower levels for power and
current are applied later by the check, in apc_rackpdu_outlet_power.
"""

from cmk.rulesets.v1 import Help, Label, Title
from cmk.rulesets.v1.form_specs import (
    BooleanChoice,
    DefaultValue,
    DictElement,
    Dictionary,
    Float,
    InputHint,
    LevelDirection,
    LevelsType,
    SimpleLevels,
    String,
    validators,
)
from cmk.rulesets.v1.rule_specs import (
    CheckParameters,
    DiscoveryParameters,
    HostAndItemCondition,
    Topic,
)


def _discovery_form() -> Dictionary:
    return Dictionary(
        title=Title("APC rack PDU outlet discovery"),
        help_text=Help(
            "By default every metered outlet is discovered. "
            "Enable a filter to skip outlets that are idle, unnamed or switched off. "
            "Run service discovery again after changing this."
        ),
        elements={
            "skip_zero_power": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Skip outlets with zero power"),
                    label=Label("Do not discover outlets whose power reading is 0 W"),
                    help_text=Help(
                        "An outlet that does not report power is still discovered. "
                        "Only a reading of exactly 0 W is skipped."
                    ),
                    prefill=DefaultValue(False),
                ),
            ),
            "skip_unnamed": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Skip unnamed outlets"),
                    label=Label("Do not discover outlets that have no name on the PDU"),
                    prefill=DefaultValue(False),
                ),
            ),
            "skip_switched_off": DictElement(
                required=False,
                parameter_form=BooleanChoice(
                    title=Title("Skip switched-off outlets"),
                    label=Label("Do not discover outlets whose switch is off"),
                    help_text=Help(
                        "Uses rPDU2OutletSwitchedStatusState from the switched outlet status "
                        "table. Off is skipped. On is discovered. An outlet with no switched "
                        "status, including a metered-only PDU, is always discovered."
                    ),
                    prefill=DefaultValue(False),
                ),
            ),
        },
    )


def _levels(title: str, direction: LevelDirection, unit: str, hint: tuple[float, float]) -> DictElement:
    return DictElement(
        required=False,
        parameter_form=SimpleLevels(
            title=Title(title),
            help_text=Help(
                "Optional warning and critical thresholds. Without a value the check "
                "does not apply a threshold for this direction. The service item "
                "condition is a regular expression on the service description, for "
                "example 'Meter Outlet 12 Server A' or 'Meter Outlet 1\\..*' for every outlet of module 1."
            ),
            form_spec_template=Float(unit_symbol=unit),
            level_direction=direction,
            prefill_levels_type=DefaultValue(LevelsType.NONE),
            prefill_fixed_levels=InputHint(hint),
        ),
    )


def _parameter_form() -> Dictionary:
    return Dictionary(
        title=Title("APC rack PDU outlet power"),
        help_text=Help(
            "Optional upper and lower levels for outlet power (W) and current (A). "
            "Without a rule the check reports the readings and only the device load "
            "state can make the service WARN or CRIT: near overload is WARN, overload is CRIT."
        ),
        elements={
            "power_levels_upper": _levels(
                "Upper power levels",
                LevelDirection.UPPER,
                "W",
                (1000.0, 1500.0),
            ),
            "power_levels_lower": _levels(
                "Lower power levels",
                LevelDirection.LOWER,
                "W",
                (10.0, 1.0),
            ),
            "current_levels_upper": _levels(
                "Upper current levels",
                LevelDirection.UPPER,
                "A",
                (10.0, 16.0),
            ),
            "current_levels_lower": _levels(
                "Lower current levels",
                LevelDirection.LOWER,
                "A",
                (0.5, 0.1),
            ),
            "snmp_index": DictElement(
                required=False,
                render_only=True,
                parameter_form=String(
                    title=Title("SNMP index"),
                    help_text=Help(
                        "Discovered row index. It keeps the service attached to the same outlet "
                        "after the outlet is renamed on the PDU."
                    ),
                    prefill=InputHint(""),
                ),
            ),
            "module": DictElement(
                required=False,
                render_only=True,
                parameter_form=String(
                    title=Title("PDU module"),
                    help_text=Help("Discovered display id of the PDU in a daisy chain."),
                    prefill=InputHint(""),
                ),
            ),
            "outlet_number": DictElement(
                required=False,
                render_only=True,
                parameter_form=String(
                    title=Title("Outlet number"),
                    help_text=Help("Discovered outlet number on that PDU."),
                    prefill=InputHint(""),
                ),
            ),
        },
    )


rule_spec_apc_rackpdu_outlet_power_discovery = DiscoveryParameters(
    name="apc_rackpdu_outlet_power_discovery",
    title=Title("APC rack PDU outlet discovery"),
    topic=Topic.POWER,
    parameter_form=_discovery_form,
    help_text=Help(
        "Skip idle, unnamed or switched-off outlets of check apc_rackpdu_outlet_power. "
        "Rediscover services after a change. Without a rule every metered outlet is discovered."
    ),
)

rule_spec_apc_rackpdu_outlet_power = CheckParameters(
    name="apc_rackpdu_outlet_power",
    title=Title("APC rack PDU outlet power"),
    topic=Topic.POWER,
    parameter_form=_parameter_form,
    condition=HostAndItemCondition(
        item_title=Title("Service item"),
        item_form=String(
            title=Title("Service item"),
            help_text=Help(
                "Regular expression matched against the service item, which is the full "
                "service description. Examples: 'Meter Outlet 12 Server A', 'Meter Outlet 1.12 Spare', "
                "or 'Meter Outlet 1\\..*' for every outlet of module 1."
            ),
            custom_validate=(validators.LengthInRange(min_value=1),),
        ),
    ),
    create_enforced_service=False,
    help_text=Help(
        "Upper and lower levels for the power and current of one APC rack PDU outlet."
    ),
)
