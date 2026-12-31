#!/usr/bin/env python3
"""
Cisco IOS / IOS-XE Router & Firewall Configuration Analyzer
Parses a Cisco IOS or IOS-XE 'show running-config' capture, checks it against
the CIS Cisco IOS XE 17.x Benchmark v2.2.1 (falling back to CIS Cisco IOS 15
Benchmark v4.1.1 for classic IOS) and the repo's own vendor-neutral checks
(vulns.txt), maps every finding to CIS Controls v8.1, PCI DSS v4.0.1, SCF
2026.3, and exports findings + config inventory to Excel (same layout as
pa_analyzer.py / fortigate_analyzer.py / checkpoint_analyzer.py).

CIS benchmark: titles, rationale, remediation and reference data come from the
Tenable .audit files bundled in audits.tar.gz. The checks are evaluated
natively here, not by replaying the .audit regexes — an IOS running-config
only lists settings that differ from defaults.

Supports both classic IOS (12.x/15.x) and IOS-XE (16.x/17.x).

Usage:
    python cisco_ios_analyzer.py show-run.txt
    python cisco_ios_analyzer.py show-run.txt -o audit.xlsx
    python cisco_ios_analyzer.py ./configs/                 # batch mode
"""

from __future__ import annotations

import json
import re
import os
import sys
import tarfile
import argparse
from collections import defaultdict
from datetime import datetime

try:
    from pci_dss_data import PCI_REQ as _PCI_REQ
except ImportError:
    _PCI_REQ: dict[str, dict[str, str]] = {}

try:
    import openpyxl
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    print("ERROR: openpyxl is required.  Run:  pip install openpyxl")
    sys.exit(1)


# ── Colour palette (matches the other analyzers in this repo) ────────────────
C = {
    "hdr_bg":   "1F3864", "hdr_fg":   "FFFFFF",
    "critical": "C00000", "critical_l": "FFB3B3",
    "high":     "FF0000", "high_l":     "FFD9B3",
    "medium":   "FF8C00", "medium_l":   "FFF2CC",
    "low":      "0070C0", "low_l":      "BDD7EE",
    "info":     "595959", "info_l":     "F2F2F2",
    "allow":    "375623", "allow_l":    "E2EFDA",
    "deny":     "C00000", "deny_l":     "FFB3B3",
    "disabled": "A6A6A6",
    "alt_row":  "F5F5F5",
}
_thin_side = Side(style="thin", color="CCCCCC")
THIN = Border(left=_thin_side, right=_thin_side, top=_thin_side, bottom=_thin_side)


def _fill(hex_color: str) -> PatternFill:
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")


def _font(bold=False, color="000000", size=10, italic=False) -> Font:
    return Font(name="Calibri", bold=bold, color=color, size=size, italic=italic)


def _align(h="left", wrap=True) -> Alignment:
    return Alignment(horizontal=h, vertical="center", wrap_text=wrap)


# ── vulns.txt (shared vendor-agnostic vulnerability taxonomy) ────────────────
def _load_vulns(path: str) -> dict[int, str]:
    vulns: dict[int, str] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for vuln_id, line in enumerate(fh, 1):
                text = line.strip()
                if text:
                    vulns[vuln_id] = text
        return vulns
    except FileNotFoundError:
        return vulns


_VULNS: dict[int, str] | None = None


def _find_vulns_file() -> dict[int, str]:
    global _VULNS
    if _VULNS is not None:
        return _VULNS
    for path in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "vulns.txt"),
                 os.path.join(os.getcwd(), "vulns.txt")):
        vulns = _load_vulns(path)
        if vulns:
            _VULNS = vulns
            return vulns
    print("[!] Warning: vulns.txt not found — Vuln column will be empty. "
          "Place vulns.txt alongside cisco_ios_analyzer.py.")
    _VULNS = {}
    return _VULNS


# ── vuln_controls.json ───────────────────────────────────────────────────────
_VULN_CONTROLS: dict[int, dict] | None = None


def _vuln_controls() -> dict[int, dict]:
    global _VULN_CONTROLS
    if _VULN_CONTROLS is not None:
        return _VULN_CONTROLS
    _VULN_CONTROLS = {}
    vulns = _find_vulns_file()
    for path in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "vuln_controls.json"),
                 os.path.join(os.getcwd(), "vuln_controls.json")):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (FileNotFoundError, ValueError):
            continue
        stale = []
        for key, entry in data.get("vulns", {}).items():
            vid = int(key)
            if vulns.get(vid, "").casefold() != entry.get("vuln", "").casefold():
                stale.append(vid)
                continue
            _VULN_CONTROLS[vid] = entry
        if stale:
            print(f"[!] Warning: vuln_controls.json entries {stale} don't match vulns.txt — "
                  "those findings use their per-check framework mappings.")
        for cid, desc in data.get("cis_v8_desc", {}).items():
            CIS_CTRL_DESC.setdefault(cid, desc)
        for pid, desc in data.get("pci_dss_desc", {}).items():
            PCI_DSS_DESC.setdefault(pid, desc)
        return _VULN_CONTROLS
    print("[!] Warning: vuln_controls.json not found — framework columns use "
          "per-check mappings. Place vuln_controls.json alongside cisco_ios_analyzer.py.")
    return _VULN_CONTROLS


# ── audits.tar.gz locator ───────────────────────────────────────────────────
_TAR_SEARCH_SKIP_DIRS = {"__pycache__", "node_modules", "venv", ".venv", ".git"}


def _find_audits_tar() -> str | None:
    roots = list(dict.fromkeys([os.path.dirname(os.path.abspath(__file__)), os.getcwd()]))
    for base in roots:
        direct = os.path.join(base, "audits.tar.gz")
        if os.path.isfile(direct):
            return direct
    for base in roots:
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in _TAR_SEARCH_SKIP_DIRS and not d.startswith(".")]
            if "audits.tar.gz" in files:
                return os.path.join(root, "audits.tar.gz")
    return None


# ── CIS .audit catalog parser ───────────────────────────────────────────────
def _extract_quoted(field: str, block: str) -> str | None:
    m = re.search(rf'(?m)^\s*{field}\s*:\s*"((?:[^"\\]|\\.)*)"', block, re.DOTALL)
    if not m:
        return None
    return m.group(1).replace('\\\\\\"', '"').replace('\\"', '"').replace("\\\\", "\\")


def _first_para(text: str) -> str:
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    return re.sub(r'\s+', ' ', paras[0]) if paras else ""


def _parse_ios_audit(content: str, level: str) -> dict[str, dict]:
    """ID → {level, title, info, solution, reference} for every numbered
    CIS item in a CIS_Cisco_IOS*.audit file."""
    out: dict[str, dict] = {}
    blocks = re.findall(r'<(item|custom_item|report)[^>]*>(.*?)</\1>', content, re.DOTALL)
    for _kind, block in blocks:
        desc = _extract_quoted("description", block) or ""
        m = re.match(r'^(\d+(?:\.\d+)*)\s+(.*)$', desc.strip())
        if not m:
            continue
        cid, title = m.group(1), re.sub(r'\s+', ' ', m.group(2)).strip()
        info = _extract_quoted("info", block) or ""
        if cid in out and out[cid]["info"]:
            continue
        solution = (_extract_quoted("solution", block) or "").strip()
        impact = ""
        if "\nImpact:" in solution:
            solution, impact = solution.split("\nImpact:", 1)
        out[cid] = {
            "level": level, "title": title,
            "info": _first_para(info),
            "solution": solution.strip(),
            "impact": impact.strip(),
            "reference": _extract_quoted("reference", block) or "",
        }
    return out


def _refs_from_reference(reference: str, tag: str) -> list[str]:
    """IDs for one framework tag (e.g. 'CSCv8', 'PCI-DSSv4.0') from a .audit
    'reference' field, numerically sorted."""
    ids = set(re.findall(rf'(?:^|,){re.escape(tag)}\|([\d.]+)', reference))
    return sorted(ids, key=_id_key)


def _id_key(cid: str) -> tuple:
    return tuple(int(p) for p in cid.split(".") if p.isdigit())


# ── CIS Cisco IOS Audit file members ────────────────────────────────────────
CIS_AUDIT_MEMBERS_XE = {
    "L1": "portal_audits/Cisco/CIS_Cisco_IOS_XE_17.x_v2.2.1_L1.audit",
    "L2": "portal_audits/Cisco/CIS_Cisco_IOS_XE_17.x_v2.2.1_L2.audit",
}
CIS_AUDIT_MEMBERS_IOS = {
    "L1": "portal_audits/Cisco/CIS_Cisco_IOS_15_v4.1.1_Level_1.audit",
    "L2": "portal_audits/Cisco/CIS_Cisco_IOS_15_v4.1.1_Level_2.audit",
}

CIS_BENCHMARK_NAME_XE = "CIS Cisco IOS XE 17.x Benchmark v2.2.1"
CIS_BENCHMARK_NAME_IOS = "CIS Cisco IOS 15 Benchmark v4.1.1"


# ── CIS Controls v8.1 descriptions ──────────────────────────────────────────
CIS_CTRL_DESC: dict[str, str] = {
    "3.10":  "Encrypt Sensitive Data in Transit",
    "4.1":   "Establish and Maintain a Secure Configuration Process",
    "4.2":   "Establish and Maintain a Secure Configuration Process for Network Infrastructure",
    "4.3":   "Configure Automatic Session Locking on Enterprise Assets",
    "4.7":   "Manage Default Accounts on Enterprise Assets and Software",
    "4.8":   "Uninstall or Disable Unnecessary Services on Enterprise Assets and Software",
    "4.9":   "Configure Trusted DNS Servers on Enterprise Assets",
    "5.2":   "Use Unique Passwords",
    "5.4":   "Restrict Administrator Privileges to Dedicated Administrator Accounts",
    "5.6":   "Centralize Account Management",
    "6.5":   "Require MFA for Administrative Access",
    "6.7":   "Centralize Access Control",
    "6.8":   "Define and Maintain Role-Based Access Control",
    "8.2":   "Collect Audit Logs",
    "8.4":   "Standardize Time Synchronization",
    "8.5":   "Collect Detailed Audit Logs",
    "8.9":   "Centralize Audit Logs",
    "10.1":  "Deploy and Maintain Anti-Malware Software",
    "12.2":  "Establish and Maintain a Secure Network Architecture",
    "12.3":  "Securely Manage Network Infrastructure",
    "12.4":  "Establish and Maintain Architecture Diagram(s)",
    "12.6":  "Use of Secure Network Management and Communication Protocols",
    "13.3":  "Deploy a Network Intrusion Detection Solution",
    "13.4":  "Perform Traffic Filtering Between Network Segments",
    "13.8":  "Deploy a Network Intrusion Prevention Solution",
    "13.10": "Perform Application Layer Filtering",
}

# ── PCI DSS v4.0.1 descriptions ─────────────────────────────────────────────
PCI_DSS_DESC: dict[str, str] = {
    "1.2.1":  "Configuration standards for NSC rulesets are defined, implemented, and maintained",
    "1.2.5":  "All allowed services, protocols, and ports are identified and have a defined business need",
    "1.2.7":  "Configurations of NSCs are reviewed at least once every six months",
    "1.3.1":  "Inbound traffic to the CDE is restricted to what is necessary",
    "1.3.2":  "Outbound traffic from the CDE is restricted to what is necessary",
    "1.4.2":  "Inbound traffic from untrusted networks to trusted networks is restricted",
    "2.2.1":  "Configuration standards are developed, implemented, and maintained",
    "2.2.2":  "Vendor default accounts are managed",
    "2.2.4":  "Only necessary services, protocols, and functions are enabled",
    "2.2.7":  "All non-console administrative access is encrypted using strong cryptography",
    "4.2.1":  "Strong cryptography and security protocols safeguard PAN during transmission",
    "5.3.1":  "The anti-malware solution is kept current via automatic updates",
    "6.3.1":  "Security vulnerabilities are identified and managed",
    "7.2.1":  "An access control model is defined and includes granting access appropriately",
    "8.2.1":  "All user IDs and authentication credentials are managed securely",
    "8.2.8":  "If idle for more than 15 minutes, the session re-authenticates the user",
    "8.3.4":  "Invalid authentication attempts are limited to no more than 10",
    "8.3.6":  "Passwords meet minimum complexity and length requirements",
    "8.3.7":  "Passwords cannot be the same as any of the last four used",
    "8.4.1":  "MFA is implemented for all non-console administrative access",
    "10.2.1": "Audit logs are enabled and active for all system components",
    "10.2.2": "Audit logs record all individual user access to cardholder data",
    "10.3.3": "Audit log files are promptly backed up to a secure, central, internal log server",
    "10.6.1": "System clocks are synchronized using time-synchronization technology",
}


# ── CIS Cisco IOS XE 17.x v2.2.1 — built-in catalog ───────────────────────
# ID → (level, title). The .audit files supply rationale/remediation/refs when
# audits.tar.gz is present; this table keeps every check titled without it.
CIS_CATALOG: dict[str, tuple[str, str]] = {
    # 1.1.x — AAA
    "1.1.1":     ("L1", "Enable 'aaa new-model'"),
    "1.1.2":     ("L1", "Enable 'aaa authentication login'"),
    "1.1.3":     ("L1", "Enable 'aaa authentication enable default'"),
    "1.1.4":     ("L1", "Set 'login authentication for 'line vty'"),
    "1.1.5":     ("L1", "Set 'login authentication for 'ip http'"),
    "1.1.6":     ("L1", "Set 'aaa accounting' to log all privileged use commands using 'commands 15'"),
    "1.1.7":     ("L1", "Set 'aaa accounting connection'"),
    "1.1.8":     ("L1", "Set 'aaa accounting exec'"),
    "1.1.9":     ("L1", "Set 'aaa accounting network'"),
    "1.1.10":    ("L1", "Set 'aaa accounting system'"),
    # 1.2.x — access
    "1.2.1":     ("L1", "Set 'privilege 1' for local users"),
    "1.2.2":     ("L1", "Set 'transport input ssh' for 'line vty' connections"),
    "1.2.3":     ("L1", "Set 'no exec' for 'line aux 0'"),
    "1.2.4":     ("L1", "Create 'access-list' for use with 'line vty'"),
    "1.2.5":     ("L1", "Set 'access-class' for 'line vty'"),
    "1.2.6":     ("L1", "Set 'exec-timeout' to less than or equal to 10 minutes for 'line aux 0'"),
    "1.2.7":     ("L1", "Set 'exec-timeout' to less than or equal to 10 minutes 'line console 0'"),
    "1.2.8":     ("L1", "Set 'exec-timeout' to less than or equal to 10 minutes 'line vty'"),
    "1.2.9":     ("L1", "Set 'http Secure-server' limit"),
    "1.2.10":    ("L1", "Set 'exec-timeout' to less than or equal to 10 min on 'ip http'"),
    # 1.3.x — banners
    "1.3.1":     ("L1", "Set the 'banner-text' for 'banner exec'"),
    "1.3.2":     ("L1", "Set the 'banner-text' for 'banner login'"),
    "1.3.3":     ("L1", "Set the 'banner-text' for 'banner motd'"),
    # 1.4.x — passwords
    "1.4.1":     ("L1", "Set 'password' for 'enable secret'"),
    "1.4.2":     ("L1", "Enable 'service password-encryption'"),
    "1.4.3":     ("L1", "Set 'username secret' for all local users"),
    # 1.5.x — SNMP
    "1.5.1":     ("L1", "Set 'no snmp-server' to disable SNMP when unused"),
    "1.5.2":     ("L1", "Unset 'private' for 'snmp-server community'"),
    "1.5.3":     ("L1", "Unset 'public' for 'snmp-server community'"),
    "1.5.4":     ("L1", "Do not set 'RW' for any 'snmp-server community'"),
    "1.5.5":     ("L1", "Set the ACL for each 'snmp-server community'"),
    "1.5.6":     ("L1", "Create an 'access-list' for use with SNMP"),
    "1.5.7":     ("L1", "Set 'snmp-server host' when using SNMP"),
    "1.5.8":     ("L1", "Set 'snmp-server enable traps snmp'"),
    "1.5.9":     ("L1", "Set 'priv' for each 'snmp-server group' using SNMPv3"),
    "1.5.10":    ("L1", "Require 'aes 128' as minimum for 'snmp-server user' when using SNMPv3"),
    # 2.1.x — device management
    "2.1.1.1.1": ("L1", "Set the 'hostname'"),
    "2.1.1.1.2": ("L1", "Set the 'ip domain-name'"),
    "2.1.1.1.3": ("L1", "Set 'modulus' to greater than or equal to 2048 for 'crypto key generate rsa'"),
    "2.1.1.1.4": ("L1", "Set 'seconds' for 'ip ssh timeout' for 60 seconds or less"),
    "2.1.1.1.5": ("L1", "Set maximum value for 'ip ssh authentication-retries'"),
    "2.1.1.2":   ("L1", "Set version 2 for 'ip ssh version'"),
    "2.1.2":     ("L1", "Set 'no cdp run'"),
    "2.1.3":     ("L1", "Set 'no ip bootp server'"),
    "2.1.4":     ("L1", "Set 'no service dhcp'"),
    "2.1.5":     ("L1", "Set 'service tcp-keepalives-in'"),
    "2.1.6":     ("L1", "Set 'service tcp-keepalives-out'"),
    "2.1.7":     ("L1", "Set 'no service pad'"),
    # 2.2.x — logging
    "2.2.1":     ("L1", "Set 'logging enable'"),
    "2.2.2":     ("L1", "Set 'buffer size' for 'logging buffered'"),
    "2.2.3":     ("L1", "Set 'logging console critical'"),
    "2.2.4":     ("L1", "Set IP address for 'logging host'"),
    "2.2.5":     ("L1", "Set 'logging trap informational'"),
    "2.2.6":     ("L1", "Set 'service timestamps debug datetime'"),
    "2.2.7":     ("L1", "Set 'logging source interface'"),
    "2.2.8":     ("L1", "Set 'login success/failure logging'"),
    # 2.3.x — NTP
    "2.3.1.1":   ("L1", "Set 'ntp authenticate'"),
    "2.3.1.2":   ("L1", "Set 'ntp authentication-key'"),
    "2.3.1.3":   ("L1", "Set the 'ntp trusted-key'"),
    "2.3.1.4":   ("L2", "Set 'key' for each 'ntp server'"),
    "2.3.2":     ("L1", "Set 'ip address' for 'ntp server'"),
    # 2.4.x — loopback / source interface
    "2.4.1":     ("L1", "Create a single 'interface loopback'"),
    "2.4.2":     ("L1", "Set AAA 'source-interface'"),
    "2.4.3":     ("L1", "Set 'ntp source' to Loopback Interface"),
    "2.4.4":     ("L1", "Set 'ip tftp source-interface' to the Loopback Interface"),
    # 3.1.x — routing plane
    "3.1.1":     ("L1", "Set 'no ip source-route'"),
    "3.1.2":     ("L2", "Set 'no ip proxy-arp'"),
    "3.1.3":     ("L1", "Set 'no interface tunnel'"),
    "3.1.4":     ("L1", "Set 'ip verify unicast source reachable-via'"),
    # 3.2.x — border router filtering
    "3.2.1":     ("L2", "Set 'ip access-list extended' to Forbid Private Source Addresses from External Networks"),
    "3.2.2":     ("L2", "Set inbound 'ip access-group' on the External Interface"),
    # 3.3.x — routing authentication
    "3.3.1.1":   ("L2", "Set 'key chain'"),
    "3.3.1.2":   ("L2", "Set 'key'"),
    "3.3.1.3":   ("L2", "Set 'key-string'"),
    "3.3.1.4":   ("L2", "Set 'address-family ipv4 autonomous-system'"),
    "3.3.1.5":   ("L2", "Set 'af-interface default'"),
    "3.3.1.6":   ("L1", "Set 'authentication key-chain'"),
    "3.3.1.7":   ("L1", "Set 'authentication mode md5'"),
    "3.3.1.8":   ("L1", "Set 'ip authentication key-chain eigrp'"),
    "3.3.1.9":   ("L1", "Set 'ip authentication mode eigrp'"),
    "3.3.2.1":   ("L1", "Set 'authentication message-digest' for OSPF area"),
    "3.3.2.2":   ("L1", "Set 'ip ospf message-digest-key md5'"),
    "3.3.3.1":   ("L1", "Set 'neighbor password'"),
}

