# APC rack PDU outlet power

Checkmk **2.4** extension package (MKP) `apc_pdu_power_outlets` **1.2.0**. It reads
per-outlet power, current and energy on APC (Schneider) rack PDUs over SNMP
(PowerNet-MIB `rPDU2OutletMeteredStatusTable`).

Written for an APC NetShelter Rack PDU Advanced Gen 2, model APDU11350SM
(switched, metered by outlet, 48 outlets, 3-phase, NMC3). The same table is
used by other rPDU2 metered-by-outlet models.

There is **one check plug-in**, `apc_rackpdu_outlet_power`. Discovery creates
one service per metered outlet:

| Situation | Service |
|---|---|
| Outlet 1 | `Meter Outlet Port 1` |
| Outlet 12, whether or not it has a name | `Meter Outlet Port 12` |

The item is only the outlet number from the PDU (`rPDU2OutletMeteredStatusNumber`),
not the SNMP row index and not the name configured on the outlet. The module
display id is not part of the name.

Daisy-chained PDUs are not supported for naming. Each PDU in a chain of up to
32 repeats outlet numbers, so module 1 outlet 12 and module 2 outlet 12 would
both be discovered as `Meter Outlet Port 12`. Checkmk then has two services with
the same item. Use one PDU per host.

The plug-in output starts with the outlet name when the PDU has one:
`Server A, Power: 123 W, Current: 0.6 A, Energy: 45.6 kWh`. An empty name is
left out, so the summary starts with `Power:`. Threshold text
(`warn/crit at …` / `warn/crit below …`) is added to the power or current part
when that level is not OK. A device load state of near overload or overload is
added after the readings.

| Metric | Checkmk metric | Unit in the metric | Shown as |
|---|---|---|---|
| Power | `power` | W | `123 W` |
| Current | `current` | A | `0.6 A` |
| Energy | `energy` | Wh | `45.6 kWh` |
| Peak power | `peak_power` | W | service details, and a line on the power graph |

`power`, `current` and `energy` are Checkmk's standard metrics, so the built-in
perfometers apply. This package does not define those metrics again: that would
replace them for every other service on the site. `energy` is stored in
watt-hours (45.6 kWh is 45600 Wh) because that is the unit of the built-in
metric. The service summary stays in kilowatt-hours. The counter is published
as a plain gauge; the PDU meter is user-resettable.

`peak_power` is new. Checkmk has no peak-power metric. It is watts, same as `power`.

## Requirements

- Checkmk 2.4.0 or newer (all editions, including Raw/Community), also 2.5.
- SNMP to the PDU (the host must be configured as an SNMP host).
- Plug-in APIs `cmk.agent_based.v2`, `cmk.rulesets.v1` and `cmk.graphing.v1`.

The package applies only to APC rack PDUs that implement outlet metering:

- `sysObjectID` (`.1.3.6.1.2.1.1.2.0`) starts with `.1.3.6.1.4.1.318.1.3.4.5`
  (PowerNet `products.system` for rPDU2), or
- `sysObjectID` starts with the APC enterprise `.1.3.6.1.4.1.318` **and** `sysDescr`
  contains `rPDU` or `rack pdu` / `rack-pdu`,

and in either case `rPDU2OutletMeteredTableSize` (`.1.3.6.1.4.1.318.1.1.26.9.3.0`)
exists. Other APC devices, and rack PDUs without the rPDU2 outlet-metering tree,
are left to the built-in `apc_rackpdu_*` checks and to `apc_rackpdu_ext_env`.

## Upgrade from 1.1.0 or 1.0.0

The package name is still `apc_pdu_power_outlets`, so installing 1.2.0 replaces
the previous version. Service items changed again, to `Meter Outlet Port <number>`.
The outlet name is no longer in the item; it is the first part of the summary.
After **Activate changes**, run service discovery on the PDU. The old services
disappear and the new names appear. A rule that matches the service item on
an older name, for example `Meter Outlet 12 Server A` or `Outlet 12 Server A`,
has to be updated to `Meter Outlet Port 12`.

