# SSL Certificates (CN naming)

Checkmk **2.4** extension package (MKP) `ssl_certificates_cn` **1.0.0**, maintained by
Hugo Proost (h.proost[at]iubentium[dot]nl).

It monitors the remaining lifetime of X.509 certificates. On Linux the agent plug-in
reads certificate files with OpenSSL. On Windows it reads the certificate store.
One service is created per certificate: `SSL Certificate <item>`.

This package is based on [sslcertificates](https://github.com/HeinleinSupport/check_mk_extensions/tree/cmk2.5/sslcertificates)
by Heinlein Support (branch `cmk2.5`, package 9.8.0). It keeps that check's lifetime
thresholds, signature-algorithm warning and "ignore long-expired certificates" option,
and changes how services are named and what the details show.

The upstream sources target Checkmk 2.5 (`version.packaged` 2.5.0p9, minimum 2.4.0b1).
This variant uses only the stable plug-in APIs that 2.4 and 2.5 share
(`cmk.agent_based.v2`, `cmk.rulesets.v1`, bakery API v1), so the minimum version is
**Checkmk 2.4.0**. It is meant to run on 2.4 and on 2.5.

## Install beside the original package

The Heinlein package can stay installed. Nothing in this package reuses its names:

| | Heinlein `sslcertificates` | This package |
|---|---|---|
| MKP name | `sslcertificates` | `ssl_certificates_cn` |
| Plug-in family | `sslcertificates` | `ssl_certificates_cn` |
| Agent section | `<<<sslcertificates>>>` | `<<<ssl_certificates_cn>>>` |
| Check | `sslcertificates` | `ssl_certificates_cn` |
| Discovery rule | `sslcertificates_inventory` | `ssl_certificates_cn_discovery` |
| Check rule | `sslcertificates` | `ssl_certificates_cn` |
| Bakery / agent rule | `sslcertificates` | `ssl_certificates_cn` (`agent_config:ssl_certificates_cn`) |
| Linux agent file | `plugins/sslcertificates` | `plugins/ssl_certificates_cn` |
| Windows agent file | `sslcertificates.ps1` | `ssl_certificates_cn.ps1` |
| Linux config | `$MK_CONFDIR/sslcertificates` | `$MK_CONFDIR/ssl_certificates_cn` |
| Windows config | `sslcertificates_cfg.ps1` | `ssl_certificates_cn_cfg.ps1` |

Both agent plug-ins can run on the same host. They write different sections, so each
check only sees its own data.

The metric is Checkmk's built-in `lifetime_remaining`. This package does not ship a
graphing definition, so it does not replace the graphs of the original package or of
any other certificate check.

## What the Heinlein "subject" option does

Heinlein discovery has a checkbox, "Service Name from certificate subject" /
"Use certificate subject." The service item is then the agent field `subj`.

On Windows that field is not the certificate subject. The agent plug-in sets it from
`DnsNameList` (the DNS subject alternative names, joined with commas) whenever that
list is non-empty, and only falls back to `Subject` when there is no DNS name. The
option therefore names the service after the SANs.

On Linux `subj` is the text of `openssl x509 -subject` after the first `=` sign. That
is a slice of the subject distinguished name (often `CN = www.example.com` or the
whole DN), not the common name on its own and not the SAN list.

This package does not reuse that checkbox. The discovery rule has three explicit choices.

## Service names

**Setup > Service discovery rules > Applications > SSL certificates (CN naming) discovery**

(Ruleset `ssl_certificates_cn_discovery`.)

Without a rule the item is the **common name** and the issuer is not appended.
The service is `SSL Certificate www.example.com`. Run a service discovery after
changing the rule. The item is fixed until the next discovery.

**Service name**

| Choice | Item |
|---|---|
| Common Name (CN) | The first common name in the certificate subject. This is the default. |
| First Subject Alternative Name | The first SAN. A DNS SAN is shown without the `DNS:` prefix (`www.example.com`). Other SAN types keep their prefix (`IP Address:192.0.2.10`, `email:admin@example.com`). |
| File path or thumbprint | The certificate path on Linux, or the thumbprint on Windows. |

If the chosen value is missing, the item falls back to the file path or the thumbprint.

**Append the issuer in parentheses**

Leave the box clear for the short name. Tick it when the same name can occur more
than once on a host. The item becomes `www.example.com (R11)`.

The text inside the parentheses is:

1. the issuer common name, when the issuer has a CN (`R11`),
2. otherwise the issuer organization, the DN attribute O (`Let's Encrypt`),
3. otherwise the full issuer distinguished name.

**Duplicates**

Service items on one host are always unique.

- With the box clear, a name that would be shared gets the issuer appended anyway,
  so `www.example.com` and another `www.example.com` become `www.example.com (R11)`
  and `www.example.com (R10)` when the issuers differ.
- If they are still the same, the later certificate is called `www.example.com (R11) #2`,
  then ` #3`, and so on.
- Certificates are ordered by expiry, latest first. The one that expires latest keeps
  the name without a number.

The check remembers the file path or thumbprint from discovery (`cert_id`), so the
service keeps monitoring the same certificate after the visible item has a suffix.
Rediscover after a certificate is renamed or replaced.

The **Service item** condition on the check rule is a regular expression. Parentheses
in the issuer suffix must be escaped: `www\.example\.com \(R11\)`.

## Service output

Summary: `CN: www.example.com, Lifetime remaining: 89 days`. Warn and critical text
is added when the remaining lifetime crosses the thresholds. Default thresholds are
90 days (WARN) and 60 days (CRIT). A certificate that is already expired is critical
unless the ignore rule says otherwise.

Details (long output), one entry per line:

- file path and thumbprint
- full subject and issuer
- **every subject alternative name**, under the heading `Subject alternative names:`
- not-before and not-after, in UTC
- signature algorithm (WARN for `md5WithRSAEncryption` and `sha1WithRSAEncryption`
  unless you change the list)
- certificate template, when Windows reports one

A certificate with no SAN reports `Subject alternative names: none`.

## Requirements

- Checkmk 2.4.0 or newer (all editions, including Raw/Community), including 2.5.
- Linux agent host: OpenSSL and GNU `date`.
- Windows agent host: the local certificate store.
- The agent bakery rule is used on the commercial editions. On Raw, copy the agent
  plug-in onto the host yourself (see below). The check itself works on every edition.

## Installation

Download `ssl_certificates_cn-1.0.0.mkp` (see `dist/`).

### Via the GUI (Enterprise/Cloud edition)

1. **Setup > Maintenance > Extension packages**
2. **Upload package**, choose the `.mkp` file.
3. Make sure the package is **enabled** and **activate the changes**.

### Via the command line (all editions, including Raw)

```bash
# as the site user
su - <sitename>
mkp add /tmp/ssl_certificates_cn-1.0.0.mkp
mkp enable ssl_certificates_cn 1.0.0
mkp list
cmk -R
```

Removal: `mkp disable ssl_certificates_cn 1.0.0` and then
`mkp remove ssl_certificates_cn 1.0.0`.

After installation the files are in:

```
~/local/lib/python3/cmk_addons/plugins/ssl_certificates_cn/
├── agent_based/ssl_certificates_cn.py
├── rulesets/ssl_certificates_cn.py
└── checkman/ssl_certificates_cn
~/local/share/check_mk/agents/plugins/ssl_certificates_cn
~/local/share/check_mk/agents/windows/plugins/ssl_certificates_cn.ps1
~/local/lib/python3/cmk/base/cee/plugins/bakery/ssl_certificates_cn.py
```

Then deploy the agent plug-in and run a service discovery.

## Agent plug-in

**Setup > Agents > Agent rules > SSL certificates (CN naming) agent plug-in**

(Ruleset `ssl_certificates_cn`. On the commercial editions this sits with the other
agent plug-in rules. Bake the agent and update the host.)

- **Deploy the SSL certificates (CN naming) plug-in**: on by default.
- **Run asynchronously**: optional cache interval. 3600 seconds is the suggested value.
- **Directories or certificate store locations**: Linux paths start with `/`
  (a directory or one file). Windows stores start with `Cert:`
  (the default stores are `Cert:\LocalMachine\My` and `Cert:\CurrentUser\My`).
  Paths must not contain spaces.

On Raw, copy the scripts from the site paths above to the host and install them as
a local agent plug-in. A Linux config file `$MK_CONFDIR/ssl_certificates_cn` can set
`CERT_DIRS="/etc/ssl/private /etc/ssl/certs/example.pem"`. A Windows config file
`ssl_certificates_cn_cfg.ps1` can set `$CertLocations = "Cert:\LocalMachine\My"`.

The Linux plug-in skips symlinks inside directories, files ending in `_CA.crt`,
`ca-certificates.crt`, editor backups and snakeoil certificates. A path that is a
single file is still read.

## Thresholds

**Setup > Services > Service monitoring rules > Applications, Processes & Services > SSL certificates (CN naming)**

(Ruleset `ssl_certificates_cn`.)

Without a rule the remaining lifetime warns at 90 days and is critical at 60 days.
The signature algorithms `md5WithRSAEncryption` and `sha1WithRSAEncryption` warn.
**Ignore certificates that have been expired for a long time** keeps a certificate OK
after the given number of days past expiry and shows the reason in the summary.

## Development

```
src/cmk_addons_plugins/ssl_certificates_cn/   # check, rulesets, man page
src/agents/                                   # Linux and Windows agent plug-ins
src/lib/python3/cmk/base/cee/plugins/bakery/  # agent bakery
src/doc/ssl_certificates_cn/COPYING           # GPL-2.0 text shipped in the MKP
build_mkp.py
tests/
```

```bash
python3 build_mkp.py                 # -> dist/ssl_certificates_cn-1.0.0.mkp
python3 build_mkp.py --version 1.0.1
```

```bash
git clone --depth 1 --branch 2.4.0 https://github.com/Checkmk/checkmk.git /tmp/cmk
pip install pydantic
CMK_SRC=/tmp/cmk python3 tests/test_ssl_certificates_cn.py
CMK_SRC=/tmp/cmk python3 tests/test_against_cmk_source.py
```

The tests need OpenSSL on the machine that runs them. They cover common-name items,
common name plus issuer, the first-SAN choice, duplicate items, the SAN list in the
details, and the JSON the Linux agent plug-in prints.

## License

GNU General Public License v2.0, see [LICENSE](LICENSE). The original copyright of the
derived files is held by Heinlein Support GmbH (Robert Sander). Hugo Proost maintains
this variant. The MIT license at the repository root does not apply to this directory.