NO_VULN = 0

# ── Severity / vuln-ID per CIS check (fallback when .audit isn't loaded) ────
SEVERITY_BY_CIS_ID: dict[str, str] = {
    "1.1.1": "HIGH", "1.1.2": "HIGH", "1.1.3": "MEDIUM", "1.1.4": "MEDIUM",
    "1.1.5": "MEDIUM", "1.1.6": "MEDIUM", "1.1.7": "MEDIUM", "1.1.8": "MEDIUM",
    "1.1.9": "LOW", "1.1.10": "LOW",
    "1.2.1": "MEDIUM", "1.2.2": "HIGH", "1.2.3": "MEDIUM", "1.2.4": "HIGH",
    "1.2.5": "HIGH", "1.2.6": "MEDIUM", "1.2.7": "MEDIUM", "1.2.8": "MEDIUM",
    "1.2.9": "MEDIUM", "1.2.10": "MEDIUM",
    "1.3.1": "LOW", "1.3.2": "LOW", "1.3.3": "LOW",
    "1.4.1": "CRITICAL", "1.4.2": "MEDIUM", "1.4.3": "HIGH",
    "1.5.1": "MEDIUM", "1.5.2": "CRITICAL", "1.5.3": "CRITICAL", "1.5.4": "HIGH",
    "1.5.5": "MEDIUM", "1.5.6": "MEDIUM", "1.5.7": "MEDIUM", "1.5.8": "LOW",
    "1.5.9": "MEDIUM", "1.5.10": "MEDIUM",
    "2.1.1.1.1": "LOW", "2.1.1.1.2": "LOW", "2.1.1.1.3": "HIGH", "2.1.1.1.4": "MEDIUM",
    "2.1.1.1.5": "MEDIUM", "2.1.1.2": "HIGH",
    "2.1.2": "LOW", "2.1.3": "LOW", "2.1.4": "LOW", "2.1.5": "LOW", "2.1.6": "LOW", "2.1.7": "LOW",
    "2.2.1": "MEDIUM", "2.2.2": "MEDIUM", "2.2.3": "LOW", "2.2.4": "HIGH",
    "2.2.5": "MEDIUM", "2.2.6": "LOW", "2.2.7": "LOW", "2.2.8": "MEDIUM",
    "2.3.1.1": "MEDIUM", "2.3.1.2": "MEDIUM", "2.3.1.3": "MEDIUM", "2.3.1.4": "LOW",
    "2.3.2": "MEDIUM",
    "2.4.1": "LOW", "2.4.2": "LOW", "2.4.3": "LOW", "2.4.4": "LOW",
    "3.1.1": "MEDIUM", "3.1.2": "LOW", "3.1.3": "MEDIUM", "3.1.4": "MEDIUM",
    "3.2.1": "MEDIUM", "3.2.2": "MEDIUM",
    "3.3.1.1": "LOW", "3.3.1.2": "LOW", "3.3.1.3": "LOW", "3.3.1.4": "LOW",
    "3.3.1.5": "LOW", "3.3.1.6": "MEDIUM", "3.3.1.7": "MEDIUM",
    "3.3.1.8": "MEDIUM", "3.3.1.9": "MEDIUM",
    "3.3.2.1": "MEDIUM", "3.3.2.2": "MEDIUM", "3.3.3.1": "MEDIUM",
}

VULN_BY_CIS_ID: dict[str, int] = {
    "1.1.1": 39, "1.1.2": 39, "1.1.3": 39, "1.1.4": 39, "1.1.5": 39,
    "1.1.6": 32, "1.1.7": 32, "1.1.8": 32, "1.1.9": 32, "1.1.10": 32,
    "1.2.1": 39, "1.2.2": 40, "1.2.3": 40, "1.2.4": 52, "1.2.5": 52,
    "1.2.6": 23, "1.2.7": 23, "1.2.8": 23, "1.2.9": 40, "1.2.10": 23,
    "1.3.1": 48, "1.3.2": 48, "1.3.3": 48,
    "1.4.1": 2, "1.4.2": 2, "1.4.3": 2,
    "1.5.1": 53, "1.5.2": 2, "1.5.3": 2, "1.5.4": 53, "1.5.5": 52,
    "1.5.6": 52, "1.5.7": 53, "1.5.8": 53, "1.5.9": 53, "1.5.10": 33,
    "2.1.1.1.1": 4, "2.1.1.1.2": 4, "2.1.1.1.3": 33, "2.1.1.1.4": 23,
    "2.1.1.1.5": 27, "2.1.1.2": 33,
    "2.1.2": 40, "2.1.3": 40, "2.1.4": 40, "2.1.5": NO_VULN, "2.1.6": NO_VULN, "2.1.7": 40,
    "2.2.1": 32, "2.2.2": 32, "2.2.3": 32, "2.2.4": 24, "2.2.5": 32,
    "2.2.6": 32, "2.2.7": 32, "2.2.8": 32,
    "2.3.1.1": 7, "2.3.1.2": 7, "2.3.1.3": 7, "2.3.1.4": 7,
    "2.3.2": 56,
    "2.4.1": NO_VULN, "2.4.2": NO_VULN, "2.4.3": NO_VULN, "2.4.4": NO_VULN,
    "3.1.1": 40, "3.1.2": 40, "3.1.3": 40, "3.1.4": 40,
    "3.2.1": 25, "3.2.2": 25,
    "3.3.1.1": 7, "3.3.1.2": 7, "3.3.1.3": 7, "3.3.1.4": NO_VULN,
    "3.3.1.5": NO_VULN, "3.3.1.6": 7, "3.3.1.7": 7,
    "3.3.1.8": 7, "3.3.1.9": 7,
    "3.3.2.1": 7, "3.3.2.2": 7, "3.3.3.1": 7,
}

# Fallback CIS v8 / PCI / SCF per CIS check when .audit reference isn't available
CIS_V8_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["5.6"], "1.1.2": ["5.6"], "1.1.3": ["5.6"], "1.1.4": ["5.6"],
    "1.1.5": ["5.6"], "1.1.6": ["8.2", "8.5"], "1.1.7": ["8.2", "8.5"],
    "1.1.8": ["8.2", "8.5"], "1.1.9": ["8.2", "8.5"], "1.1.10": ["8.2", "8.5"],
    "1.2.1": ["5.4"], "1.2.2": ["4.8", "12.6"], "1.2.3": ["4.8"],
    "1.2.4": ["12.3"], "1.2.5": ["12.3"], "1.2.6": ["4.3"], "1.2.7": ["4.3"],
    "1.2.8": ["4.3"], "1.2.9": ["4.8", "12.6"], "1.2.10": ["4.3"],
    "1.3.1": ["4.2"], "1.3.2": ["4.2"], "1.3.3": ["4.2"],
    "1.4.1": ["5.2"], "1.4.2": ["5.2"], "1.4.3": ["5.2"],
    "1.5.1": ["4.8"], "1.5.2": ["4.7"], "1.5.3": ["4.7"], "1.5.4": ["12.3"],
    "1.5.5": ["12.3"], "1.5.6": ["12.3"], "1.5.7": ["12.3"],
    "1.5.8": ["8.2"], "1.5.9": ["12.6"], "1.5.10": ["3.10", "12.6"],
    "2.1.1.1.1": ["4.2"], "2.1.1.1.2": ["4.2"], "2.1.1.1.3": ["3.10"],
    "2.1.1.1.4": ["4.3"], "2.1.1.1.5": ["5.2"], "2.1.1.2": ["3.10", "12.6"],
    "2.1.2": ["4.8"], "2.1.3": ["4.8"], "2.1.4": ["4.8"], "2.1.5": ["4.2"],
    "2.1.6": ["4.2"], "2.1.7": ["4.8"],
    "2.2.1": ["8.2"], "2.2.2": ["8.2"], "2.2.3": ["8.2"], "2.2.4": ["8.9"],
    "2.2.5": ["8.5"], "2.2.6": ["8.2"], "2.2.7": ["8.2"], "2.2.8": ["8.2"],
    "2.3.1.1": ["8.4"], "2.3.1.2": ["8.4"], "2.3.1.3": ["8.4"], "2.3.1.4": ["8.4"],
    "2.3.2": ["8.4"],
    "2.4.1": ["12.2"], "2.4.2": ["12.2"], "2.4.3": ["12.2"], "2.4.4": ["12.2"],
    "3.1.1": ["4.8", "12.2"], "3.1.2": ["4.8", "12.2"], "3.1.3": ["12.2"],
    "3.1.4": ["13.4"],
    "3.2.1": ["13.4"], "3.2.2": ["13.4"],
    "3.3.1.1": ["12.6"], "3.3.1.2": ["12.6"], "3.3.1.3": ["12.6"],
    "3.3.1.4": ["12.6"], "3.3.1.5": ["12.6"], "3.3.1.6": ["12.6"],
    "3.3.1.7": ["12.6"], "3.3.1.8": ["12.6"], "3.3.1.9": ["12.6"],
    "3.3.2.1": ["12.6"], "3.3.2.2": ["12.6"], "3.3.3.1": ["12.6"],
}

PCI_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["8.4.1"], "1.1.2": ["8.2.1"], "1.1.3": ["8.2.1"],
    "1.1.4": ["8.2.1"], "1.1.5": ["8.2.1"],
    "1.1.6": ["10.2.2"], "1.1.7": ["10.2.2"], "1.1.8": ["10.2.2"],
    "1.1.9": ["10.2.2"], "1.1.10": ["10.2.2"],
    "1.2.1": ["7.2.1"], "1.2.2": ["2.2.4", "2.2.7"], "1.2.3": ["2.2.4"],
    "1.2.4": ["1.2.1"], "1.2.5": ["1.2.1"], "1.2.6": ["8.2.8"],
    "1.2.7": ["8.2.8"], "1.2.8": ["8.2.8"], "1.2.9": ["2.2.7"], "1.2.10": ["8.2.8"],
    "1.3.1": ["2.2.1"], "1.3.2": ["2.2.1"], "1.3.3": ["2.2.1"],
    "1.4.1": ["8.3.6"], "1.4.2": ["8.2.1"], "1.4.3": ["8.3.6"],
    "1.5.1": ["2.2.4"], "1.5.2": ["2.2.2"], "1.5.3": ["2.2.2"],
    "1.5.4": ["1.2.1"], "1.5.5": ["1.2.1"], "1.5.6": ["1.2.1"],
    "1.5.7": ["2.2.4"], "1.5.8": ["10.2.1"], "1.5.9": ["2.2.7"], "1.5.10": ["4.2.1"],
    "2.1.1.1.1": ["2.2.1"], "2.1.1.1.2": ["2.2.1"], "2.1.1.1.3": ["4.2.1"],
    "2.1.1.1.4": ["8.2.8"], "2.1.1.1.5": ["8.3.4"], "2.1.1.2": ["4.2.1"],
    "2.1.2": ["2.2.4"], "2.1.3": ["2.2.4"], "2.1.4": ["2.2.4"],
    "2.1.5": ["2.2.1"], "2.1.6": ["2.2.1"], "2.1.7": ["2.2.4"],
    "2.2.1": ["10.2.1"], "2.2.2": ["10.2.1"], "2.2.3": ["10.2.1"],
    "2.2.4": ["10.3.3"], "2.2.5": ["10.2.1"], "2.2.6": ["10.2.1"],
    "2.2.7": ["10.2.1"], "2.2.8": ["10.2.1"],
    "2.3.1.1": ["10.6.1"], "2.3.1.2": ["10.6.1"], "2.3.1.3": ["10.6.1"],
    "2.3.1.4": ["10.6.1"], "2.3.2": ["10.6.1"],
    "2.4.1": ["2.2.1"], "2.4.2": ["2.2.1"], "2.4.3": ["2.2.1"], "2.4.4": ["2.2.1"],
    "3.1.1": ["2.2.4"], "3.1.2": ["2.2.4"], "3.1.3": ["2.2.4"], "3.1.4": ["1.3.1"],
    "3.2.1": ["1.3.1"], "3.2.2": ["1.3.1"],
    "3.3.1.1": ["4.2.1"], "3.3.1.2": ["4.2.1"], "3.3.1.3": ["4.2.1"],
    "3.3.1.4": ["4.2.1"], "3.3.1.5": ["4.2.1"], "3.3.1.6": ["4.2.1"],
    "3.3.1.7": ["4.2.1"], "3.3.1.8": ["4.2.1"], "3.3.1.9": ["4.2.1"],
    "3.3.2.1": ["4.2.1"], "3.3.2.2": ["4.2.1"], "3.3.3.1": ["4.2.1"],
}