## Installation

Download `apc_pdu_power_outlets-1.2.0.mkp` (see `dist/`).

### Via the GUI (Enterprise/Cloud edition)

1. **Setup > Maintenance > Extension packages**
2. **Upload package**, choose the `.mkp` file.
3. Make sure the package is **enabled** and **activate the changes**.

### Via the command line (all editions, including Raw)

```bash
# as the site user
su - <sitename>
mkp add /tmp/apc_pdu_power_outlets-1.2.0.mkp
mkp enable apc_pdu_power_outlets 1.2.0
mkp list
cmk -R
```

Removal: `mkp disable apc_pdu_power_outlets 1.2.0` and then
`mkp remove apc_pdu_power_outlets 1.2.0`.

After installation the files are in
`~/local/lib/python3/cmk_addons/plugins/apc_pdu_power_outlets/`:

```
apc_pdu_power_outlets/
├── agent_based/apc_rackpdu_outlet_power.py   # SNMP section and the check
├── rulesets/apc_rackpdu_outlet_power.py      # discovery filter and levels
└── graphing/apc_rackpdu_outlet_power.py      # power and current graphs
```

Then run a service discovery on the PDU host.

## OIDs

Table `rPDU2OutletMeteredStatusTable`, entry
`.1.3.6.1.4.1.318.1.1.26.9.4.3.1` (one row per metered outlet). Source: PowerNet-MIB 4.6.1.

| Column | Object | Meaning |
|---|---|---|
| 1 | `...StatusIndex` | Index of the row |
| 2 | `...StatusModule` | Display id of the PDU. In a daisy chain this is 1–32 |
| 3 | `...StatusName` | Name of the outlet, as set on the PDU |
| 4 | `...StatusNumber` | Outlet number on that PDU |
| 5 | `...StatusState` | 1 low load, 2 normal, 3 near overload, 4 overload |
| 6 | `...StatusCurrent` | Current in **tenths of A** (6 = 0.6 A) |
| 7 | `...StatusPower` | Power in **watts** |
| 8 | `...StatusPeakPower` | Peak power in **watts** |
| 9 | `...StatusPeakPowerTimestamp` | When the peak occurred. Not used |
| 10 | `...StatusPeakPowerStartTime` | When peak recording started. Not used |
| 11 | `...StatusEnergy` | Energy in **tenths of kWh** (456 = 45.6 kWh) |
| 12 | `...StatusReceptacleType` | Receptacle type. Not used |
| 13 | `...StatusExternalLink` | Web link. Not used |

The MIB text for power says "power draw" and does not repeat the unit. The
outlet overload thresholds in the same group (`rPDU2OutletMeteredConfigNearOverloadCurrentThreshold`
and `...OverloadCurrentThreshold`) are defined in watts, and that is the unit used here.
A negative integer is treated as "not supported" and that reading is omitted.

Load state `nearOverload` makes the service **WARN**. `overload` makes it **CRIT**.
`lowLoad` and `normal` stay **OK**; the state is in the service details.
If the outlet later disappears from the table, the service becomes **UNKNOWN**.

### Switched outlets

Switched metered-by-outlet models (the APDU11350SM is one) also expose
`rPDU2OutletSwitchedStatusTable`, entry `.1.3.6.1.4.1.318.1.1.26.9.2.3.1`.
That table has no power, current or energy. It is read only to add the switch
state to the service details:

| Column | Object | Meaning |
|---|---|---|
| 5 | `...StatusState` | 1 off, 2 on |
| 6 | `...StatusCommandPending` | 1 command pending, 2 none, 3 unknown |

An outlet is matched to the switched row by module and outlet number, then by
SNMP index. `commandPendingUnknown` is **WARN** (the MIB tells you to cycle
power to the PDU). Off, on, and a pending command do not change the state.
A metered PDU that does not implement the switched table still works: the
second walk is empty and the details omit the switch.

