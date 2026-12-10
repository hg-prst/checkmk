# Changelog

## 1.2.0

- Service items are `Meter Outlet Port <number>`, for example `Meter Outlet Port 1` and `Meter Outlet Port 12`. The outlet name configured on the PDU is no longer part of the item, and the PDU module id is not included.
- The outlet name is placed at the start of the summary, for example `Server A, Power: 123 W, Current: 0.6 A, Energy: 45.6 kWh`. An empty name is omitted, so the summary starts with `Power:`.
- Item names changed again. Existing services need a rediscovery. After discovery the old `Meter Outlet …` services disappear and the `Meter Outlet Port …` services appear. Rules that match the old service item need to be updated.
- Daisy-chained PDUs are not supported for naming. Each module repeats outlet numbers, so two PDUs would discover the same item.
- The discovery options to skip unnamed outlets and switched-off outlets are unchanged. The outlet name is still read for the unnamed filter.

## 1.1.0

- Service names start with `Meter Outlet` instead of `Outlet`. Examples: `Meter Outlet 12 Server A`, `Meter Outlet 12`, and `Meter Outlet 1.12 Server A` when more than one PDU module is present.
- Existing services need a rediscovery because the item names change. After discovery the old `Outlet …` services disappear and the `Meter Outlet …` services appear. Rules that match the old service item need to be updated.
- The discovery rule `apc_rackpdu_outlet_power_discovery` can skip outlets that are switched off (`rPDU2OutletSwitchedStatusState` off in `rPDU2OutletSwitchedStatusTable`). The default is to discover them. An outlet with no switched status is always discovered.

## 1.0.0

- First version: SNMP check `apc_rackpdu_outlet_power` for per-outlet power on APC rack PDUs (PowerNet-MIB `rPDU2OutletMeteredStatusTable`).
- One service per outlet. The default name is `Outlet <number> <name>`. The outlet name is omitted when the PDU leaves it empty. When more than one PDU module is present, the name includes the module display id, for example `Outlet 1.12 Server A`.
- Summary `Power: 123 W, Current: 0.6 A, Energy: 45.6 kWh`. Metrics are Checkmk's `power` (W), `current` (A) and `energy` (Wh). Peak power is the extra metric `peak_power` (W).
- Device load state `nearOverload` is WARN and `overload` is CRIT. Optional upper and lower levels for power and current are on the ruleset `apc_rackpdu_outlet_power`.
- Optional discovery rule to skip outlets that report zero power or that have no name. Without a rule every metered outlet is discovered.
- On a switched metered-by-outlet PDU the switched status table supplies on/off and command-pending state. Power, current and energy still come from the metered status table.
- Author of the MKP is Hugo Proost (h.proost[at]iubentium[dot]nl).
