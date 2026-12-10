# checkmk

Collection of CheckMK extensions (MKP) by hg-prst.

Each project lives in its own directory at the root of this repository.

## Projects

| Project | Description | CheckMK | Directory |
|---|---|---|---|
| File hash over HTTP(s) | Active check that downloads files over HTTP(S) and verifies the hash (MD5, SHA-1, SHA-256 or SHA-512). | 2.4+ | [file-hash-over-http](file-hash-over-http/) |
| APC PDU Temperature and Humidity metrics (external) | SNMP check `apc_rackpdu_ext_env` for external temperature and humidity sensors on APC rack PDUs (PowerNet-MIB). Services are called `Temperature Ext Sensor #N` and `Humidity Ext Sensor #N` by default. | 2.4+ | [apc-pdu-ext-sensors](apc-pdu-ext-sensors/) |
| APC rack PDU outlet power | SNMP check `apc_rackpdu_outlet_power` for per-outlet power, current and energy on APC rack PDUs (PowerNet-MIB). One service per outlet, `Meter Outlet <number> <name>` by default, or `Meter Outlet <module>.<number> <name>` when several PDUs are daisy-chained. | 2.4+ | [apc-pdu-power-outlets](apc-pdu-power-outlets/) |
| SSL Certificates (CN naming) | Agent check `ssl_certificates_cn` for X.509 certificates. The service item can be the subject common name, with an optional issuer suffix. GPL-2.0, based on sslcertificates by Heinlein Support. Can be installed beside that package. | 2.4+ | [ssl-certificates-cn](ssl-certificates-cn/) |

`ssl-certificates-cn` is licensed under GPL-2.0. The other packages are MIT; see [LICENSE](LICENSE).

## Installation

Install a package in Checkmk via **Setup > Maintenance > Extension packages**: upload the `.mkp` file, set the package to enabled and activate the changes.

On the command line, as the site user:

```bash
mkp add /path/to/package.mkp
mkp enable <name> <version>
```

Details for each extension are in the project's README.
