# Changelog

## 1.0.0

- First release of `ssl_certificates_cn` ("SSL Certificates (CN naming)"), maintained by Hugo Proost (h.proost[at]iubentium[dot]nl).
- Based on sslcertificates 9.8.0 by Heinlein Support (branch `cmk2.5`). The package, plug-in family, agent section, check, rulesets, bakery plug-in and agent files use new names, so this package can be installed beside the original.
- Discovery can name the service after the subject common name (CN), the first subject alternative name, or the file path / thumbprint. The default is the common name.
- Optional discovery checkbox appends the issuer in parentheses. The issuer common name is used when it exists, otherwise the issuer organization (O), otherwise the full issuer distinguished name.
- Duplicate items on one host stay unique: the issuer is appended when the names would clash, and a remaining clash is numbered ` #2`, ` #3`, …
- The service details list every subject alternative name, one per line.
- The Linux and Windows agent plug-ins report the subject CN, the issuer CN and organization, and every SAN. On Windows the subject is the certificate subject. The common name is not taken from `DnsNameList`.
- Checkmk 2.4.0 or newer, including 2.5. The plug-in uses the stable agent-based API v2, rulesets API v1 and bakery API v1.