SCF_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["IAC-03", "IAC-32"], "1.1.2": ["IAC-03"], "1.1.3": ["IAC-10"],
    "1.1.4": ["IAC-03"], "1.1.5": ["IAC-03"],
    "1.1.6": ["MON-04"], "1.1.7": ["MON-04"], "1.1.8": ["MON-04"],
    "1.1.9": ["MON-04"], "1.1.10": ["MON-04"],
    "1.2.1": ["IAC-10"], "1.2.2": ["CFG-04.7", "CRY-05"], "1.2.3": ["CFG-03"],
    "1.2.4": ["NET-09", "NET-06.1"], "1.2.5": ["NET-09", "NET-06.1"],
    "1.2.6": ["CFG-04.5"], "1.2.7": ["CFG-04.5"], "1.2.8": ["CFG-04.5"],
    "1.2.9": ["CFG-04.7"], "1.2.10": ["CFG-04.5"],
    "1.3.1": ["SEA-28"], "1.3.2": ["SEA-28"], "1.3.3": ["SEA-28"],
    "1.4.1": ["IAC-14", "IAC-15"], "1.4.2": ["IAC-14"], "1.4.3": ["IAC-14"],
    "1.5.1": ["CFG-03"], "1.5.2": ["IAC-14.4"], "1.5.3": ["IAC-14.4"],
    "1.5.4": ["NET-09"], "1.5.5": ["NET-09"], "1.5.6": ["NET-09"],
    "1.5.7": ["CFG-04.7"], "1.5.8": ["MON-04"], "1.5.9": ["CRY-05"],
    "1.5.10": ["CRY-04", "CRY-05"],
    "2.1.1.1.1": ["AST-03"], "2.1.1.1.2": ["AST-03"], "2.1.1.1.3": ["CRY-04"],
    "2.1.1.1.4": ["CFG-04.5"], "2.1.1.1.5": ["CFG-04.1"], "2.1.1.2": ["CRY-04", "CRY-05"],
    "2.1.2": ["CFG-03"], "2.1.3": ["CFG-03"], "2.1.4": ["CFG-03"],
    "2.1.5": ["CFG-02"], "2.1.6": ["CFG-02"], "2.1.7": ["CFG-03"],
    "2.2.1": ["MON-04"], "2.2.2": ["MON-04"], "2.2.3": ["MON-04"],
    "2.2.4": ["MON-05"], "2.2.5": ["MON-04"], "2.2.6": ["MON-04"],
    "2.2.7": ["MON-04"], "2.2.8": ["MON-04"],
    "2.3.1.1": ["MON-11.1", "CRY-06"], "2.3.1.2": ["MON-11.1", "CRY-06"],
    "2.3.1.3": ["MON-11.1"], "2.3.1.4": ["MON-11.1"],
    "2.3.2": ["MON-11.1", "SEA-30"],
    "2.4.1": ["NET-03"], "2.4.2": ["NET-03"], "2.4.3": ["NET-03"], "2.4.4": ["NET-03"],
    "3.1.1": ["NET-03.6"], "3.1.2": ["NET-03.6"], "3.1.3": ["NET-03"],
    "3.1.4": ["NET-04.1"],
    "3.2.1": ["NET-04.1"], "3.2.2": ["NET-04.1"],
    "3.3.1.1": ["CRY-06"], "3.3.1.2": ["CRY-06"], "3.3.1.3": ["CRY-06"],
    "3.3.1.4": ["CRY-06"], "3.3.1.5": ["CRY-06"], "3.3.1.6": ["CRY-06"],
    "3.3.1.7": ["CRY-06"], "3.3.1.8": ["CRY-06"], "3.3.1.9": ["CRY-06"],
    "3.3.2.1": ["CRY-06"], "3.3.2.2": ["CRY-06"], "3.3.3.1": ["CRY-06"],
}


# ── Native checks (non-CIS-benchmark) category → framework mappings ────────
NATIVE_CHECKS: dict[str, tuple[int, list[str], list[str], list[str]]] = {
    "Weak IKE Policy":                     (33, ["3.10"],          ["4.2.1"],          ["CRY-04", "CRY-05"]),
    "Weak IPsec Transform Set":            (33, ["3.10"],          ["4.2.1"],          ["CRY-04", "CRY-05"]),
    "ACL Permits Any Source":              (25, ["13.4"],          ["1.3.1"],          ["NET-04.1"]),
    "ACL Permits Any Destination":         (25, ["13.4"],          ["1.3.2"],          ["NET-04.1"]),
    "ACL Permits Any Source+Dest":         (59, ["13.4"],          ["1.3.1", "1.3.2"], ["NET-04.1", "IAC-30"]),
    "ACL Permits Insecure Protocol":       (17, ["3.10", "4.8"],   ["2.2.4", "4.2.1"], ["CRY-05", "CFG-03"]),
    "IP Unreachables Enabled":             (40, ["4.8"],           ["2.2.4"],          ["NET-03.6"]),
    "Password Minimum Length Not Set":     (15, ["5.2"],           ["8.3.6"],          ["IAC-15.1"]),
    "No Login Block-For":                  (27, ["5.2"],           ["8.3.4"],          ["CFG-04.1"]),
}


def _cis_label(ids: list[str]) -> str:
    return " · ".join(f"CIS {i}" for i in ids)


def _pci_label(ids: list[str]) -> str:
    return " · ".join(f"PCI {i}" for i in ids)


def _scf_label(ids: list[str]) -> str:
    return " · ".join(ids)


def _fmt_list(vals: list[str], limit: int = 0) -> str:
    if not vals:
        return ""
    if limit and len(vals) > limit:
        return ", ".join(vals[:limit]) + f", … (+{len(vals) - limit} more)"
    return ", ".join(vals)


# ── IOS running-config parser ────────────────────────────────────────────────
_ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>]')
_PAGER_RE = re.compile(r'--More--\s*(?:\x08+\s*\x08+)?|\r')

INSECURE_PORTS: dict[int, str] = {
    21: "FTP", 23: "Telnet", 69: "TFTP", 80: "HTTP",
    110: "POP3", 119: "NNTP", 143: "IMAP", 161: "SNMP",
    162: "SNMP-trap", 512: "rexec", 513: "rlogin", 514: "rsh",
}

WEAK_IKE_CIPHERS = {"des", "3des"}
WEAK_IKE_HASHES = {"md5"}
WEAK_DH_GROUPS = {"1", "2", "5"}
WEAK_IPSEC_CIPHERS = {"esp-des", "esp-3des", "ah-md5-hmac", "esp-md5-hmac", "esp-null"}

DEFAULT_COMMUNITIES = {"public", "private", "community"}