## Configuration in the GUI

Checkmk 2.4 keeps discovery parameters and check parameters in separate rulesets.
Which outlets exist is fixed at discovery; levels are read only when the check runs.
That is why there are two pages.

### Which outlets to discover

**Setup > Service discovery rules > APC rack PDU outlet discovery**

(Ruleset `apc_rackpdu_outlet_power_discovery`, topic Power.)

Without a rule every metered outlet becomes a service, including outlets at 0 W,
outlets with an empty name, and outlets whose switch is off.

- **Skip outlets with zero power** — drop an outlet whose power reading is exactly 0 W.
  An outlet that does not report power is kept.
- **Skip unnamed outlets** — drop an outlet whose name on the PDU is empty.
- **Skip switched-off outlets** — drop an outlet whose `rPDU2OutletSwitchedStatusState`
  is off (1). An outlet that is on is kept. An outlet with no row in
  `rPDU2OutletSwitchedStatusTable` (`.1.3.6.1.4.1.318.1.1.26.9.2.3.1`) is kept,
  so a metered-only PDU is unchanged.

The filters can be combined. **Then run service discovery again.**

### Levels

**Setup > Services > Service monitoring rules > APC rack PDU outlet power**

(Ruleset `apc_rackpdu_outlet_power`, topic Power.)

Optional upper and lower levels, each warn and crit:

- power, in watts
- current, in amperes

Without a rule there are no power or current levels. The service is **OK**
unless the PDU reports near overload or overload, or the switched command
state is unknown.

The **Service item** condition is a regular expression on the service item, and that
item is the full service name. Examples:

- `Meter Outlet Port 12` — that outlet
- `Meter Outlet Port 1` — outlet 1

Leave the item condition empty to apply the rule to every outlet of the selected hosts.
Checkmk compares the upper limit with `>=` and the lower limit with `<`. Exactly
1000 W with an upper limit of 1000/1500 is therefore **WARN**.

The graph shows the upper warn/crit lines. The lower thresholds determine the
status; Checkmk only puts the upper levels on the metric.

## Graphs

- **Power** — area for `power`, line for `peak_power`. The graph is used when
  both metrics are present, which is this check.
- **Current** — area for `current`. It is not used on a service that also has
  `battery_current`, so the battery current graph is left as it is.

Energy uses Checkmk's built-in energy perfometer and the automatic metric graph.
The value in that graph is watt-hours.

## Inspecting an outlet by hand

```bash
snmpwalk -v2c -c <community> <pdu> .1.3.6.1.4.1.318.1.1.26.9.4.3.1
snmpget -v2c -c <community> <pdu> .1.3.6.1.4.1.318.1.1.26.9.4.3.1.7.1
snmpget -v2c -c <community> <pdu> .1.3.6.1.4.1.318.1.1.26.9.4.3.1.6.1
snmpget -v2c -c <community> <pdu> .1.3.6.1.4.1.318.1.1.26.9.4.3.1.11.1
```

Column 7 is power in watts, column 6 is current in tenths of an ampere,
column 11 is energy in tenths of a kilowatt-hour. `.1` at the end is the
SNMP index of the first outlet, which is not always outlet number 1 when
several PDUs are daisy-chained.

## Development

```
src/apc_pdu_power_outlets/   # contents of the MKP part "cmk_addons_plugins"
build_mkp.py                 # builds dist/apc_pdu_power_outlets-<version>.mkp
tests/
```

```bash
python3 build_mkp.py                 # -> dist/apc_pdu_power_outlets-1.2.0.mkp
python3 build_mkp.py --version 1.0.1
```

```bash
git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
pip install pydantic
CMK_SRC=/tmp/cmk python3 tests/test_apc_pdu_power_outlets.py
CMK_SRC=/tmp/cmk python3 tests/test_against_cmk_source.py
```

## License

MIT, see [LICENSE](../LICENSE).
