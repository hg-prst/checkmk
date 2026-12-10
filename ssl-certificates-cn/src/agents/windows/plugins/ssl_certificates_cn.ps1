#!/usr/bin/pwsh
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
# Section <<<ssl_certificates_cn>>>. The subject is the certificate subject.
# subject_cn is the subject common name. SANs are collected from the
# subject alternative name extension, not from DnsNameList.

function Get-DnAttribute {
    param(
        [string]$DistinguishedName,
        [string]$Attribute
    )
    if ([string]::IsNullOrWhiteSpace($DistinguishedName)) {
        return $null
    }
    $parts = [regex]::Split($DistinguishedName, '(?<!\\),')
    foreach ($part in $parts) {
        $part = $part.Trim()
        if ($part -match '^(?i)([A-Za-z0-9.]+)\s*=\s*(.*)$') {
            if ($Matches[1] -eq $Attribute) {
                $value = $Matches[2].Trim()
                if ($value.Length -ge 2 -and $value.StartsWith('"') -and $value.EndsWith('"')) {
                    $value = $value.Substring(1, $value.Length - 2)
                }
                return $value.Replace('\,', ',').Replace('\=', '=').Replace('\+', '+')
            }
        }
    }
    return $null
}

function Get-SubjectAltNames {
    param($Certificate)
    $extension = $Certificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.17' } | Select-Object -First 1
    if (-not $extension) {
        return @()
    }
    $text = $extension.Format($false)
    if ([string]::IsNullOrWhiteSpace($text)) {
        return @()
    }
    $text = ($text -replace "`r", '' -replace "`n", ', ').Trim()
    $names = @()
    foreach ($part in ($text -split ',\s*')) {
        $part = $part.Trim()
        if (-not $part) {
            continue
        }
        switch -Regex ($part) {
            '^DNS Name=(.+)$' { $names += "DNS:$($Matches[1])"; break }
            '^IP Address=(.+)$' { $names += "IP Address:$($Matches[1])"; break }
            '^RFC822 Name=(.+)$' { $names += "email:$($Matches[1])"; break }
            '^URI=(.+)$' { $names += "URI:$($Matches[1])"; break }
            default { $names += $part }
        }
    }
    return @($names)
}

function Get-SignatureAlgorithmName {
    param($Certificate)
    $oid = [string]$Certificate.SignatureAlgorithm.Value
    switch ($oid) {
        '1.2.840.113549.1.1.4' { return 'md5WithRSAEncryption' }
        '1.2.840.113549.1.1.5' { return 'sha1WithRSAEncryption' }
        '1.2.840.113549.1.1.11' { return 'sha256WithRSAEncryption' }
        '1.2.840.113549.1.1.12' { return 'sha384WithRSAEncryption' }
        '1.2.840.113549.1.1.13' { return 'sha512WithRSAEncryption' }
        '1.2.840.113549.1.1.14' { return 'sha224WithRSAEncryption' }
        '1.2.840.10045.4.3.1' { return 'ecdsa-with-SHA224' }
        '1.2.840.10045.4.3.2' { return 'ecdsa-with-SHA256' }
        '1.2.840.10045.4.3.3' { return 'ecdsa-with-SHA384' }
        '1.2.840.10045.4.3.4' { return 'ecdsa-with-SHA512' }
        default { return [string]$Certificate.SignatureAlgorithm.FriendlyName }
    }
}

function Get-CertificateTemplateName {
    param($Certificate)
    $templateExt = $Certificate.Extensions | Where-Object { $_.Oid.Value -eq '1.3.6.1.4.1.311.20.2' } | Select-Object -First 1
    if ($templateExt) {
        return [string]::Join('', $templateExt.Format(1).Split("`r`n"))
    }
    $templateExt = $Certificate.Extensions | Where-Object { $_.Oid.Value -eq '1.3.6.1.4.1.311.21.7' } | Select-Object -First 1
    if ($templateExt) {
        $information = $templateExt.Format(1)
        if ($information -match '^\w+=(.+)\([0-9\.]+\)') {
            return [string]::Join('', $Matches[1].Split("`r`n"))
        }
        return [string]::Join('', $information.Split("`r`n"))
    }
    return $null
}

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host '<<<ssl_certificates_cn:sep(0)>>>'

$UnixEpoch = [datetime]'1970-01-01Z'
$CertLocations = @('Cert:\LocalMachine\My', 'Cert:\CurrentUser\My')

$MkConfDir = $env:MK_CONFDIR
if (-not $MkConfDir) {
    $MkConfDir = "$env:PROGRAMDATA\checkmk\agent\config"
}

$ConfigFile = Join-Path $MkConfDir 'ssl_certificates_cn_cfg.ps1'
if (Test-Path -Path $ConfigFile) {
    . $ConfigFile
}

foreach ($CertLocation in @($CertLocations)) {
    if (-not (Test-Path -Path $CertLocation)) {
        continue
    }
    foreach ($cert in Get-ChildItem -Recurse $CertLocation) {
        $subject = [string]$cert.Subject
        $issuer = [string]$cert.Issuer
        $sans = @(Get-SubjectAltNames $cert)
        $data = [ordered]@{
            starts = [int][math]::Floor(($cert.NotBefore.ToUniversalTime() - $UnixEpoch).TotalSeconds)
            expires = [int][math]::Floor(($cert.NotAfter.ToUniversalTime() - $UnixEpoch).TotalSeconds)
            subj = $subject
            subject_cn = Get-DnAttribute $subject 'CN'
            subjAltName = $sans
            thumb = [string]$cert.Thumbprint
            issuer = $issuer
            issuer_cn = Get-DnAttribute $issuer 'CN'
            issuer_o = Get-DnAttribute $issuer 'O'
            algosign = Get-SignatureAlgorithmName $cert
            template = Get-CertificateTemplateName $cert
        }
        Write-Host ($data | ConvertTo-Json -Compress)
    }
}