class IOSParser:
    """Parses a Cisco IOS/IOS-XE show running-config capture."""

    def __init__(self, config_file: str):
        self.config_file = config_file
        self.source_label = os.path.basename(config_file)
        self.lines: list[tuple[int, str]] = []
        self.raw_lines: list[str] = []

        self.hostname = ""
        self.version_line = ""
        self.ios_version = ""
        self.platform = ""
        self.system: dict[str, tuple[str, int]] = {}
        self.interfaces: list[dict] = []
        self.acls: list[dict] = []
        self.acl_entries: list[dict] = []
        self.ntp_servers: list[dict] = []
        self.snmp_communities: list[dict] = []
        self.snmp_v3_users: list[dict] = []
        self.snmp_v3_groups: list[dict] = []
        self.snmp_hosts: list[dict] = []
        self.vty_lines: list[dict] = []
        self.console_lines: list[dict] = []
        self.aux_lines: list[dict] = []
        self.crypto_isakmp_policies: list[dict] = []
        self.crypto_transforms: list[dict] = []
        self.users: list[dict] = []
        self.aaa_config: dict[str, list[str]] = defaultdict(list)
        self.radius_servers: list[dict] = []
        self.tacacs_servers: list[dict] = []
        self.logging_hosts: list[str] = []
        self.dns_servers: list[str] = []

        self.issues: list[dict] = []
        self._seen: set[tuple[str, str]] = set()
        self.cis_results: dict[str, dict] = {}
        self.catalog: dict[str, dict] = {}
        self.cis_benchmark_name = ""
        self.cis_l1_audit_used = ""
        self.cis_l2_audit_used = ""
        self.audits_tar_path = ""

    def parse(self):
        self._load()
        self._parse_global()
        self._parse_interfaces()
        self._parse_lines()
        self._parse_acls()
        self._parse_ntp()
        self._parse_snmp()
        self._parse_crypto()
        self._parse_users()
        self._parse_aaa()
        self._parse_logging()
        self._parse_dns()
        self._parse_radius_tacacs()
        self._load_catalog()
        self._run_cis_checks()
        self._check_native()

    # ── Load & normalize ────────────────────────────────────────────────────
    def _load(self):
        try:
            with open(self.config_file, "r", encoding="utf-8", errors="replace") as fh:
                raw = fh.read()
        except FileNotFoundError:
            sys.exit(f"File not found: {self.config_file}")
        raw = _ANSI_RE.sub("", raw)
        raw = _PAGER_RE.sub("", raw)
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        self.raw_lines = raw.split("\n")
        self.lines = [(i + 1, line.rstrip()) for i, line in enumerate(self.raw_lines)]

    def _has(self, pattern: str, flags=0) -> tuple[bool, int, str]:
        pat = re.compile(pattern, flags)
        for ln, text in self.lines:
            if pat.search(text):
                return True, ln, text
        return False, 0, ""

    def _all(self, pattern: str, flags=0) -> list[tuple[int, str, re.Match]]:
        pat = re.compile(pattern, flags)
        out = []
        for ln, text in self.lines:
            m = pat.search(text)
            if m:
                out.append((ln, text, m))
        return out

    def _val(self, pattern: str, group: int = 1, flags=0) -> tuple[str, int]:
        pat = re.compile(pattern, flags)
        for ln, text in self.lines:
            m = pat.search(text)
            if m:
                return m.group(group), ln
        return "", 0

    def _sections(self, start_pattern: str) -> list[list[tuple[int, str]]]:
        all_secs = []
        current = []
        in_section = False
        for ln, text in self.lines:
            if re.match(start_pattern, text):
                if current:
                    all_secs.append(current)
                current = [(ln, text)]
                in_section = True
            elif in_section:
                if text and not text[0].isspace() and text[0] != "!":
                    all_secs.append(current)
                    current = []
                    in_section = False
                else:
                    current.append((ln, text))
        if current:
            all_secs.append(current)
        return all_secs

    # ── Global config ───────────────────────────────────────────────────────
    def _parse_global(self):
        self.hostname, _ = self._val(r'^hostname\s+(\S+)')
        self.version_line, _ = self._val(r'^version\s+(.+)$')
        if self.version_line:
            self.ios_version = self.version_line
            if re.match(r'1[67]\.', self.version_line):
                self.platform = "IOS-XE"
            else:
                self.platform = "IOS"

        self.system["Hostname"] = (self.hostname or "(not set)", 0)
        self.system["IOS Version"] = (self.ios_version or "(unknown)", 0)
        self.system["Platform"] = (self.platform or "(unknown)", 0)

        v, ln = self._val(r'^enable secret\s+(\S+)')
        if v:
            self.system["Enable Secret"] = ("configured", ln)
        else:
            v2, ln2 = self._val(r'^enable password\s+(\S+)')
            if v2:
                self.system["Enable Password"] = (v2, ln2)
            else:
                self.system["Enable Secret"] = ("NOT configured", 0)

        ok, ln, _ = self._has(r'^service password-encryption')
        self.system["Service Password-Encryption"] = ("enabled" if ok else "disabled", ln)
        ok, ln, _ = self._has(r'^service timestamps log datetime')
        self.system["Logging Timestamps"] = ("datetime" if ok else "not configured", ln)
        ok, ln, _ = self._has(r'^no ip source-route')
        self.system["IP Source Route"] = ("disabled" if ok else "enabled (default)", ln)
        ok, ln, _ = self._has(r'^ip cef\b')
        self.system["IP CEF"] = ("enabled" if ok else "not configured", ln)

        v, ln = self._val(r'^ip ssh version\s+(\d)')
        self.system["SSH Version"] = (v or "(not set)", ln)
        v, ln = self._val(r'^ip ssh time-out\s+(\d+)')
        self.system["SSH Timeout"] = (v or "(default)", ln)
        v, ln = self._val(r'^ip ssh authentication-retries\s+(\d+)')
        self.system["SSH Auth Retries"] = (v or "(default)", ln)

        ok, ln, _ = self._has(r'^ip http server\b')
        no_http, _, _ = self._has(r'^no ip http server\b')
        self.system["HTTP Server"] = ("disabled" if no_http else ("enabled" if ok else "disabled (default)"), ln)

        ok, ln, _ = self._has(r'^ip http secure-server\b')
        self.system["HTTPS Server"] = ("enabled" if ok else "disabled", ln)

        ok, ln, _ = self._has(r'^banner login')
        self.system["Login Banner"] = ("configured" if ok else "NOT configured", ln)
        ok, ln, _ = self._has(r'^banner motd')
        self.system["MOTD Banner"] = ("configured" if ok else "NOT configured", ln)
        ok, ln, _ = self._has(r'^banner exec')
        self.system["Exec Banner"] = ("configured" if ok else "NOT configured", ln)

        ok, ln, _ = self._has(r'^aaa new-model')
        self.system["AAA New-Model"] = ("enabled" if ok else "disabled", ln)

        ok, ln, _ = self._has(r'^no cdp run')
        self.system["CDP"] = ("disabled" if ok else "enabled (default)", ln)

        v, ln = self._val(r'^security passwords min-length\s+(\d+)')
        self.system["Password Min Length"] = (v or "(not set)", ln)

        v, ln = self._val(r'^login block-for\s+(.+)$')
        self.system["Login Block-For"] = (v or "(not set)", ln)

        v, ln = self._val(r'^ip domain[ -]name\s+(\S+)')
        self.system["Domain Name"] = (v or "(not set)", ln)

    # ── Interfaces ──────────────────────────────────────────────────────────
    def _parse_interfaces(self):
        for sec in self._sections(r'^interface\s+'):
            if not sec:
                continue
            first_ln, first_text = sec[0]
            m = re.match(r'^interface\s+(.+)$', first_text)
            if not m:
                continue
            name = m.group(1).strip()
            intf: dict = {
                "name": name, "line": first_ln, "shutdown": False, "description": "",
                "ip": "", "acl_in": "", "acl_out": "", "no_ip_proxy_arp": False,
                "no_ip_redirects": False, "no_ip_unreachables": False,
                "no_ip_directed_broadcast": False, "no_cdp": False,
                "switchport": False, "port_security": False,
                "urpf": False,
            }
            for ln, text in sec[1:]:
                s = text.strip()
                if s == "shutdown":
                    intf["shutdown"] = True
                elif s.startswith("description "):
                    intf["description"] = s[12:].strip()
                elif s.startswith("ip address "):
                    intf["ip"] = s[11:].strip()
                elif m2 := re.match(r'ip access-group\s+(\S+)\s+(in|out)', s):
                    if m2.group(2) == "in":
                        intf["acl_in"] = m2.group(1)
                    else:
                        intf["acl_out"] = m2.group(1)
                elif s == "no ip proxy-arp":
                    intf["no_ip_proxy_arp"] = True
                elif s == "no ip redirects":
                    intf["no_ip_redirects"] = True
                elif s == "no ip unreachables":
                    intf["no_ip_unreachables"] = True
                elif s == "no ip directed-broadcast":
                    intf["no_ip_directed_broadcast"] = True
                elif s == "no cdp enable":
                    intf["no_cdp"] = True
                elif s.startswith("switchport"):
                    intf["switchport"] = True
                elif s.startswith("switchport port-security"):
                    intf["port_security"] = True
                elif "ip verify unicast source reachable-via" in s:
                    intf["urpf"] = True
            self.interfaces.append(intf)

    # ── Line (console/vty/aux) ──────────────────────────────────────────────
    def _parse_lines(self):
        for sec in self._sections(r'^line\s+'):
            if not sec:
                continue
            first_ln, first_text = sec[0]
            m = re.match(r'^line\s+(\S+)\s*(.*)', first_text)
            if not m:
                continue
            line_type = m.group(1).lower()
            line_range = m.group(2).strip()
            info: dict = {
                "type": line_type, "range": line_range, "line": first_ln,
                "exec_timeout": "", "transport_input": "", "transport_output": "",
                "login": "", "access_class": "", "password": "", "no_exec": False,
                "login_auth": "",
            }
            for ln, text in sec[1:]:
                s = text.strip()
                if m2 := re.match(r'exec-timeout\s+(\d+)\s*(\d*)', s):
                    mins = int(m2.group(1))
                    secs = int(m2.group(2)) if m2.group(2) else 0
                    info["exec_timeout"] = f"{mins} {secs}"
                elif s.startswith("transport input "):
                    info["transport_input"] = s[16:].strip()
                elif s.startswith("transport output "):
                    info["transport_output"] = s[17:].strip()
                elif s.startswith("login authentication "):
                    info["login_auth"] = s[21:].strip()
                elif s.startswith("login ") or s == "login":
                    info["login"] = s[5:].strip() if len(s) > 5 else "login"
                elif s == "no login":
                    info["login"] = "none"
                elif s == "no exec":
                    info["no_exec"] = True
                elif s.startswith("password "):
                    info["password"] = s[9:].strip()
                elif m2 := re.match(r'access-class\s+(\S+)\s+in', s):
                    info["access_class"] = m2.group(1)
            if line_type == "con":
                self.console_lines.append(info)
            elif line_type == "vty":
                self.vty_lines.append(info)
            elif line_type == "aux":
                self.aux_lines.append(info)

    # ── ACLs ────────────────────────────────────────────────────────────────
    def _parse_acls(self):
        acl_map: dict[str, list[dict]] = defaultdict(list)

        for sec in self._sections(r'^ip access-list (extended|standard)\s+(\S+)'):
            if not sec:
                continue
            m = re.match(r'^ip access-list (extended|standard)\s+(\S+)', sec[0][1])
            if not m:
                continue
            acl_type = m.group(1)
            acl_name = m.group(2)
            for ln, text in sec[1:]:
                s = text.strip()
                if not s or s.startswith("!") or s.startswith("remark"):
                    continue
                entry = self._parse_acl_entry(s, acl_name, acl_type, ln)
                if entry:
                    acl_map[acl_name].append(entry)
                    self.acl_entries.append(entry)

        for ln, text, m in self._all(r'^access-list\s+(\d+)\s+(.+)$'):
            acl_num = m.group(1)
            rest = m.group(2).strip()
            if rest.startswith("remark"):
                continue
            num = int(acl_num)
            acl_type = "extended" if 100 <= num <= 199 or 2000 <= num <= 2699 else "standard"
            entry = self._parse_acl_entry(rest, acl_num, acl_type, ln)
            if entry:
                acl_map[acl_num].append(entry)
                self.acl_entries.append(entry)

        for name, entries in acl_map.items():
            self.acls.append({"name": name, "entries": entries})

    def _parse_acl_entry(self, text: str, acl_name: str, acl_type: str, ln: int) -> dict | None:
        action = ""
        if text.startswith("permit "):
            action = "permit"
            text = text[7:].strip()
        elif text.startswith("deny "):
            action = "deny"
            text = text[5:].strip()
        else:
            return None

        protocol = ""
        src = "any"
        dst = "any"
        src_port = ""
        dst_port = ""
        log = "log" in text.lower()

        tokens = text.split()
        idx = 0
        if acl_type == "extended" and tokens:
            protocol = tokens[0]
            idx = 1

        def read_addr(start):
            if start >= len(tokens):
                return "any", start
            tok = tokens[start]
            if tok == "any":
                return "any", start + 1
            if tok == "host":
                return f"host {tokens[start + 1]}" if start + 1 < len(tokens) else "host ?", start + 2
            if start + 1 < len(tokens) and re.match(r'\d+\.\d+\.\d+\.\d+', tok):
                return f"{tok} {tokens[start + 1]}", start + 2
            return tok, start + 1

        if acl_type == "extended":
            src, idx = read_addr(idx)
            if idx < len(tokens) and tokens[idx] in ("eq", "gt", "lt", "range", "neq"):
                op = tokens[idx]
                if op == "range" and idx + 2 < len(tokens):
                    src_port = f"{op} {tokens[idx + 1]} {tokens[idx + 2]}"
                    idx += 3
                elif idx + 1 < len(tokens):
                    src_port = f"{op} {tokens[idx + 1]}"
                    idx += 2
            dst, idx = read_addr(idx)
            if idx < len(tokens) and tokens[idx] in ("eq", "gt", "lt", "range", "neq"):
                op = tokens[idx]
                if op == "range" and idx + 2 < len(tokens):
                    dst_port = f"{op} {tokens[idx + 1]} {tokens[idx + 2]}"
                    idx += 3
                elif idx + 1 < len(tokens):
                    dst_port = f"{op} {tokens[idx + 1]}"
                    idx += 2
        else:
            src, idx = read_addr(idx)

        return {
            "acl": acl_name, "type": acl_type, "action": action,
            "protocol": protocol, "src": src, "dst": dst,
            "src_port": src_port, "dst_port": dst_port,
            "log": log, "line": ln, "raw": f"{action} {text}",
        }

    # ── NTP ─────────────────────────────────────────────────────────────────
    def _parse_ntp(self):
        for ln, text, m in self._all(r'^ntp server\s+(\S+)'):
            self.ntp_servers.append({"server": m.group(1), "line": ln, "text": text})
        auth_ok, _, _ = self._has(r'^ntp authenticate\b')
        self.system["NTP Authenticate"] = ("enabled" if auth_ok else "not configured", 0)

    # ── SNMP ────────────────────────────────────────────────────────────────
    def _parse_snmp(self):
        for ln, text, m in self._all(r'^snmp-server community\s+(\S+)\s*(RO|RW|ro|rw)?\s*(\S*)'):
            self.snmp_communities.append({
                "community": m.group(1), "mode": (m.group(2) or "RO").upper(),
                "acl": m.group(3) or "", "line": ln,
            })
        for ln, text, m in self._all(r'^snmp-server user\s+(\S+)\s+(\S+)'):
            self.snmp_v3_users.append({"user": m.group(1), "group": m.group(2), "line": ln, "text": text})
        for ln, text, m in self._all(r'^snmp-server group\s+(\S+)\s+(v3)\s+(\S+)'):
            self.snmp_v3_groups.append({
                "group": m.group(1), "version": m.group(2),
                "level": m.group(3), "line": ln,
            })
        for ln, text, m in self._all(r'^snmp-server host\s+(\S+)'):
            self.snmp_hosts.append({"host": m.group(1), "line": ln})

    # ── Crypto ──────────────────────────────────────────────────────────────
    def _parse_crypto(self):
        for sec in self._sections(r'^crypto isakmp policy\s+'):
            if not sec:
                continue
            m = re.match(r'^crypto isakmp policy\s+(\S+)', sec[0][1])
            if not m:
                continue
            pol: dict = {"id": m.group(1), "line": sec[0][0], "encryption": "", "hash": "",
                         "group": "", "auth": "", "lifetime": ""}
            for ln, text in sec[1:]:
                s = text.strip()
                if s.startswith("encryption "):
                    pol["encryption"] = s.split()[1] if len(s.split()) > 1 else ""
                elif s.startswith("hash "):
                    pol["hash"] = s.split()[1] if len(s.split()) > 1 else ""
                elif s.startswith("group "):
                    pol["group"] = s.split()[1] if len(s.split()) > 1 else ""
                elif s.startswith("authentication "):
                    pol["auth"] = s.split()[1] if len(s.split()) > 1 else ""
                elif s.startswith("lifetime "):
                    pol["lifetime"] = s.split()[1] if len(s.split()) > 1 else ""
            self.crypto_isakmp_policies.append(pol)

        for ln, text, m in self._all(r'^crypto ipsec transform-set\s+(\S+)\s+(.+)$'):
            transforms = m.group(2).strip().split()
            self.crypto_transforms.append({
                "name": m.group(1), "transforms": transforms, "line": ln,
            })

    # ── Users ───────────────────────────────────────────────────────────────
    def _parse_users(self):
        for ln, text, m in self._all(r'^username\s+(\S+)\s+(.+)$'):
            user_name = m.group(1)
            rest = m.group(2)
            priv = ""
            pw_type = ""
            if pm := re.search(r'privilege\s+(\d+)', rest):
                priv = pm.group(1)
            if "secret" in rest:
                pw_type = "secret"
                if m2 := re.match(r'.*secret\s+(\d)\s+', rest):
                    pw_type = f"secret (type {m2.group(1)})"
            elif "password" in rest:
                pw_type = "password"
                if m2 := re.match(r'.*password\s+(\d)\s+', rest):
                    pw_type = f"password (type {m2.group(1)})"
            self.users.append({
                "name": user_name, "privilege": priv, "pw_type": pw_type, "line": ln,
            })

    # ── AAA ─────────────────────────────────────────────────────────────────
    def _parse_aaa(self):
        for ln, text, _ in self._all(r'^aaa authentication\s+(.+)$'):
            self.aaa_config["authentication"].append(text.strip())
        for ln, text, _ in self._all(r'^aaa authorization\s+(.+)$'):
            self.aaa_config["authorization"].append(text.strip())
        for ln, text, _ in self._all(r'^aaa accounting\s+(.+)$'):
            self.aaa_config["accounting"].append(text.strip())

    # ── Logging ─────────────────────────────────────────────────────────────
    def _parse_logging(self):
        for ln, text, m in self._all(r'^logging(?:\s+host)?\s+(\d+\.\d+\.\d+\.\d+|\S+\.\S+\.\S+)'):
            self.logging_hosts.append(m.group(1))
        v, _ = self._val(r'^logging trap\s+(\S+)')
        self.system["Logging Trap Level"] = (v or "(default — informational)", 0)
        ok, _, _ = self._has(r'^logging buffered')
        self.system["Logging Buffered"] = ("enabled" if ok else "not configured", 0)

    # ── DNS ─────────────────────────────────────────────────────────────────
    def _parse_dns(self):
        for ln, text, m in self._all(r'^ip name-server\s+(.+)$'):
            for srv in m.group(1).split():
                if re.match(r'\d+\.\d+\.\d+\.\d+', srv) or ":" in srv:
                    self.dns_servers.append(srv)

    # ── RADIUS / TACACS+ ────────────────────────────────────────────────────
    def _parse_radius_tacacs(self):
        for ln, text, m in self._all(r'^(?:radius-server host|radius server)\s+(\S+)'):
            self.radius_servers.append({"server": m.group(1), "line": ln})
        for ln, text, m in self._all(r'^(?:tacacs-server host|tacacs server)\s+(\S+)'):
            self.tacacs_servers.append({"server": m.group(1), "line": ln})

    # ── CIS Benchmark catalog loading ───────────────────────────────────────
    def _load_catalog(self):
        tar_path = _find_audits_tar()
        if not tar_path:
            print("[!] audits.tar.gz not found — using built-in CIS titles only "
                  "(no rationale/remediation text from the benchmark).")
            return
        self.audits_tar_path = tar_path
        members = CIS_AUDIT_MEMBERS_XE if self.platform == "IOS-XE" else CIS_AUDIT_MEMBERS_IOS
        self.cis_benchmark_name = CIS_BENCHMARK_NAME_XE if self.platform == "IOS-XE" else CIS_BENCHMARK_NAME_IOS
        with tarfile.open(tar_path, "r:*") as tf:
            for level, member in members.items():
                try:
                    f = tf.extractfile(member)
                except KeyError:
                    f = None
                if f is None:
                    print(f"[!] {member} not found inside {tar_path} — {level} items use built-in titles.")
                    continue
                items = _parse_ios_audit(f.read().decode("utf-8", errors="replace"), level)
                for cid, it in items.items():
                    self.catalog.setdefault(cid, it)
                if level == "L1":
                    self.cis_l1_audit_used = os.path.basename(member)
                else:
                    self.cis_l2_audit_used = os.path.basename(member)
        if not self.cis_benchmark_name:
            self.cis_benchmark_name = CIS_BENCHMARK_NAME_XE

    # ══════════════════════════════════════════════════════════════════════════
    # CIS Benchmark checks
    # ══════════════════════════════════════════════════════════════════════════
    def _run_cis_checks(self):
        for cid in sorted(CIS_CATALOG, key=_id_key):
            fn = getattr(self, "_cis_" + cid.replace(".", "_"), None)
            if fn is None:
                continue
            try:
                res = fn()
            except Exception as exc:
                res = {"status": "MANUAL", "evidence": f"Check could not be evaluated: {exc}"}
            self._emit_cis(cid, res)

    def _cis_title(self, cid: str) -> tuple[str, str]:
        lvl, title = CIS_CATALOG.get(cid, ("", cid))
        cat = self.catalog.get(cid)
        if cat:
            lvl = cat["level"] or lvl
        return lvl, title

    def _emit_cis(self, cid: str, res: dict):
        lvl, title = self._cis_title(cid)
        cat = self.catalog.get(cid, {})
        info = cat.get("info") or f"CIS {cid}: {title}."
        solution = cat.get("solution") or "See the CIS Cisco IOS Benchmark for remediation steps."
        status = res["status"]
        sev = res.get("severity") or SEVERITY_BY_CIS_ID.get(cid, "MEDIUM")
        items = [tuple(it) + (None,) * (4 - len(it)) for it in (res.get("items") or [])]
        res_vuln = res.get("vuln", VULN_BY_CIS_ID.get(cid, NO_VULN))
        umbrella = f"[{lvl}] {cid} {title}"
        vulns_used: list[int] = []
        if status == "FAIL":
            if items:
                for obj, ev, ln, v in items:
                    v = res_vuln if v is None else v
                    vulns_used.append(v)
                    self._issue(sev, title, cid, obj, info, solution, details=ev, line=ln, vuln_id=v)
            else:
                vulns_used.append(res_vuln)
                self._issue(sev, title, cid, umbrella, info, solution,
                            details=res.get("evidence", ""), line=res.get("line", ""), vuln_id=res_vuln)
        elif status == "MANUAL":
            vulns_used.append(res_vuln)
            self._issue(res.get("severity") or "INFO", f"{title} — Manual Review Required", cid, umbrella,
                        info, solution, details=res.get("evidence", ""), line=res.get("line", ""),
                        validated=False, vuln_id=res_vuln)
        elif status == "VERIFY":
            self._issue("INFO", f"{title} — Verify Environment-Specific Value", cid, umbrella,
                        f"{title}: configured — confirm the value is what your organization requires. " + info,
                        "No action needed if the value shown is correct.",
                        details=res.get("evidence", ""), line=res.get("line", ""), validated=False,
                        vuln_id=NO_VULN)
        self.cis_results[cid] = {
            "level": lvl, "title": title, "status": status, "severity": sev if status == "FAIL" else "",
            "evidence": res.get("evidence", "") or ("; ".join(f"{o}: {e}" for o, e, _l, _v in items[:15])
                                                   + (f" … (+{len(items) - 15} more)" if len(items) > 15 else "")),
            "count": len(items),
            "vulns": [v for v in dict.fromkeys(vulns_used) if v],
        }

    # ── Issue reporter ──────────────────────────────────────────────────────
    def _issue(self, severity, category, cis_id, name, description, recommendation,
               details="", line="", vuln_id=None, validated=True):
        key = (category, name)
        if key in self._seen:
            return
        self._seen.add(key)
        cat = self.catalog.get(cis_id, {}) if cis_id else {}
        if cis_id:
            cis_ids = _refs_from_reference(cat.get("reference", ""), "CSCv8") or CIS_V8_BY_CIS_ID.get(cis_id, [])
            pci_ids = _refs_from_reference(cat.get("reference", ""), "PCI-DSSv4.0") or PCI_BY_CIS_ID.get(cis_id, [])
            scf_ids = SCF_BY_CIS_ID.get(cis_id, [])
            if vuln_id is None:
                vuln_id = VULN_BY_CIS_ID.get(cis_id)
        else:
            nat = NATIVE_CHECKS.get(category)
            cis_ids, pci_ids, scf_ids = (nat[1], nat[2], nat[3]) if nat else ([], [], [])
            if vuln_id is None and nat:
                vuln_id = nat[0]
        vuln_id = vuln_id or None
        canon = _vuln_controls().get(vuln_id) if vuln_id else None
        if canon:
            cis_ids, pci_ids, scf_ids = canon["cis_v8"], canon["pci_dss"], canon["scf"]
        self.issues.append({
            "severity": severity, "category": category, "item_id": cis_id or "",
            "rule_name": name, "line": str(line) if line else "",
            "description": description, "recommendation": recommendation, "details": details,
            "cis_controls": _cis_label(cis_ids), "cis_ids": list(cis_ids),
            "cis_benchmark": cis_id or "", "pci_dss": _pci_label(pci_ids), "pci_ids": list(pci_ids),
            "scf": _scf_label(scf_ids), "scf_ids": list(scf_ids),
            "vuln_id": vuln_id, "validated": "Y" if validated else "N",
        })

    # ══════════════════════════════════════════════════════════════════════════
    # Individual CIS Benchmark checks (1.1.x – 3.3.x)
    # ══════════════════════════════════════════════════════════════════════════

    # 1.1.x — AAA
    def _cis_1_1_1(self):
        ok, ln, _ = self._has(r'^aaa new-model')
        if ok:
            return {"status": "PASS", "evidence": "aaa new-model is configured", "line": ln}
        return {"status": "FAIL", "evidence": "aaa new-model is NOT configured", "line": ln}

    def _cis_1_1_2(self):
        ok, ln, _ = self._has(r'^aaa authentication login')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication login is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No 'aaa authentication login' configured"}

    def _cis_1_1_3(self):
        ok, ln, _ = self._has(r'^aaa authentication enable default')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication enable default is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No 'aaa authentication enable default' configured"}

    def _cis_1_1_4(self):
        items = []
        for vty in self.vty_lines:
            if not vty["login_auth"]:
                items.append((f"line vty {vty['range']}", "No 'login authentication' set", vty["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.vty_lines:
            return {"status": "NA", "evidence": "No VTY lines configured"}
        return {"status": "PASS", "evidence": "All VTY lines have login authentication"}

    def _cis_1_1_5(self):
        ok_http, _, _ = self._has(r'^ip http server\b')
        ok_https, _, _ = self._has(r'^ip http secure-server\b')
        no_http, _, _ = self._has(r'^no ip http server\b')
        if not ok_http and not ok_https:
            return {"status": "NA", "evidence": "HTTP/HTTPS server not enabled"}
        if no_http and not ok_https:
            return {"status": "NA", "evidence": "HTTP server disabled, no HTTPS"}
        ok, ln, _ = self._has(r'^ip http authentication')
        if ok:
            return {"status": "PASS", "evidence": "ip http authentication is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip http authentication' configured for HTTP/HTTPS server"}

    def _cis_1_1_6(self):
        ok = any("commands 15" in a for a in self.aaa_config.get("accounting", []))
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting commands 15 is configured"}
        return {"status": "FAIL", "evidence": "No 'aaa accounting commands 15' configured"}

    def _cis_1_1_7(self):
        ok = any("connection" in a for a in self.aaa_config.get("accounting", []))
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting connection is configured"}
        return {"status": "FAIL", "evidence": "No 'aaa accounting connection' configured"}

    def _cis_1_1_8(self):
        ok = any("exec" in a for a in self.aaa_config.get("accounting", []))
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting exec is configured"}
        return {"status": "FAIL", "evidence": "No 'aaa accounting exec' configured"}

    def _cis_1_1_9(self):
        ok = any("network" in a for a in self.aaa_config.get("accounting", []))
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting network is configured"}
        return {"status": "FAIL", "evidence": "No 'aaa accounting network' configured"}

    def _cis_1_1_10(self):
        ok = any("system" in a for a in self.aaa_config.get("accounting", []))
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting system is configured"}
        return {"status": "FAIL", "evidence": "No 'aaa accounting system' configured"}

    # 1.2.x — access
    def _cis_1_2_1(self):
        items = []
        for u in self.users:
            if u["privilege"] and int(u["privilege"]) > 1:
                items.append((f"username {u['name']}",
                              f"privilege {u['privilege']} — should be 1 (unprivileged)", u["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.users:
            return {"status": "NA", "evidence": "No local users configured"}
        return {"status": "PASS", "evidence": "All local users have privilege 1 or unset"}

    def _cis_1_2_2(self):
        items = []
        for vty in self.vty_lines:
            transport = vty["transport_input"].lower()
            if not transport or transport == "all" or "telnet" in transport:
                items.append((f"line vty {vty['range']}",
                              f"transport input = '{vty['transport_input'] or '(not set — allows all)'}'",
                              vty["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.vty_lines:
            return {"status": "NA", "evidence": "No VTY lines configured"}
        return {"status": "PASS", "evidence": "All VTY lines use 'transport input ssh'"}

    def _cis_1_2_3(self):
        for aux in self.aux_lines:
            if aux.get("no_exec"):
                return {"status": "PASS", "evidence": "line aux 0 has 'no exec'", "line": aux["line"]}
            transport = aux.get("transport_input", "").lower()
            if transport == "none":
                return {"status": "PASS", "evidence": "line aux 0 has 'transport input none'", "line": aux["line"]}
        if not self.aux_lines:
            return {"status": "NA", "evidence": "No AUX line configured"}
        return {"status": "FAIL", "evidence": "line aux 0 does not have 'no exec' or 'transport input none'",
                "line": self.aux_lines[0]["line"]}

    def _cis_1_2_4(self):
        for vty in self.vty_lines:
            if vty["access_class"]:
                return {"status": "PASS",
                        "evidence": f"VTY access-class '{vty['access_class']}' exists", "line": vty["line"]}
        if not self.vty_lines:
            return {"status": "NA", "evidence": "No VTY lines configured"}
        return {"status": "FAIL", "evidence": "No access-list configured for VTY access control"}

    def _cis_1_2_5(self):
        items = []
        for vty in self.vty_lines:
            if not vty["access_class"]:
                items.append((f"line vty {vty['range']}", "No access-class set", vty["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.vty_lines:
            return {"status": "NA", "evidence": "No VTY lines configured"}
        return {"status": "PASS", "evidence": "All VTY lines have access-class applied"}

    def _timeout_check(self, line_info: dict, label: str) -> dict:
        et = line_info.get("exec_timeout", "")
        if not et:
            return {"status": "FAIL", "evidence": f"{label}: no exec-timeout set (defaults to 10 0)",
                    "line": line_info["line"]}
        parts = et.split()
        mins = int(parts[0])
        secs = int(parts[1]) if len(parts) > 1 else 0
        total = mins * 60 + secs
        if total == 0:
            return {"status": "FAIL", "evidence": f"{label}: exec-timeout 0 0 — never times out",
                    "line": line_info["line"]}
        if total > 600:
            return {"status": "FAIL",
                    "evidence": f"{label}: exec-timeout {mins} {secs} = {total}s (> 10 min)",
                    "line": line_info["line"]}
        return {"status": "PASS", "evidence": f"{label}: exec-timeout {mins} {secs}", "line": line_info["line"]}

    def _cis_1_2_6(self):
        for aux in self.aux_lines:
            return self._timeout_check(aux, f"line aux {aux['range']}")
        return {"status": "NA", "evidence": "No AUX line configured"}

    def _cis_1_2_7(self):
        for con in self.console_lines:
            return self._timeout_check(con, f"line con {con['range']}")
        return {"status": "NA", "evidence": "No console line configured"}

    def _cis_1_2_8(self):
        items = []
        for vty in self.vty_lines:
            r = self._timeout_check(vty, f"line vty {vty['range']}")
            if r["status"] == "FAIL":
                items.append((f"line vty {vty['range']}", r["evidence"], vty["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.vty_lines:
            return {"status": "NA", "evidence": "No VTY lines configured"}
        return {"status": "PASS", "evidence": "All VTY lines have exec-timeout ≤ 10 min"}

    def _cis_1_2_9(self):
        ok, ln, _ = self._has(r'^ip http secure-server\b')
        no_http, _, _ = self._has(r'^no ip http server\b')
        if ok and no_http:
            return {"status": "PASS", "evidence": "HTTPS server enabled, HTTP disabled", "line": ln}
        ok_http, ln_http, _ = self._has(r'^ip http server\b')
        if ok_http and not no_http:
            return {"status": "FAIL",
                    "evidence": "HTTP server enabled without 'no ip http server' — use HTTPS only",
                    "line": ln_http}
        if not ok and not ok_http:
            return {"status": "NA", "evidence": "Neither HTTP nor HTTPS server is enabled"}
        return {"status": "PASS", "evidence": "HTTP server is not enabled"}

    def _cis_1_2_10(self):
        ok_http, _, _ = self._has(r'^ip http server\b')
        ok_https, _, _ = self._has(r'^ip http secure-server\b')
        if not ok_http and not ok_https:
            return {"status": "NA", "evidence": "HTTP/HTTPS server not enabled"}
        v, ln = self._val(r'^ip http timeout-policy idle\s+(\d+)')
        if v:
            if int(v) <= 600:
                return {"status": "PASS", "evidence": f"ip http timeout-policy idle {v}s", "line": ln}
            return {"status": "FAIL", "evidence": f"ip http timeout-policy idle {v}s (> 600)", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip http timeout-policy' configured — default may exceed 10 min"}

    # 1.3.x — banners
    def _cis_1_3_1(self):
        ok, ln, _ = self._has(r'^banner exec')
        if ok:
            return {"status": "VERIFY", "evidence": "banner exec is configured — verify text is appropriate", "line": ln}
        return {"status": "FAIL", "evidence": "No 'banner exec' configured"}

    def _cis_1_3_2(self):
        ok, ln, _ = self._has(r'^banner login')
        if ok:
            return {"status": "VERIFY", "evidence": "banner login is configured — verify text is appropriate", "line": ln}
        return {"status": "FAIL", "evidence": "No 'banner login' configured"}

    def _cis_1_3_3(self):
        ok, ln, _ = self._has(r'^banner motd')
        if ok:
            return {"status": "VERIFY", "evidence": "banner motd is configured — verify text is appropriate", "line": ln}
        return {"status": "FAIL", "evidence": "No 'banner motd' configured"}

    # 1.4.x — passwords
    def _cis_1_4_1(self):
        ok, ln, _ = self._has(r'^enable secret')
        if ok:
            return {"status": "PASS", "evidence": "enable secret is configured", "line": ln}
        ok2, ln2, _ = self._has(r'^enable password')
        if ok2:
            return {"status": "FAIL", "evidence": "'enable password' configured instead of 'enable secret'", "line": ln2}
        return {"status": "FAIL", "evidence": "No 'enable secret' configured"}

    def _cis_1_4_2(self):
        ok, ln, _ = self._has(r'^service password-encryption')
        if ok:
            return {"status": "PASS", "evidence": "service password-encryption is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "'service password-encryption' is not enabled"}

    def _cis_1_4_3(self):
        items = []
        for u in self.users:
            if "password" in u["pw_type"] and "secret" not in u["pw_type"]:
                items.append((f"username {u['name']}", f"Uses '{u['pw_type']}' instead of 'secret'", u["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.users:
            return {"status": "NA", "evidence": "No local users configured"}
        return {"status": "PASS", "evidence": "All local users use 'secret'"}

    # 1.5.x — SNMP
    def _cis_1_5_1(self):
        if not self.snmp_communities and not self.snmp_v3_users:
            return {"status": "PASS", "evidence": "No SNMP configured (communities or v3 users)"}
        return {"status": "VERIFY",
                "evidence": f"SNMP is configured ({len(self.snmp_communities)} communities, "
                            f"{len(self.snmp_v3_users)} v3 users) — verify SNMP is needed"}

    def _cis_1_5_2(self):
        for c in self.snmp_communities:
            if c["community"].lower() == "private":
                return {"status": "FAIL", "evidence": "snmp-server community 'private' is configured",
                        "line": c["line"]}
        return {"status": "PASS", "evidence": "No 'private' community string found"}

    def _cis_1_5_3(self):
        for c in self.snmp_communities:
            if c["community"].lower() == "public":
                return {"status": "FAIL", "evidence": "snmp-server community 'public' is configured",
                        "line": c["line"]}
        return {"status": "PASS", "evidence": "No 'public' community string found"}

    def _cis_1_5_4(self):
        items = []
        for c in self.snmp_communities:
            if c["mode"] == "RW":
                items.append((f"community '{c['community']}'",
                              f"RW community — should not exist or be RO", c["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "No RW SNMP communities found"}

    def _cis_1_5_5(self):
        items = []
        for c in self.snmp_communities:
            if not c["acl"]:
                items.append((f"community '{c['community']}'", "No ACL applied", c["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.snmp_communities:
            return {"status": "NA", "evidence": "No SNMP communities configured"}
        return {"status": "PASS", "evidence": "All SNMP communities have an ACL"}

    def _cis_1_5_6(self):
        if not self.snmp_communities:
            return {"status": "NA", "evidence": "No SNMP communities configured"}
        acl_names = {c["acl"] for c in self.snmp_communities if c["acl"]}
        if acl_names:
            return {"status": "PASS", "evidence": f"SNMP ACL(s): {', '.join(sorted(acl_names))}"}
        return {"status": "FAIL", "evidence": "No access-list configured for SNMP access control"}

    def _cis_1_5_7(self):
        if not self.snmp_communities and not self.snmp_v3_users:
            return {"status": "NA", "evidence": "SNMP not configured"}
        if self.snmp_hosts:
            return {"status": "PASS",
                    "evidence": f"snmp-server host(s): {', '.join(h['host'] for h in self.snmp_hosts)}"}
        return {"status": "FAIL", "evidence": "SNMP is configured but no 'snmp-server host' set for traps"}

    def _cis_1_5_8(self):
        ok, ln, _ = self._has(r'^snmp-server enable traps snmp')
        if ok:
            return {"status": "PASS", "evidence": "snmp-server enable traps snmp is configured", "line": ln}
        if not self.snmp_communities and not self.snmp_v3_users:
            return {"status": "NA", "evidence": "SNMP not configured"}
        return {"status": "FAIL", "evidence": "'snmp-server enable traps snmp' not configured"}

    def _cis_1_5_9(self):
        if not self.snmp_v3_groups:
            if not self.snmp_v3_users:
                return {"status": "NA", "evidence": "No SNMPv3 configured"}
            return {"status": "MANUAL", "evidence": "SNMPv3 users exist but no v3 group visible in config"}
        items = []
        for g in self.snmp_v3_groups:
            if g["level"].lower() != "priv":
                items.append((f"group {g['group']}",
                              f"v3 level '{g['level']}' — should be 'priv'", g["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMPv3 groups use 'priv' security level"}

    def _cis_1_5_10(self):
        if not self.snmp_v3_users:
            return {"status": "NA", "evidence": "No SNMPv3 users configured"}
        items = []
        for u in self.snmp_v3_users:
            text = u.get("text", "")
            if "aes 128" not in text.lower() and "aes 256" not in text.lower() and "aes128" not in text.lower():
                if "priv" not in text.lower():
                    items.append((f"user {u['user']}", "No privacy protocol (aes 128+) configured", u["line"]))
                elif "des" in text.lower() and "aes" not in text.lower():
                    items.append((f"user {u['user']}", "Uses DES instead of AES 128+", u["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMPv3 users use AES 128+ privacy"}

    # 2.1.x — device management
    def _cis_2_1_1_1_1(self):
        if self.hostname:
            return {"status": "PASS", "evidence": f"hostname {self.hostname}"}
        return {"status": "FAIL", "evidence": "No hostname configured"}

    def _cis_2_1_1_1_2(self):
        v, ln = self._val(r'^ip domain[ -]name\s+(\S+)')
        if v:
            return {"status": "PASS", "evidence": f"ip domain-name {v}", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip domain-name' configured (needed for SSH key generation)"}

    def _cis_2_1_1_1_3(self):
        v, ln = self._val(r'^crypto key generate rsa.*modulus\s+(\d+)')
        if not v:
            v2, ln2 = self._val(r'^ip ssh rsa keypair-name')
            if v2:
                return {"status": "VERIFY", "evidence": "RSA key-pair name set — verify modulus ≥ 2048", "line": ln2}
            return {"status": "MANUAL",
                    "evidence": "No 'crypto key generate rsa' visible in config — verify SSH key modulus ≥ 2048 with 'show crypto key mypubkey rsa'"}
        if int(v) >= 2048:
            return {"status": "PASS", "evidence": f"RSA modulus {v} bits", "line": ln}
        return {"status": "FAIL", "evidence": f"RSA modulus {v} bits — must be ≥ 2048", "line": ln}

    def _cis_2_1_1_1_4(self):
        v, ln = self._val(r'^ip ssh time-out\s+(\d+)')
        if v:
            if int(v) <= 60:
                return {"status": "PASS", "evidence": f"ip ssh time-out {v}", "line": ln}
            return {"status": "FAIL", "evidence": f"ip ssh time-out {v} (> 60 seconds)", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip ssh time-out' configured"}

    def _cis_2_1_1_1_5(self):
        v, ln = self._val(r'^ip ssh authentication-retries\s+(\d+)')
        if v:
            if int(v) <= 3:
                return {"status": "PASS", "evidence": f"ip ssh authentication-retries {v}", "line": ln}
            return {"status": "FAIL", "evidence": f"ip ssh authentication-retries {v} (> 3)", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip ssh authentication-retries' configured — default is 3"}

    def _cis_2_1_1_2(self):
        v, ln = self._val(r'^ip ssh version\s+(\d)')
        if v == "2":
            return {"status": "PASS", "evidence": "ip ssh version 2", "line": ln}
        if v == "1":
            return {"status": "FAIL", "evidence": "ip ssh version 1 — must be version 2", "line": ln}
        return {"status": "FAIL", "evidence": "No 'ip ssh version' configured — should be set to 2"}

    def _cis_2_1_2(self):
        ok, ln, _ = self._has(r'^no cdp run')
        if ok:
            return {"status": "PASS", "evidence": "CDP is disabled globally", "line": ln}
        return {"status": "FAIL", "evidence": "CDP is enabled (default) — configure 'no cdp run'"}

    def _cis_2_1_3(self):
        ok, ln, _ = self._has(r'^no ip bootp server')
        if ok:
            return {"status": "PASS", "evidence": "ip bootp server disabled", "line": ln}
        return {"status": "FAIL", "evidence": "'no ip bootp server' not configured"}

    def _cis_2_1_4(self):
        ok, ln, _ = self._has(r'^no service dhcp')
        if ok:
            return {"status": "PASS", "evidence": "DHCP service disabled", "line": ln}
        ok2, ln2, _ = self._has(r'^service dhcp')
        if ok2:
            return {"status": "FAIL", "evidence": "DHCP service is enabled", "line": ln2}
        return {"status": "FAIL", "evidence": "'no service dhcp' not configured — DHCP may be on by default"}

    def _cis_2_1_5(self):
        ok, ln, _ = self._has(r'^service tcp-keepalives-in')
        if ok:
            return {"status": "PASS", "evidence": "service tcp-keepalives-in is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'service tcp-keepalives-in' not configured"}

    def _cis_2_1_6(self):
        ok, ln, _ = self._has(r'^service tcp-keepalives-out')
        if ok:
            return {"status": "PASS", "evidence": "service tcp-keepalives-out is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'service tcp-keepalives-out' not configured"}

    def _cis_2_1_7(self):
        ok, ln, _ = self._has(r'^no service pad')
        if ok:
            return {"status": "PASS", "evidence": "service pad disabled", "line": ln}
        return {"status": "FAIL", "evidence": "'no service pad' not configured"}

    # 2.2.x — logging
    def _cis_2_2_1(self):
        ok, ln, _ = self._has(r'^logging on')
        no_log, _, _ = self._has(r'^no logging on')
        if no_log:
            return {"status": "FAIL", "evidence": "'no logging on' — logging is disabled"}
        if ok:
            return {"status": "PASS", "evidence": "logging on", "line": ln}
        return {"status": "PASS", "evidence": "logging is on by default (no 'no logging on' found)"}

    def _cis_2_2_2(self):
        ok, ln, txt = self._has(r'^logging buffered\s+(\d+)')
        if ok:
            m = re.search(r'logging buffered\s+(\d+)', txt)
            size = int(m.group(1)) if m else 0
            if size >= 64000:
                return {"status": "PASS", "evidence": f"logging buffered {size}", "line": ln}
            return {"status": "FAIL", "evidence": f"logging buffered {size} (< 64000)", "line": ln}
        ok2, ln2, _ = self._has(r'^logging buffered')
        if ok2:
            return {"status": "VERIFY", "evidence": "logging buffered is set — verify size ≥ 64000", "line": ln2}
        return {"status": "FAIL", "evidence": "'logging buffered' not configured"}

    def _cis_2_2_3(self):
        ok, ln, txt = self._has(r'^logging console\s+(\S+)')
        if ok:
            level = re.search(r'logging console\s+(\S+)', txt).group(1)
            crit_levels = {"emergencies", "alerts", "critical", "0", "1", "2"}
            if level.lower() in crit_levels:
                return {"status": "PASS", "evidence": f"logging console {level}", "line": ln}
            return {"status": "FAIL", "evidence": f"logging console {level} — should be 'critical' or higher",
                    "line": ln}
        return {"status": "FAIL", "evidence": "'logging console critical' not configured"}

    def _cis_2_2_4(self):
        if self.logging_hosts:
            return {"status": "PASS",
                    "evidence": f"logging host(s): {', '.join(self.logging_hosts)}"}
        return {"status": "FAIL", "evidence": "No 'logging host' configured"}

    def _cis_2_2_5(self):
        v, ln = self._val(r'^logging trap\s+(\S+)')
        if v:
            info_levels = {"informational", "debugging", "6", "7"}
            if v.lower() in info_levels:
                return {"status": "PASS", "evidence": f"logging trap {v}", "line": ln}
            return {"status": "FAIL", "evidence": f"logging trap {v} — should be 'informational' or more verbose",
                    "line": ln}
        return {"status": "FAIL", "evidence": "'logging trap' not configured — should be 'informational'"}

    def _cis_2_2_6(self):
        ok, ln, _ = self._has(r'^service timestamps debug datetime')
        if ok:
            return {"status": "PASS", "evidence": "service timestamps debug datetime", "line": ln}
        return {"status": "FAIL", "evidence": "'service timestamps debug datetime' not configured"}

    def _cis_2_2_7(self):
        ok, ln, _ = self._has(r'^logging source-interface')
        if ok:
            return {"status": "PASS", "evidence": "logging source-interface is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'logging source-interface' not configured"}

    def _cis_2_2_8(self):
        ok, ln, _ = self._has(r'^login on-(?:success|failure) log')
        if ok:
            return {"status": "PASS", "evidence": "login success/failure logging is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'login on-success log' / 'login on-failure log' not configured"}

    # 2.3.x — NTP
    def _cis_2_3_1_1(self):
        ok, ln, _ = self._has(r'^ntp authenticate\b')
        if ok:
            return {"status": "PASS", "evidence": "ntp authenticate is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'ntp authenticate' not configured"}

    def _cis_2_3_1_2(self):
        ok, ln, _ = self._has(r'^ntp authentication-key')
        if ok:
            return {"status": "PASS", "evidence": "ntp authentication-key is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'ntp authentication-key' not configured"}

    def _cis_2_3_1_3(self):
        ok, ln, _ = self._has(r'^ntp trusted-key')
        if ok:
            return {"status": "PASS", "evidence": "ntp trusted-key is configured", "line": ln}
        return {"status": "FAIL", "evidence": "'ntp trusted-key' not configured"}

    def _cis_2_3_1_4(self):
        items = []
        for n in self.ntp_servers:
            if "key" not in n["text"].lower():
                items.append((f"ntp server {n['server']}", "No 'key' parameter", n["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.ntp_servers:
            return {"status": "FAIL", "evidence": "No NTP servers configured"}
        return {"status": "PASS", "evidence": "All NTP servers have a key parameter"}

    def _cis_2_3_2(self):
        if self.ntp_servers:
            return {"status": "PASS",
                    "evidence": f"NTP server(s): {', '.join(n['server'] for n in self.ntp_servers)}"}
        return {"status": "FAIL", "evidence": "No 'ntp server' configured"}

    # 2.4.x — loopback / source interface
    def _cis_2_4_1(self):
        for intf in self.interfaces:
            if re.match(r'Loopback', intf["name"], re.I):
                return {"status": "PASS", "evidence": f"Interface {intf['name']} exists", "line": intf["line"]}
        return {"status": "FAIL", "evidence": "No loopback interface configured"}

    def _cis_2_4_2(self):
        ok, ln, _ = self._has(r'(?:tacacs|radius).*source-interface')
        if ok:
            return {"status": "PASS", "evidence": "AAA source-interface is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No AAA source-interface configured"}

    def _cis_2_4_3(self):
        ok, ln, txt = self._has(r'^ntp source\s+')
        if ok:
            if re.search(r'Loopback', txt, re.I):
                return {"status": "PASS", "evidence": f"ntp source set to loopback: {txt.strip()}", "line": ln}
            return {"status": "FAIL",
                    "evidence": f"ntp source is set but not to Loopback: {txt.strip()}", "line": ln}
        return {"status": "FAIL", "evidence": "'ntp source' not set to a Loopback interface"}

    def _cis_2_4_4(self):
        ok, ln, txt = self._has(r'^ip tftp source-interface\s+')
        if ok:
            if re.search(r'Loopback', txt, re.I):
                return {"status": "PASS", "evidence": f"ip tftp source-interface set to loopback", "line": ln}
            return {"status": "FAIL",
                    "evidence": f"ip tftp source-interface not set to Loopback: {txt.strip()}", "line": ln}
        return {"status": "FAIL", "evidence": "'ip tftp source-interface' not configured"}

    # 3.1.x — routing plane
    def _cis_3_1_1(self):
        ok, ln, _ = self._has(r'^no ip source-route')
        if ok:
            return {"status": "PASS", "evidence": "ip source-route is disabled", "line": ln}
        return {"status": "FAIL", "evidence": "'no ip source-route' not configured — source routing is enabled"}

    def _cis_3_1_2(self):
        items = []
        for intf in self.interfaces:
            if re.match(r'^(Loopback|Null)', intf["name"], re.I):
                continue
            if intf["ip"] and not intf["switchport"] and not intf["shutdown"]:
                if not intf["no_ip_proxy_arp"]:
                    items.append((intf["name"], "ip proxy-arp enabled (default)", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All active L3 interfaces have 'no ip proxy-arp'"}

    def _cis_3_1_3(self):
        tunnels = [i for i in self.interfaces if re.match(r'Tunnel', i["name"], re.I)]
        if tunnels:
            return {"status": "MANUAL",
                    "evidence": f"{len(tunnels)} tunnel interface(s) found — verify each is required: "
                                + ", ".join(t["name"] for t in tunnels[:10]),
                    "line": tunnels[0]["line"]}
        return {"status": "PASS", "evidence": "No tunnel interfaces configured"}

    def _cis_3_1_4(self):
        items = []
        for intf in self.interfaces:
            if re.match(r'^(Loopback|Null|Tunnel)', intf["name"], re.I):
                continue
            if intf["ip"] and not intf["switchport"] and not intf["shutdown"]:
                if not intf["urpf"]:
                    items.append((intf["name"], "No uRPF (ip verify unicast source reachable-via) configured",
                                  intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All active L3 interfaces have uRPF configured"}

    # 3.2.x — border router filtering (manual / environment-specific)
    def _cis_3_2_1(self):
        return {"status": "MANUAL",
                "evidence": "Verify an extended ACL exists that denies RFC 1918 / bogon source addresses on external interfaces"}

    def _cis_3_2_2(self):
        return {"status": "MANUAL",
                "evidence": "Verify inbound ip access-group is applied on all external-facing interfaces"}

    # 3.3.x — routing authentication (many are environment-specific)
    def _cis_3_3_1_1(self):
        ok, ln, _ = self._has(r'^key chain\s+')
        if ok:
            return {"status": "PASS", "evidence": "key chain is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No 'key chain' configured for routing protocol authentication"}

    def _cis_3_3_1_2(self):
        ok, ln, _ = self._has(r'^\s+key\s+\d+')
        if ok:
            return {"status": "PASS", "evidence": "key ID is configured in key chain", "line": ln}
        return {"status": "FAIL", "evidence": "No key ID configured in key chain"}

    def _cis_3_3_1_3(self):
        ok, ln, _ = self._has(r'^\s+key-string\s+')
        if ok:
            return {"status": "PASS", "evidence": "key-string is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No 'key-string' configured in key chain"}

    def _cis_3_3_1_4(self):
        ok, ln, _ = self._has(r'address-family ipv4 autonomous-system')
        if ok:
            return {"status": "PASS", "evidence": "address-family ipv4 autonomous-system configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "MANUAL", "evidence": "EIGRP is configured — verify address-family ipv4 autonomous-system"}

    def _cis_3_3_1_5(self):
        ok, ln, _ = self._has(r'af-interface default')
        if ok:
            return {"status": "PASS", "evidence": "af-interface default configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "MANUAL", "evidence": "EIGRP configured — verify af-interface default is set"}

    def _cis_3_3_1_6(self):
        ok, ln, _ = self._has(r'authentication key-chain')
        if ok:
            return {"status": "PASS", "evidence": "EIGRP authentication key-chain configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "FAIL", "evidence": "EIGRP configured without 'authentication key-chain'"}

    def _cis_3_3_1_7(self):
        ok, ln, _ = self._has(r'authentication mode')
        if ok:
            return {"status": "PASS", "evidence": "EIGRP authentication mode configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "FAIL", "evidence": "EIGRP configured without 'authentication mode'"}

    def _cis_3_3_1_8(self):
        ok, ln, _ = self._has(r'ip authentication key-chain eigrp')
        if ok:
            return {"status": "PASS", "evidence": "ip authentication key-chain eigrp configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "FAIL", "evidence": "EIGRP configured without 'ip authentication key-chain eigrp'"}

    def _cis_3_3_1_9(self):
        ok, ln, _ = self._has(r'ip authentication mode eigrp')
        if ok:
            return {"status": "PASS", "evidence": "ip authentication mode eigrp configured", "line": ln}
        ok2, _, _ = self._has(r'^router eigrp')
        if not ok2:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        return {"status": "FAIL", "evidence": "EIGRP configured without 'ip authentication mode eigrp'"}

    def _cis_3_3_2_1(self):
        ok, ln, _ = self._has(r'area\s+\d+\s+authentication message-digest')
        if ok:
            return {"status": "PASS", "evidence": "OSPF area authentication message-digest configured", "line": ln}
        ok2, _, _ = self._has(r'^router ospf')
        if not ok2:
            return {"status": "NA", "evidence": "OSPF not configured"}
        return {"status": "FAIL", "evidence": "OSPF configured without 'area <id> authentication message-digest'"}

    def _cis_3_3_2_2(self):
        ok, ln, _ = self._has(r'ip ospf message-digest-key')
        if ok:
            return {"status": "PASS", "evidence": "ip ospf message-digest-key configured", "line": ln}
        ok2, _, _ = self._has(r'^router ospf')
        if not ok2:
            return {"status": "NA", "evidence": "OSPF not configured"}
        return {"status": "FAIL", "evidence": "OSPF configured without 'ip ospf message-digest-key'"}

    def _cis_3_3_3_1(self):
        ok, ln, _ = self._has(r'neighbor\s+\S+\s+.*password')
        if ok:
            return {"status": "PASS", "evidence": "BGP neighbor password configured", "line": ln}
        ok2, _, _ = self._has(r'^router bgp')
        if not ok2:
            return {"status": "NA", "evidence": "BGP not configured"}
        items = []
        for ln2, text, m in self._all(r'^\s+neighbor\s+(\S+)'):
            if "password" not in text.lower():
                items.append((f"neighbor {m.group(1)}", "No password configured", ln2))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "FAIL", "evidence": "BGP configured without neighbor passwords"}

    # ══════════════════════════════════════════════════════════════════════════
    # Native (non-CIS) security checks
    # ══════════════════════════════════════════════════════════════════════════
    def _check_native(self):
        self._check_crypto()
        self._check_acls()
        self._check_interfaces_native()
        self._check_passwords_native()

    def _check_crypto(self):
        for pol in self.crypto_isakmp_policies:
            weak = []
            if pol["encryption"].lower() in WEAK_IKE_CIPHERS:
                weak.append(f"encryption {pol['encryption']}")
            if pol["hash"].lower() in WEAK_IKE_HASHES:
                weak.append(f"hash {pol['hash']}")
            if pol["group"] in WEAK_DH_GROUPS:
                weak.append(f"DH group {pol['group']}")
            if weak:
                self._issue("HIGH", "Weak IKE Policy", "",
                            f"isakmp policy {pol['id']}",
                            f"IKE policy {pol['id']} uses weak parameters: {', '.join(weak)}.",
                            "Use AES-256 encryption, SHA-256+ hash, and DH group 14+.",
                            line=pol["line"], vuln_id=33)

        for ts in self.crypto_transforms:
            weak = [t for t in ts["transforms"] if t.lower() in WEAK_IPSEC_CIPHERS]
            if weak:
                self._issue("HIGH", "Weak IPsec Transform Set", "",
                            f"transform-set {ts['name']}",
                            f"IPsec transform-set '{ts['name']}' includes weak algorithms: "
                            f"{', '.join(weak)}.",
                            "Use esp-aes 256 and esp-sha256-hmac or stronger.",
                            line=ts["line"], vuln_id=33)

    def _check_acls(self):
        for acl in self.acls:
            permit_entries = [e for e in acl["entries"] if e["action"] == "permit"]
            for e in permit_entries:
                is_any_src = e["src"] == "any"
                is_any_dst = e["dst"] == "any"
                if is_any_src and is_any_dst:
                    self._issue("HIGH", "ACL Permits Any Source+Dest", "",
                                f"ACL {acl['name']} ({e.get('protocol', 'ip')})",
                                f"ACL {acl['name']} permits traffic from any to any.",
                                "Restrict source and destination to required networks.",
                                details=e["raw"], line=e["line"])
                elif is_any_src:
                    self._issue("MEDIUM", "ACL Permits Any Source", "",
                                f"ACL {acl['name']}",
                                f"ACL {acl['name']} permits traffic from any source.",
                                "Restrict the source address.",
                                details=e["raw"], line=e["line"])

                if e["dst_port"]:
                    for port, proto_name in INSECURE_PORTS.items():
                        if f"eq {port}" in e["dst_port"] or f"eq {proto_name.lower()}" in e["dst_port"].lower():
                            self._issue("MEDIUM", "ACL Permits Insecure Protocol", "",
                                        f"ACL {acl['name']} ({proto_name})",
                                        f"ACL {acl['name']} permits {proto_name} ({e['protocol']} "
                                        f"port {port}), which is a cleartext/insecure protocol.",
                                        f"Remove or replace {proto_name} with its encrypted equivalent.",
                                        details=e["raw"], line=e["line"])
                            break

    def _check_interfaces_native(self):
        for intf in self.interfaces:
            name = intf["name"]
            if re.match(r'^(Loopback|Null|Tunnel)', name, re.I):
                continue
            is_l3 = bool(intf["ip"]) and not intf["switchport"]
            is_up = not intf["shutdown"]
            if is_up and is_l3 and not intf["no_ip_unreachables"]:
                self._issue("INFO", "IP Unreachables Enabled", "",
                            name,
                            f"ICMP unreachables are enabled on {name}. This can aid network reconnaissance.",
                            "Consider 'no ip unreachables' on external-facing interfaces.",
                            line=intf["line"])

    def _check_passwords_native(self):
        v, ln = self._val(r'^security passwords min-length\s+(\d+)')
        if not v:
            self._issue("MEDIUM", "Password Minimum Length Not Set", "",
                        "(global)",
                        "No 'security passwords min-length' configured.",
                        "Configure 'security passwords min-length 10'.")

        v, ln = self._val(r'^login block-for\s+(.+)$')
        if not v:
            ok, _, _ = self._has(r'^aaa new-model')
            if ok:
                self._issue("MEDIUM", "No Login Block-For", "",
                            "(global)",
                            "No 'login block-for' configured. Brute-force login attempts are not rate-limited.",
                            "Configure 'login block-for 120 attempts 3 within 60'.")


# ══════════════════════════════════════════════════════════════════════════════
# Excel Reporter
# ══════════════════════════════════════════════════════════════════════════════
class ExcelReporter:
    SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    SEV_COLORS = {
        "CRITICAL": (C["critical"], C["critical_l"]),
        "HIGH":     (C["high"],     C["high_l"]),
        "MEDIUM":   (C["medium"],   C["medium_l"]),
        "LOW":      (C["low"],      C["low_l"]),
        "INFO":     (C["info"],     C["info_l"]),
    }
    STATUS_COLORS = {
        "PASS":   ("1A5C3A", "E2EFDA"),
        "FAIL":   (C["critical"], C["critical_l"]),
        "MANUAL": ("7B2D8B", "F2E6F9"),
        "VERIFY": ("0070C0", "D6EAF8"),
        "NA":     (C["info"], C["info_l"]),
    }

    def __init__(self, parser: IOSParser, output_file: str):
        self.p = parser
        self.out = output_file
        self.wb = openpyxl.Workbook()
        self.wb.remove(self.wb.active)
        self._vulns = _find_vulns_file()

    def _hdr(self, ws, headers, row=1):
        for col, h in enumerate(headers, 1):
            c = ws.cell(row=row, column=col, value=h)
            c.fill = _fill(C["hdr_bg"])
            c.font = _font(bold=True, color=C["hdr_fg"])
            c.alignment = _align("center", wrap=False)
            c.border = THIN
        ws.row_dimensions[row].height = 28

    def _row_fill(self, row_idx, disabled=False):
        if disabled:
            return C["info_l"]
        return C["alt_row"] if row_idx % 2 == 0 else None

    def _set_widths(self, ws, widths):
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def _title(self, ws, title, subtitle, color):
        ws.merge_cells("A1:F1")
        t = ws["A1"]
        t.value = title
        t.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
        t.fill = _fill(color)
        t.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 36
        ws.merge_cells("A2:F2")
        s = ws["A2"]
        s.value = subtitle
        s.font = _font(italic=True, color=C["info"], size=9)
        s.fill = _fill("F2F2F2")
        s.alignment = _align("center", wrap=False)
        ws.row_dimensions[2].height = 16

    # ── Summary ──────────────────────────────────────────────────────────────
    def _sheet_summary(self):
        ws = self.wb.create_sheet("Summary", 0)
        ws.sheet_view.showGridLines = False

        ws.merge_cells("A1:F1")
        c = ws["A1"]
        c.value = "Cisco IOS / IOS-XE — Configuration Security Report"
        c.font = Font(name="Calibri", bold=True, size=16, color="FFFFFF")
        c.fill = _fill(C["hdr_bg"])
        c.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 42

        ws.merge_cells("A2:F2")
        c = ws["A2"]
        c.value = (f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}    "
                   f"Source: {self.p.source_label}")
        c.font = _font(italic=True, color="595959", size=9)
        c.fill = _fill("F2F2F2")
        c.alignment = _align("center", wrap=False)
        ws.row_dimensions[2].height = 18

        row = 4
        p = self.p

        def section_header(label):
            nonlocal row
            ws.cell(row=row, column=1).value = label
            ws.cell(row=row, column=1).font = _font(bold=True, color=C["hdr_bg"], size=12)
            row += 1

        def kv(label, value):
            nonlocal row
            c1 = ws.cell(row=row, column=1, value=label)
            c1.font = _font(); c1.alignment = _align()
            c2 = ws.cell(row=row, column=2, value=value)
            c2.font = _font(bold=True); c2.alignment = _align("center")
            if row % 2 == 0:
                c1.fill = c2.fill = _fill(C["alt_row"])
            row += 1

        section_header("CONFIGURATION OVERVIEW")
        kv("Hostname", p.hostname or "(not set)")
        kv("IOS Version", p.ios_version or "(unknown)")
        kv("Platform", p.platform or "(unknown)")
        kv("CIS Benchmark", p.cis_benchmark_name or "(audit files not loaded)")
        kv("Interfaces", len(p.interfaces))
        kv("ACLs", len(p.acls))
        kv("ACL entries", len(p.acl_entries))
        kv("Local users", len(p.users))
        kv("NTP servers", len(p.ntp_servers))
        kv("SNMP communities", len(p.snmp_communities))
        kv("SNMPv3 users", len(p.snmp_v3_users))
        kv("Syslog hosts", len(p.logging_hosts))
        kv("DNS servers", len(p.dns_servers))
        kv("RADIUS servers", len(p.radius_servers))
        kv("TACACS+ servers", len(p.tacacs_servers))
        kv("Crypto ISAKMP policies", len(p.crypto_isakmp_policies))
        kv("Crypto transform sets", len(p.crypto_transforms))
        row += 1

        section_header("CIS BENCHMARK RESULTS")
        self._hdr(ws, ["Status", "L1", "L2", "Total"], row=row)
        row += 1
        status_label = {"PASS": "PASS", "FAIL": "FAIL", "MANUAL": "MANUAL", "VERIFY": "PASS (verify)", "NA": "N/A"}
        for st in ("PASS", "FAIL", "MANUAL", "VERIFY", "NA"):
            l1 = sum(1 for r in p.cis_results.values() if r["status"] == st and r["level"] == "L1")
            l2 = sum(1 for r in p.cis_results.values() if r["status"] == st and r["level"] == "L2")
            fg, bg = self.STATUS_COLORS[st]
            for ci, val in enumerate([status_label[st], l1, l2, l1 + l2], 1):
                c = ws.cell(row=row, column=ci, value=val)
                c.border = THIN; c.alignment = _align("center")
                c.font = _font(bold=True, color=fg) if ci == 1 else _font()
                if ci == 1:
                    c.fill = _fill(bg)
            row += 1
        scored = [r for r in p.cis_results.values() if r["status"] in ("PASS", "FAIL", "VERIFY")]
        passed = sum(1 for r in scored if r["status"] in ("PASS", "VERIFY"))
        pct = f"{passed / len(scored) * 100:.0f}%" if scored else "N/A"
        kv("Pass Rate (scored)", pct)
        row += 1

        section_header("SECURITY FINDINGS BY SEVERITY")
        self._hdr(ws, ["Severity", "Count"], row=row)
        row += 1
        total = 0
        for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
            cnt = sum(1 for i in p.issues if i["severity"] == sev)
            total += cnt
            fg, bg = self.SEV_COLORS[sev]
            c1 = ws.cell(row=row, column=1, value=sev)
            c1.fill = _fill(bg); c1.font = _font(bold=True, color=fg)
            c1.alignment = _align("center"); c1.border = THIN
            c2 = ws.cell(row=row, column=2, value=cnt)
            c2.fill = _fill(bg); c2.font = _font(bold=True, color=fg)
            c2.alignment = _align("center"); c2.border = THIN
            row += 1
        c1 = ws.cell(row=row, column=1, value="TOTAL")
        c1.font = _font(bold=True); c1.border = THIN
        c2 = ws.cell(row=row, column=2, value=total)
        c2.font = _font(bold=True); c2.border = THIN; c2.alignment = _align("center")
        row += 2

        section_header("FINDINGS BY CATEGORY")
        self._hdr(ws, ["Category", "Count"], row=row)
        row += 1
        cat_counts: dict[str, int] = defaultdict(int)
        for iss in p.issues:
            cat_counts[iss["category"]] += 1
        for cat, cnt in sorted(cat_counts.items(), key=lambda x: -x[1]):
            ws.cell(row=row, column=1, value=cat).font = _font()
            c2 = ws.cell(row=row, column=2, value=cnt)
            c2.font = _font(bold=True); c2.alignment = _align("center")
            if row % 2 == 0:
                ws.cell(row=row, column=1).fill = _fill(C["alt_row"])
                c2.fill = _fill(C["alt_row"])
            row += 1

        self._set_widths(ws, [46, 15, 15, 15, 15, 15])

    # ── System Configuration ─────────────────────────────────────────────────
    def _sheet_system(self):
        ws = self.wb.create_sheet("System Configuration")
        ws.sheet_view.showGridLines = False
        headers = ["Setting", "Value", "Line #"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        row = 2
        for label, (value, ln) in self.p.system.items():
            row_bg = self._row_fill(row)
            for col, val in enumerate([label, value, ln or ""], 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                c.font = _font(bold=(col == 1))
                c.alignment = _align("center" if col == 3 else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
            row += 1
        self._set_widths(ws, [30, 60, 10])

    # ── CIS Benchmark Status ────────────────────────────────────────────────
    def _sheet_cis_status(self):
        ws = self.wb.create_sheet("CIS Benchmark")
        ws.sheet_view.showGridLines = False
        headers = ["CIS ID", "Level", "Recommendation", "Status", "Severity", "Evidence", "Objects Failing",
                   "Vuln", "CIS v8", "PCI DSS", "SCF"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        status_label = {"PASS": "PASS", "FAIL": "FAIL", "MANUAL": "MANUAL", "VERIFY": "PASS (verify)", "NA": "N/A"}
        for r_i, cid in enumerate(sorted(self.p.cis_results, key=_id_key), 2):
            r = self.p.cis_results[cid]
            ref = self.p.catalog.get(cid, {}).get("reference", "")
            cis_ids, pci_ids, scf_ids = [], [], []
            for vid in r["vulns"]:
                canon = _vuln_controls().get(vid) or {}
                cis_ids += [x for x in canon.get("cis_v8", []) if x not in cis_ids]
                pci_ids += [x for x in canon.get("pci_dss", []) if x not in pci_ids]
                scf_ids += [x for x in canon.get("scf", []) if x not in scf_ids]
            if not (cis_ids or pci_ids or scf_ids):
                cis_ids = _refs_from_reference(ref, "CSCv8") or CIS_V8_BY_CIS_ID.get(cid, [])
                pci_ids = _refs_from_reference(ref, "PCI-DSSv4.0") or PCI_BY_CIS_ID.get(cid, [])
                scf_ids = SCF_BY_CIS_ID.get(cid, [])
            vuln_txt = "\n".join(f"{v} — {self._vulns.get(v, '?')}" for v in r["vulns"])
            vals = [cid, r["level"], r["title"], status_label[r["status"]], r["severity"], r["evidence"],
                    r["count"] or "", vuln_txt, _cis_label(cis_ids), _pci_label(pci_ids), _scf_label(scf_ids)]
            bg = self._row_fill(r_i)
            for c_i, v in enumerate(vals, 1):
                c = ws.cell(row=r_i, column=c_i, value=v)
                c.border = THIN
                c.alignment = _align("center" if c_i in (1, 2, 4, 5, 7) else "left")
                c.font = _font(bold=c_i == 1)
                if c_i == 4:
                    fg, sbg = self.STATUS_COLORS[r["status"]]
                    c.fill = _fill(sbg)
                    c.font = _font(bold=True, color=fg)
                elif c_i == 5 and r["severity"]:
                    fg, sbg = self.SEV_COLORS[r["severity"]]
                    c.fill = _fill(sbg)
                    c.font = _font(bold=True, color=fg)
                elif bg:
                    c.fill = _fill(bg)
            ws.row_dimensions[r_i].height = 45
        self._set_widths(ws, [12, 7, 50, 13, 11, 70, 9, 34, 16, 18, 18])

    # ── Interfaces ───────────────────────────────────────────────────────────
    def _sheet_interfaces(self):
        ws = self.wb.create_sheet("Interfaces")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Status", "IP Address", "Description", "ACL In", "ACL Out",
                   "No Proxy-ARP", "No Redirects", "No Unreachables", "uRPF", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        for i, intf in enumerate(self.p.interfaces, 1):
            row = i + 1
            shutdown = intf["shutdown"]
            row_bg = self._row_fill(row, shutdown)
            vals = [
                intf["name"], "shutdown" if shutdown else "up",
                intf["ip"] or "", intf["description"],
                intf["acl_in"], intf["acl_out"],
                "yes" if intf["no_ip_proxy_arp"] else "",
                "yes" if intf["no_ip_redirects"] else "",
                "yes" if intf["no_ip_unreachables"] else "",
                "yes" if intf["urpf"] else "",
                intf["line"],
            ]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                c.font = _font(color=C["disabled"] if shutdown else "000000")
                c.alignment = _align("center" if col in (2, 7, 8, 9, 10, 11) else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 24
        self._set_widths(ws, [26, 10, 30, 36, 16, 16, 12, 12, 14, 7, 7])

    # ── ACLs ─────────────────────────────────────────────────────────────────
    def _sheet_acls(self):
        ws = self.wb.create_sheet("Access Lists")
        ws.sheet_view.showGridLines = False
        headers = ["ACL", "Type", "Action", "Protocol", "Source", "Src Port",
                   "Destination", "Dst Port", "Log", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        for i, e in enumerate(self.p.acl_entries, 1):
            row = i + 1
            row_bg = self._row_fill(row)
            is_permit = e["action"] == "permit"
            vals = [e["acl"], e["type"], e["action"].upper(), e["protocol"],
                    e["src"], e["src_port"], e["dst"], e["dst_port"],
                    "yes" if e["log"] else "", e["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 3:
                    c.fill = _fill(C["allow_l"] if is_permit else C["deny_l"])
                    c.font = _font(bold=True, color=C["allow"] if is_permit else C["deny"])
                    c.alignment = _align("center")
                else:
                    c.font = _font()
                    c.alignment = _align("center" if col in (1, 2, 9, 10) else "left")
                    if row_bg:
                        c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 24
        self._set_widths(ws, [18, 10, 10, 10, 30, 18, 30, 18, 6, 7])

    # ── Line (VTY/Console/AUX) ───────────────────────────────────────────────
    def _sheet_lines(self):
        ws = self.wb.create_sheet("Line Configuration")
        ws.sheet_view.showGridLines = False
        headers = ["Line", "Range", "Transport Input", "Login", "Login Auth",
                   "Exec Timeout", "Access Class", "No Exec", "Line #"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        all_lines = self.p.console_lines + self.p.vty_lines + self.p.aux_lines
        for i, info in enumerate(all_lines, 1):
            row = i + 1
            row_bg = self._row_fill(row)
            vals = [info["type"].upper(), info["range"], info["transport_input"],
                    info["login"], info["login_auth"], info["exec_timeout"],
                    info["access_class"], "yes" if info["no_exec"] else "", info["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (1, 8, 9) else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
        self._set_widths(ws, [8, 10, 20, 24, 20, 14, 14, 10, 7])

    # ── VPN Crypto ───────────────────────────────────────────────────────────
    def _sheet_crypto(self):
        ws = self.wb.create_sheet("VPN Crypto")
        ws.sheet_view.showGridLines = False
        headers = ["Kind", "Name / ID", "Encryption", "Hash", "DH Group",
                   "Auth", "Lifetime", "Transforms", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        row = 2
        for pol in self.p.crypto_isakmp_policies:
            row_bg = self._row_fill(row)
            vals = ["ISAKMP", pol["id"], pol["encryption"], pol["hash"],
                    pol["group"], pol["auth"], pol["lifetime"], "", pol["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (1, 9) else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
            row += 1
        for ts in self.p.crypto_transforms:
            row_bg = self._row_fill(row)
            vals = ["Transform-Set", ts["name"], "", "", "", "", "",
                    " ".join(ts["transforms"]), ts["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (1, 9) else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
            row += 1
        self._set_widths(ws, [14, 14, 14, 10, 10, 14, 10, 40, 7])

    # ── Security Issues ──────────────────────────────────────────────────────
    def _sorted_issues(self):
        return sorted(self.p.issues, key=lambda x: self.SEV_ORDER.get(x["severity"], 9))

    def _sheet_issues(self):
        ws = self.wb.create_sheet("Security Issues")
        ws.sheet_view.showGridLines = False
        headers = ["#", "Validated", "Severity", "Residual Risk", "Residual Risk Note",
                   "Category", "Rule/Object", "Config Line(s)",
                   "CIS v8", "CIS Benchmark", "PCI DSS", "SCF",
                   "Description", "Recommendation", "Details",
                   "Asset", "Target", "Vuln", "Source"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        source = asset = self.p.source_label
        hostname = self.p.hostname or asset
        for idx, iss in enumerate(self._sorted_issues(), 1):
            row = idx + 1
            sev = iss["severity"]
            fg, bg = self.SEV_COLORS[sev]
            row_bg = self._row_fill(row)
            vuln = self._vulns.get(iss.get("vuln_id", 0) or 0, "") if iss.get("vuln_id") else ""
            details = iss.get("details", "")
            line = iss.get("line", "")
            target = f"{hostname} ({line})" if line else hostname
            values = [idx, iss.get("validated", "Y"), sev, "", details or iss["category"],
                      iss["category"], iss["rule_name"], line,
                      iss.get("cis_controls", ""), iss.get("cis_benchmark", ""),
                      iss.get("pci_dss", ""), iss.get("scf", ""),
                      iss["description"], iss["recommendation"], details,
                      asset, target, vuln, source]
            for col, val in enumerate(values, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 3:
                    c.fill = _fill(bg); c.font = _font(bold=True, color=fg)
                    c.alignment = _align("center")
                elif col in (1, 2, 8):
                    c.font = _font(bold=(col in (1, 2)))
                    c.alignment = _align("center")
                    if row_bg:
                        c.fill = _fill(row_bg)
                elif col == 9:
                    c.font = _font(bold=True, color="17375E", size=9)
                    c.alignment = _align("center")
                    if row_bg:
                        c.fill = _fill(row_bg)
                elif col == 10:
                    c.font = _font(bold=True, color="0070C0", size=9)
                    c.alignment = _align("center")
                    if row_bg:
                        c.fill = _fill(row_bg)
                elif col == 11:
                    c.font = _font(bold=True, color="7B2D8B", size=9)
                    c.alignment = _align("center")
                    if row_bg:
                        c.fill = _fill(row_bg)
                elif col == 12:
                    c.font = _font(bold=True, color="1A5C3A", size=9)
                    c.alignment = _align("center")
                    if row_bg:
                        c.fill = _fill(row_bg)
                else:
                    c.font = _font(); c.alignment = _align()
                    if row_bg:
                        c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 40
        self._set_widths(ws, [5, 10, 12, 14, 26, 40, 28, 12, 18, 14, 18, 18, 55, 55, 50, 22, 18, 44, 26])

    # ── Ticketing Export ─────────────────────────────────────────────────────
    def _sheet_export(self):
        ws = self.wb.create_sheet("Export")
        ws.sheet_view.showGridLines = False
        headers = ["Hostname", "line#", "protocol", "port", "output"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        hostname = self.p.hostname or self.p.source_label
        for idx, iss in enumerate(self._sorted_issues(), 1):
            row = idx + 1
            output_text = f"{iss['rule_name']}\n{iss['description']}\n{iss['recommendation']}"
            values = [hostname, iss.get("line", ""), "tcp", 0, output_text]
            row_bg = self._row_fill(row)
            for col, val in enumerate(values, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("left" if col == 5 else "center", wrap=(col == 5))
                if row_bg:
                    c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 60
        self._set_widths(ws, [24, 10, 10, 8, 80])

    # ── Framework mapping sheets ─────────────────────────────────────────────
    def _mapping_sheet(self, name, title, sub, color, ids_key, desc_table, label_fn, show_empty=True):
        ws = self.wb.create_sheet(name)
        ws.sheet_view.showGridLines = False
        self._title(ws, title, sub, color)
        by_id: dict[str, list[dict]] = defaultdict(list)
        for iss in self.p.issues:
            for cid in iss.get(ids_key, []):
                by_id[cid].append(iss)
        keys = set(by_id) | (set(desc_table) if show_empty else set())

        def sk(k):
            m = re.match(r'^([A-Z]+)-(\d+)(?:\.(\d+))?$', k)
            if m:
                return (m.group(1), int(m.group(2)), int(m.group(3) or 0))
            return ("", *[int(p) for p in re.findall(r'\d+', k)])

        row = 4
        for cid in sorted(keys, key=sk):
            issues_for = sorted(by_id.get(cid, []),
                                key=lambda x: self.SEV_ORDER.get(x["severity"], 9))
            count = len(issues_for)
            ws.merge_cells(f"A{row}:F{row}")
            desc = desc_table.get(cid, "")
            hc = ws.cell(row=row, column=1,
                         value=f"{label_fn(cid)}  [{count} finding{'s' if count != 1 else ''}]"
                               + (f"  {desc}" if desc else ""))
            hc.font = Font(name="Calibri", bold=True, size=11, color="FFFFFF")
            hc.fill = _fill(color); hc.alignment = _align("left", wrap=False)
            hc.border = THIN
            ws.row_dimensions[row].height = 24
            row += 1
            row = self._mapping_rows(ws, row, issues_for)
            row += 1
        self._set_widths(ws, [12, 40, 28, 14, 55, 55])

    def _mapping_rows(self, ws, row, issues_for):
        if not issues_for:
            ws.merge_cells(f"A{row}:F{row}")
            nc = ws.cell(row=row, column=1, value="No findings for this control/requirement")
            nc.font = _font(italic=True, color=C["info"])
            nc.fill = _fill("F9F9F9"); nc.alignment = _align(); nc.border = THIN
            return row + 1
        for col, h in enumerate(["Severity", "Category", "Rule / Object",
                                  "Config Line(s)", "Description", "Recommendation"], 1):
            c = ws.cell(row=row, column=col, value=h)
            c.font = _font(bold=True, color="FFFFFF")
            c.fill = _fill("2E4057"); c.alignment = _align("center", wrap=False)
            c.border = THIN
        ws.row_dimensions[row].height = 20
        row += 1
        for iss in issues_for:
            sev = iss["severity"]
            fg, bg = self.SEV_COLORS[sev]
            rb = C["alt_row"] if row % 2 == 0 else None
            vals = [sev, iss["category"], iss["rule_name"], iss.get("line", ""),
                    iss["description"], iss["recommendation"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 1:
                    c.fill = _fill(bg); c.font = _font(bold=True, color=fg)
                    c.alignment = _align("center")
                elif col == 4:
                    c.font = _font(color=C["info"], size=9); c.alignment = _align("center")
                    if rb:
                        c.fill = _fill(rb)
                else:
                    c.font = _font(); c.alignment = _align()
                    if rb:
                        c.fill = _fill(rb)
            ws.row_dimensions[row].height = 36
            row += 1
        return row

    # ── Save ─────────────────────────────────────────────────────────────────

    # ── PCI DSS Detail ───────────────────────────────────────────────────
    def _sheet_pci_detail(self):
        ws = self.wb.create_sheet("PCI DSS Detail")
        ws.sheet_view.showGridLines = False
        PCI_COLOR = "5C1A8C"
        ws.merge_cells("A1:H1")
        t = ws["A1"]
        t.value = "PCI DSS v4.0.1 \u2014 Detailed Findings"
        t.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
        t.fill = _fill(PCI_COLOR)
        t.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 36
        ws.merge_cells("A2:H2")
        s = ws["A2"]
        s.value = "Each finding mapped to PCI DSS with applicability rationale and requirement guidance."
        s.font = _font(italic=True, color=C["info"], size=9)
        s.fill = _fill("F2F2F2")
        s.alignment = _align("center", wrap=False)
        ws.row_dimensions[2].height = 20
        ws.merge_cells("A3:H3")
        ws.row_dimensions[3].height = 6

        by_pci: dict[str, list[dict]] = defaultdict(list)
        for iss in self.p.issues:
            for pid in iss.get("pci_ids", []):
                by_pci[pid].append(iss)
        if not by_pci:
            ws.merge_cells("A4:H4")
            nc = ws.cell(row=4, column=1, value="No findings map to PCI DSS requirements.")
            nc.font = _font(italic=True, color=C["info"])
            nc.alignment = _align()
            self._set_widths(ws, [10, 10, 24, 24, 50, 50, 55, 55])
            return

        def pci_sk(k):
            return tuple(int(p) for p in re.findall(r'\d+', k))

        row = 4
        for pid in sorted(by_pci.keys(), key=pci_sk):
            issues_for = sorted(by_pci[pid],
                                key=lambda x: self.SEV_ORDER.get(x["severity"], 9))
            count = len(issues_for)
            req_data = _PCI_REQ.get(pid, {})
            req_desc = req_data.get("desc", PCI_DSS_DESC.get(pid, ""))
            req_why = req_data.get("why", "")
            req_guidance = req_data.get("guidance", "")

            ws.merge_cells(f"A{row}:H{row}")
            hc = ws.cell(row=row, column=1,
                         value=f"PCI DSS {pid}  [{count} finding{'s' if count != 1 else ''}]"
                               + (f"  \u2014  {req_desc}" if req_desc else ""))
            hc.font = Font(name="Calibri", bold=True, size=11, color="FFFFFF")
            hc.fill = _fill(PCI_COLOR)
            hc.alignment = _align("left", wrap=True)
            hc.border = THIN
            ws.row_dimensions[row].height = 28
            row += 1

            if req_guidance:
                ws.merge_cells(f"A{row}:H{row}")
                gc = ws.cell(row=row, column=1,
                             value=f"Objective / Guidance:  {req_guidance}")
                gc.font = _font(italic=True, color="333333", size=9)
                gc.fill = _fill("F3EBF9")
                gc.alignment = _align(wrap=True)
                gc.border = THIN
                ws.row_dimensions[row].height = 48
                row += 1

            hdrs = ["Severity", "CIS ID", "Category", "Rule / Object",
                    "Description", "Recommendation",
                    "Why This Applies to PCI DSS " + pid,
                    "PCI DSS Objective / Guidance"]
            for col, h in enumerate(hdrs, 1):
                c = ws.cell(row=row, column=col, value=h)
                c.font = _font(bold=True, color="FFFFFF")
                c.fill = _fill("2E4057")
                c.alignment = _align("center", wrap=True)
                c.border = THIN
            ws.row_dimensions[row].height = 24
            row += 1

            for iss in issues_for:
                sev = iss["severity"]
                fg, bg = self.SEV_COLORS.get(sev, (C["info"], C["info_l"]))
                rb = C["alt_row"] if row % 2 == 0 else None
                vals = [
                    sev,
                    iss.get("item_id", ""),
                    iss["category"],
                    iss["rule_name"],
                    iss["description"],
                    iss["recommendation"],
                    req_why,
                    req_guidance,
                ]
                for col, val in enumerate(vals, 1):
                    c = ws.cell(row=row, column=col, value=val)
                    c.border = THIN
                    if col == 1:
                        c.fill = _fill(bg)
                        c.font = _font(bold=True, color=fg)
                        c.alignment = _align("center")
                    elif col in (5, 6, 7, 8):
                        c.font = _font()
                        c.alignment = _align(wrap=True)
                        if rb:
                            c.fill = _fill(rb)
                    else:
                        c.font = _font()
                        c.alignment = _align("center")
                        if rb:
                            c.fill = _fill(rb)
                ws.row_dimensions[row].height = 72
                row += 1
            row += 1
        self._set_widths(ws, [10, 10, 24, 24, 50, 50, 55, 55])

    def save(self):
        _vuln_controls()
        self._sheet_summary()
        self._sheet_system()
        self._sheet_cis_status()
        self._sheet_interfaces()
        self._sheet_acls()
        self._sheet_lines()
        self._sheet_crypto()
        self._sheet_issues()
        self._sheet_export()
        self._mapping_sheet("CIS Controls Mapping",
                            "CIS Controls v8.1 — Finding Cross-Reference",
                            "Each CIS Control safeguard lists all findings from this config that map to it.",
                            "17375E", "cis_ids", CIS_CTRL_DESC, lambda k: f"CIS {k}")
        self._mapping_sheet("PCI DSS Mapping",
                            "PCI DSS v4.0.1 — Finding Cross-Reference",
                            "Each PCI DSS v4.0.1 requirement lists all findings from this config that map to it.",
                            "5C1A8C", "pci_ids", PCI_DSS_DESC, lambda k: f"PCI DSS {k}")
        self._mapping_sheet("SCF Mapping",
                            "Secure Controls Framework (SCF 2026.3) — Finding Cross-Reference",
                            "Each SCF control with at least one finding from this config.",
                            "1A5C3A", "scf_ids", {}, lambda k: f"SCF {k}", show_empty=False)
        self._sheet_pci_detail()
        self.wb.save(self.out)


# ── Directory (batch) mode ───────────────────────────────────────────────────
_BATCH_SKIP_EXT = {".xlsx", ".xls", ".pyc", ".zip", ".tar", ".gz", ".py", ".json", ".csv", ".pdf"}


def _looks_like_ios_config(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(200_000)
    except OSError:
        return False
    has_version = bool(re.search(r'(?m)^version\s+\d+\.\d+', sample))
    has_hostname = bool(re.search(r'(?m)^hostname\s+\S+', sample))
    has_interface = bool(re.search(r'(?m)^interface\s+(GigabitEthernet|FastEthernet|Ethernet|Loopback|Vlan|Serial|Tunnel|Port-channel|BDI|TenGigabitEthernet|TwentyFiveGigE)', sample))
    has_end = bool(re.search(r'(?m)^end\s*$', sample))
    return (has_version or has_hostname) and (has_interface or has_end)


def _run_one(config_file: str, output_path: str) -> IOSParser | None:
    print(f"[*] Parsing: {config_file}")
    try:
        parser = IOSParser(config_file)
        parser.parse()
    except SystemExit as exc:
        print(f"[!] Skipped {config_file}: {exc}")
        return None

    sev_counts: dict[str, int] = defaultdict(int)
    for iss in parser.issues:
        sev_counts[iss["severity"]] += 1

    print(f"[+] Loaded {len(parser.lines)} line(s) from {parser.source_label} "
          f"({parser.platform or 'IOS'} {parser.ios_version or '?'})")
    print(f"      Interfaces: {len(parser.interfaces)}   ACLs: {len(parser.acls)}   "
          f"ACL entries: {len(parser.acl_entries)}")
    print(f"      Users: {len(parser.users)}   NTP: {len(parser.ntp_servers)}   "
          f"SNMP communities: {len(parser.snmp_communities)}")
    print(f"[*] CIS Benchmark checks: {len(parser.cis_results)}")
    for st in ("PASS", "FAIL", "MANUAL", "VERIFY", "NA"):
        cnt = sum(1 for r in parser.cis_results.values() if r["status"] == st)
        if cnt:
            print(f"      {st:<14}: {cnt}")
    print(f"[*] Security findings: {len(parser.issues)}")
    for sev in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"):
        if sev_counts[sev]:
            print(f"      {sev:<10}: {sev_counts[sev]}")

    ExcelReporter(parser, output_path).save()
    print(f"[+] Saved: {output_path}")
    return parser


def _run_batch(directory: str, output_dir: str | None, recursive: bool):
    walk = os.walk(directory) if recursive else [(directory, [], sorted(os.listdir(directory)))]
    configs = []
    for root, _dirs, files in walk:
        for fname in sorted(files):
            path = os.path.join(root, fname)
            if fname.startswith(".") or not os.path.isfile(path):
                continue
            if os.path.splitext(fname)[1].lower() in _BATCH_SKIP_EXT:
                continue
            if _looks_like_ios_config(path):
                configs.append(path)
    if not configs:
        sys.exit(f"No Cisco IOS/IOS-XE configuration files found under {directory}")
    print(f"[*] Found {len(configs)} IOS/IOS-XE config file(s) under {directory}"
          f"{' (recursive)' if recursive else ''}")
    results = []
    for cfg in configs:
        out_dir = output_dir or os.path.dirname(cfg) or "."
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(cfg))[0]
        results.append((cfg, _run_one(cfg, os.path.join(out_dir, f"{stem}_analysis.xlsx"))))
        print()
    ok = sum(1 for _, p in results if p is not None)
    print(f"[*] Batch complete: {ok}/{len(results)} report(s) written.")
    for c, p in results:
        if p is None:
            print(f"[!] Failed: {c}")


def main():
    ap = argparse.ArgumentParser(
        description="Cisco IOS / IOS-XE Config Analyzer — CIS Benchmark, CIS Controls v8.1, "
                    "PCI DSS v4.0.1, SCF — outputs Excel report(s)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python cisco_ios_analyzer.py show-run.txt
  python cisco_ios_analyzer.py show-run.txt -o audit-$(date +%%Y%%m%%d).xlsx
  python cisco_ios_analyzer.py ./configs/ --output-dir ./audits/ --recursive

Input: a Cisco IOS or IOS-XE 'show running-config' capture (a PuTTY/SecureCRT
session log, or a copy-paste into a text file). Both classic IOS (12.x/15.x)
and IOS-XE (16.x/17.x) are supported.

CIS Benchmark: the analyzer evaluates the CIS Cisco IOS XE 17.x Benchmark
v2.2.1 (for IOS-XE) or CIS Cisco IOS 15 Benchmark v4.1.1 (for classic IOS).
Benchmark rationale/remediation text is loaded from audits.tar.gz when present.
""",
    )
    ap.add_argument("config",
                     help="Cisco IOS/IOS-XE running-config file, or a directory (batch mode).")
    ap.add_argument("-o", "--output", default=None,
                     help="Output Excel file (default: <config-stem>_analysis.xlsx). "
                          "Not used in batch mode.")
    ap.add_argument("--output-dir", default=None,
                     help="Batch mode: directory for the *_analysis.xlsx reports.")
    ap.add_argument("--recursive", action="store_true",
                     help="Batch mode: also scan subdirectories.")
    args = ap.parse_args()

    if os.path.isdir(args.config):
        if args.output:
            sys.exit("--output isn't used in batch mode — use --output-dir instead.")
        _run_batch(args.config, args.output_dir, args.recursive)
        return
    output_path = args.output or f"{os.path.splitext(os.path.basename(args.config))[0]}_analysis.xlsx"
    if _run_one(args.config, output_path) is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
