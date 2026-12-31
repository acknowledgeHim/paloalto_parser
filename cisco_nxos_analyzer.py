#!/usr/bin/env python3
"""
Cisco NX-OS Switch / Data-Center Configuration Analyzer
Parses a Cisco NX-OS 'show running-config' capture, checks it against
the CIS Cisco NX-OS Benchmark v1.2.0 and the repo's own vendor-neutral checks
(vulns.txt), maps every finding to CIS Controls v8.1, PCI DSS v4.0.1, SCF
2026.3, and exports findings + config inventory to Excel (same layout as
pa_analyzer.py / fortigate_analyzer.py / cisco_ios_analyzer.py).

CIS benchmark: titles, rationale, remediation and reference data come from the
Tenable .audit files bundled in audits.tar.gz. The checks are evaluated
natively here — an NX-OS running-config only lists settings that differ from
defaults.

Usage:
    python cisco_nxos_analyzer.py show-run.txt
    python cisco_nxos_analyzer.py show-run.txt -o audit.xlsx
    python cisco_nxos_analyzer.py ./configs/                 # batch mode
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


# ── vulns.txt ────────────────────────────────────────────────────────────────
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
            print(f"[!] Warning: vuln_controls.json entries {stale} don\'t match vulns.txt")
        for cid, desc in data.get("cis_v8_desc", {}).items():
            CIS_CTRL_DESC.setdefault(cid, desc)
        for pid, desc in data.get("pci_dss_desc", {}).items():
            PCI_DSS_DESC.setdefault(pid, desc)
        return _VULN_CONTROLS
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
    m = re.search(rf'(?m)^\s*{field}\s*:\s*"((?:[^"\\\\]|\\\\.)*)"', block, re.DOTALL)
    if not m:
        return None
    return m.group(1).replace('\\\\\\\\\\"\'', '"').replace('\\\\"', '"').replace("\\\\", "\\")


def _first_para(text: str) -> str:
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    return re.sub(r'\s+', ' ', paras[0]) if paras else ""


def _parse_nxos_audit(content: str, level: str) -> dict[str, dict]:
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
    ids = set(re.findall(rf'(?:^|,){re.escape(tag)}\|([\d.]+)', reference))
    return sorted(ids, key=_id_key)


def _id_key(cid: str) -> tuple:
    return tuple(int(p) for p in cid.split(".") if p.isdigit())


# ── CIS Cisco NX-OS Audit file members ──────────────────────────────────────
CIS_AUDIT_MEMBERS = {
    "L1": "portal_audits/Cisco/CIS_Cisco_NX-OS_v1.2.0_L1.audit",
    "L2": "portal_audits/Cisco/CIS_Cisco_NX-OS_v1.2.0_L2.audit",
}
CIS_BENCHMARK_NAME = "CIS Cisco NX-OS Benchmark v1.2.0"


# ── CIS Controls v8.1 descriptions ──────────────────────────────────────────
CIS_CTRL_DESC: dict[str, str] = {
    "3.9":   "Encrypt Data on Removable Media",
    "3.10":  "Encrypt Sensitive Data in Transit",
    "3.14":  "Log Sensitive Data Access",
    "4.1":   "Establish and Maintain a Secure Configuration Process",
    "4.2":   "Establish and Maintain a Secure Configuration Process for Network Infrastructure",
    "4.6":   "Securely Manage Enterprise Assets and Software",
    "4.10":  "Enforce Automatic Device Lockout on Portable End-User Devices",
    "5.2":   "Use Unique Passwords",
    "5.4":   "Restrict Administrator Privileges to Dedicated Administrator Accounts",
    "5.6":   "Centralize Account Management",
    "6.5":   "Require MFA for Administrative Access",
    "8.1":   "Establish and Maintain an Audit Log Management Process",
    "8.2":   "Collect Audit Logs",
    "8.4":   "Standardize Time Synchronization",
    "8.5":   "Collect Detailed Audit Logs",
    "8.8":   "Collect DNS Query Audit Logs",
    "8.9":   "Centralize Audit Logs",
    "11.2":  "Perform Automated Backups",
    "12.2":  "Establish and Maintain a Secure Network Architecture",
    "12.3":  "Securely Manage Network Infrastructure",
    "12.5":  "Centralize Network Authentication, Authorization, and Auditing (AAA)",
    "12.8":  "Establish and Maintain Dedicated Computing Resources for All Administrative Work",
    "13.1":  "Centralize Security Event Alerting",
    "13.3":  "Deploy a Network Intrusion Detection Solution",
    "13.4":  "Perform Traffic Filtering Between Network Segments",
    "13.6":  "Collect Network Traffic Flow Logs",
}

# ── PCI DSS v4.0.1 descriptions ─────────────────────────────────────────────
PCI_DSS_DESC: dict[str, str] = {
    "1.2.1":   "Configuration standards for NSC rulesets are defined, implemented, and maintained",
    "1.4.1":   "NSCs are implemented between trusted and untrusted networks",
    "2.2.4":   "Only necessary services, protocols, and functions are enabled",
    "2.2.7":   "All non-console administrative access is encrypted using strong cryptography",
    "4.2.1":   "Strong cryptography and security protocols safeguard PAN during transmission",
    "7.2.1":   "An access control model is defined and includes granting access appropriately",
    "7.2.2":   "Access is assigned to users based on job classification and function",
    "8.2.8":   "If idle for more than 15 minutes, the session re-authenticates the user",
    "10.2.2":  "Audit logs record all individual user access to cardholder data",
    "10.4.1.1":"Automated mechanisms perform audit log reviews",
    "10.5.1":  "Retain audit log history for at least 12 months",
}


# ── CIS Cisco NX-OS v1.2.0 — built-in catalog ──────────────────────────────
CIS_CATALOG: dict[str, tuple[str, str]] = {
    "1.1.1.1": ("L1", "Configure AAA Authentication - TACACS if applicable"),
    "1.1.1.2": ("L1", "Configure AAA Authentication - Local SSH keys"),
    "1.1.1.3": ("L1", "Configure AAA Authentication - RADIUS if applicable"),
    "1.1.2.1": ("L1", "Configure vty line authentication"),
    "1.2.1":   ("L1", "Restrict Access to VTY Sessions"),
    "1.2.2":   ("L1", "Configure IP Blocking on Failed Logins"),
    "1.2.3":   ("L1", "Limit SSH Login Attempts to 3 or less"),
    "1.2.4":   ("L1", "Ensure Exec Timeout for Console Sessions is set for less than 10"),
    "1.2.5":   ("L1", "Ensure Exec Timeout for Remote Administrative Sessions (VTY) is set to less than 10"),
    "1.2.6":   ("L1", "Set the Maximum Number of VTY Sessions"),
    "1.2.7":   ("L1", "Disable the Telnet Feature"),
    "1.3.1":   ("L1", "Pre-authentication Banner"),
    "1.3.2":   ("L1", "Post-authentication Banner"),
    "1.4.1":   ("L1", "Enable Password Complexity Requirements for Local Credentials"),
    "1.4.2":   ("L2", "Configure Password Encryption"),
    "1.4.3":   ("L1", "Set password lifetime, warning time and grace time for local credentials"),
    "1.4.4":   ("L1", "Set password length for local credentials"),
    "1.5.1":   ("L2", "Ensure Syslog Logging is configured"),
    "1.5.2":   ("L2", "Log all Successful and Failed Administrative Logins"),
    "1.5.3":   ("L2", "Configure Netflow on Strategic Ports"),
    "1.5.4":   ("L1", "Configure Logging Timestamps"),
    "1.6.1":   ("L1", "Configure at least 2 external NTP Servers"),
    "1.6.2":   ("L1", "Configure a Time Zone"),
    "1.6.3":   ("L1", "If a Local Time Zone is used, Configure Daylight Savings"),
    "1.6.4":   ("L2", "Configure NTP Authentication"),
    "1.7.1":   ("L2", "Disable Power on Auto Provisioning (POAP)"),
    "1.7.2":   ("L2", "Disable iPXE (Pre-boot eXecution Environment)"),
    "1.7.3":   ("L2", "Set SSH Key Modulus Length"),
    "1.8.1":   ("L2", "Enable FIPS Mode"),
    "1.9.1":   ("L1", "Configure SNMPv3"),
    "1.9.2":   ("L1", "Configure SNMP Traps"),
    "1.9.3":   ("L1", "Configure source interface for SNMP Traps"),
    "1.9.4":   ("L1", "Ensure Read Write privileges are not configured for SNMP"),
    "1.10":    ("L2", "Use Dedicated management interface"),
    "2.1.1":   ("L1", "Configure Control Plane Policing"),
    "3.1.1.1": ("L2", "Configure EIGRP Authentication on all EIGRP Routing Devices"),
    "3.1.1.2": ("L1", "Configure EIGRP Passive interfaces for interfaces that do not have peers"),
    "3.1.1.3": ("L1", "Configure EIGRP log-adjacency-changes"),
    "3.1.2.1": ("L1", "Configure BGP to Log Neighbor Changes"),
    "3.1.2.2": ("L2", "If Possible, Limit the BGP Routes Accepted from Peers"),
    "3.1.2.3": ("L2", "Configure BGP Authentication"),
    "3.1.3.1": ("L1", "Set Interfaces with no Peers to Passive-Interface"),
    "3.1.3.2": ("L2", "Authenticate OSPF peers with MD5 authentication keys"),
    "3.1.3.3": ("L1", "Log OSPF Adjacency Changes"),
    "3.1.4.1": ("L1", "Configure anti spoofing / ingress filtering protections"),
    "3.1.4.2": ("L2", "Create and use a single Loopback Address for Routing Protocol Peering"),
    "3.1.4.3": ("L2", "Use Unicast Routing Protocols Only"),
    "3.1.4.4": ("L1", "Configure HSRP protections"),
    "3.2.1.1": ("L1", "Configure RA Guard"),
    "3.2.2":   ("L1", "Disable ICMP Redirects on all Layer 3 Interfaces"),
    "3.2.3":   ("L1", "Disable Proxy ARP on all Layer 3 Interfaces"),
    "3.2.4":   ("L1", "Disable IP Directed Broadcasts on all Layer 3 Interfaces"),
    "3.2.5":   ("L1", "Disable IP Source-Routing"),
    "3.3.1":   ("L1", "Configure DHCP Trust"),
    "3.3.2":   ("L2", "Configure Storm Control"),
    "3.4.1":   ("L1", "Configure LLDP"),
    "3.4.2":   ("L2", "Configure CDP"),
    "3.5.1":   ("L2", "Basic Fiber Channel Configuration"),
    "3.5.2":   ("L2", "Configure FCoE Zoning"),
    "4.1":     ("L1", "Configure Local Configuration Backup Schedule"),
    "4.2":     ("L1", "Configure a Remote Backup Schedule"),
    "4.3":     ("L2", "Configure Alerts on all Configuration Changes"),
}

NO_VULN = 0

SEVERITY_BY_CIS_ID: dict[str, str] = {
    "1.1.1.1": "HIGH", "1.1.1.2": "MEDIUM", "1.1.1.3": "HIGH", "1.1.2.1": "HIGH",
    "1.2.1": "HIGH", "1.2.2": "MEDIUM", "1.2.3": "MEDIUM", "1.2.4": "MEDIUM",
    "1.2.5": "MEDIUM", "1.2.6": "LOW", "1.2.7": "HIGH",
    "1.3.1": "LOW", "1.3.2": "LOW",
    "1.4.1": "HIGH", "1.4.2": "MEDIUM", "1.4.3": "MEDIUM", "1.4.4": "MEDIUM",
    "1.5.1": "MEDIUM", "1.5.2": "MEDIUM", "1.5.3": "LOW", "1.5.4": "LOW",
    "1.6.1": "MEDIUM", "1.6.2": "LOW", "1.6.3": "LOW", "1.6.4": "LOW",
    "1.7.1": "MEDIUM", "1.7.2": "MEDIUM", "1.7.3": "HIGH",
    "1.8.1": "LOW",
    "1.9.1": "HIGH", "1.9.2": "LOW", "1.9.3": "LOW", "1.9.4": "HIGH",
    "1.10": "MEDIUM",
    "2.1.1": "MEDIUM",
    "3.1.1.1": "MEDIUM", "3.1.1.2": "LOW", "3.1.1.3": "LOW",
    "3.1.2.1": "LOW", "3.1.2.2": "LOW", "3.1.2.3": "MEDIUM",
    "3.1.3.1": "LOW", "3.1.3.2": "MEDIUM", "3.1.3.3": "LOW",
    "3.1.4.1": "HIGH", "3.1.4.2": "LOW", "3.1.4.3": "LOW", "3.1.4.4": "LOW",
    "3.2.1.1": "MEDIUM", "3.2.2": "MEDIUM", "3.2.3": "LOW", "3.2.4": "MEDIUM", "3.2.5": "MEDIUM",
    "3.3.1": "MEDIUM", "3.3.2": "LOW",
    "3.4.1": "LOW", "3.4.2": "LOW",
    "3.5.1": "LOW", "3.5.2": "LOW",
    "4.1": "MEDIUM", "4.2": "MEDIUM", "4.3": "LOW",
}

VULN_BY_CIS_ID: dict[str, int] = {
    "1.1.1.1": 39, "1.1.1.2": 39, "1.1.1.3": 39, "1.1.2.1": 39,
    "1.2.1": 52, "1.2.2": 27, "1.2.3": 27, "1.2.4": 23, "1.2.5": 23,
    "1.2.6": 23, "1.2.7": 40,
    "1.3.1": 48, "1.3.2": 46,
    "1.4.1": 28, "1.4.2": 2, "1.4.3": 13, "1.4.4": 15,
    "1.5.1": 32, "1.5.2": 32, "1.5.3": 32, "1.5.4": 32,
    "1.6.1": 56, "1.6.2": 57, "1.6.3": 57, "1.6.4": 7,
    "1.7.1": 40, "1.7.2": 40, "1.7.3": 33,
    "1.8.1": 33,
    "1.9.1": 53, "1.9.2": 53, "1.9.3": 53, "1.9.4": 53,
    "1.10": 52,
    "2.1.1": NO_VULN,
    "3.1.1.1": 7, "3.1.1.2": NO_VULN, "3.1.1.3": 32,
    "3.1.2.1": 32, "3.1.2.2": 44, "3.1.2.3": 7,
    "3.1.3.1": NO_VULN, "3.1.3.2": 7, "3.1.3.3": 32,
    "3.1.4.1": 25, "3.1.4.2": NO_VULN, "3.1.4.3": NO_VULN, "3.1.4.4": NO_VULN,
    "3.2.1.1": 40, "3.2.2": 40, "3.2.3": 40, "3.2.4": 40, "3.2.5": 40,
    "3.3.1": NO_VULN, "3.3.2": NO_VULN,
    "3.4.1": 40, "3.4.2": 40,
    "3.5.1": NO_VULN, "3.5.2": NO_VULN,
    "4.1": NO_VULN, "4.2": NO_VULN, "4.3": 32,
}

CIS_V8_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1.1": ["5.6"], "1.1.1.2": ["5.6"], "1.1.1.3": ["5.6"],
    "1.1.2.1": ["5.6", "12.5"],
    "1.2.1": ["4.6", "12.8"], "1.2.2": ["8.5", "8.9"], "1.2.3": ["4.6"],
    "1.2.4": ["4.6"], "1.2.5": ["4.6"], "1.2.6": ["4.6"], "1.2.7": ["4.6"],
    "1.3.1": ["4.2"], "1.3.2": ["4.2"],
    "1.4.1": ["5.2"], "1.4.2": ["3.9", "5.2"], "1.4.3": ["3.14", "5.2"], "1.4.4": ["5.2"],
    "1.5.1": ["8.1", "8.2", "8.5", "8.8"], "1.5.2": ["4.10", "6.5"],
    "1.5.3": ["13.1", "13.6"], "1.5.4": ["8.2", "8.4", "8.5"],
    "1.6.1": ["8.4"], "1.6.2": ["8.4"], "1.6.3": ["8.4"], "1.6.4": ["8.4", "12.5"],
    "1.7.1": ["12.2"], "1.7.2": ["4.2"], "1.7.3": ["4.6"],
    "1.8.1": [],
    "1.9.1": ["4.6"], "1.9.2": ["13.6"], "1.9.3": [], "1.9.4": ["4.6"],
    "1.10": ["4.6"],
    "2.1.1": ["4.2"],
    "3.1.1.1": ["4.2"], "3.1.1.2": ["4.2"], "3.1.1.3": ["4.2", "8.5", "12.3"],
    "3.1.2.1": ["12.2", "12.3"], "3.1.2.2": ["12.2"], "3.1.2.3": ["4.2", "12.2"],
    "3.1.3.1": ["4.2"], "3.1.3.2": ["3.10", "4.2"], "3.1.3.3": ["4.2", "8.5", "13.6"],
    "3.1.4.1": ["13.3", "13.4", "13.6"], "3.1.4.2": ["4.2"],
    "3.1.4.3": ["4.2"], "3.1.4.4": ["4.2"],
    "3.2.1.1": ["4.2"],
    "3.2.2": ["4.2", "12.2"], "3.2.3": ["4.2", "12.2"],
    "3.2.4": ["4.2", "12.2"], "3.2.5": ["4.1", "12.2"],
    "3.3.1": ["4.2", "12.2"], "3.3.2": ["12.2", "13.1", "13.3"],
    "3.4.1": ["12.2", "13.3", "13.4"], "3.4.2": ["12.2"],
    "3.5.1": ["4.2"], "3.5.2": ["4.2", "12.2"],
    "4.1": ["11.2"], "4.2": ["11.2"], "4.3": [],
}

PCI_BY_CIS_ID: dict[str, list[str]] = {
    "1.2.2": ["10.2.2"], "1.4.3": ["7.2.1", "7.2.2"],
    "1.5.1": ["10.2.2"], "1.5.3": ["10.4.1.1"], "1.5.4": ["10.2.2"],
    "1.7.1": ["1.2.1", "1.4.1"],
    "3.1.1.3": ["10.2.2"],
    "3.1.2.1": ["1.2.1", "1.4.1"], "3.1.2.2": ["1.2.1", "1.4.1"],
    "3.1.2.3": ["1.2.1", "1.4.1"],
    "3.1.3.2": ["2.2.7", "4.2.1"], "3.1.3.3": ["10.2.2"],
    "3.1.4.1": ["1.2.1", "1.4.1"],
    "3.2.2": ["1.2.1", "1.4.1"], "3.2.3": ["1.2.1", "1.4.1"],
    "3.2.4": ["1.2.1", "1.4.1"], "3.2.5": ["1.2.1", "1.4.1"],
    "3.3.1": ["1.2.1", "1.4.1"], "3.3.2": ["1.2.1", "1.4.1", "10.4.1.1"],
    "3.4.1": ["1.2.1", "1.4.1"], "3.4.2": ["1.2.1", "1.4.1"],
    "3.5.2": ["1.2.1", "1.4.1"],
}

SCF_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1.1": ["IAC-07"], "1.1.1.2": ["IAC-07"], "1.1.1.3": ["IAC-07"],
    "1.1.2.1": ["IAC-07", "NET-03"],
    "1.2.1": ["NET-03"], "1.2.2": ["IAC-11"], "1.2.3": ["IAC-11"],
    "1.2.4": ["IAC-12"], "1.2.5": ["IAC-12"], "1.2.6": ["IAC-12"],
    "1.2.7": ["NET-14"],
    "1.3.1": ["IAC-17"], "1.3.2": ["IAC-17"],
    "1.4.1": ["IAC-09"], "1.4.2": ["CRY-01"], "1.4.3": ["IAC-10"], "1.4.4": ["IAC-09"],
    "1.5.1": ["LOG-01"], "1.5.2": ["LOG-01"], "1.5.3": ["MON-01"],
    "1.5.4": ["LOG-07"],
    "1.6.1": ["NET-16"], "1.6.2": ["NET-16"], "1.6.3": ["NET-16"],
    "1.6.4": ["NET-16"],
    "1.7.1": ["CFG-02"], "1.7.2": ["CFG-02"], "1.7.3": ["CRY-01"],
    "1.8.1": ["CRY-03"],
    "1.9.1": ["NET-15"], "1.9.2": ["MON-01"], "1.9.3": ["NET-15"], "1.9.4": ["NET-15"],
    "1.10": ["NET-03"],
    "2.1.1": ["NET-04"],
    "3.1.1.1": ["NET-14"], "3.1.1.2": ["NET-04"], "3.1.1.3": ["LOG-01"],
    "3.1.2.1": ["LOG-01"], "3.1.2.2": ["NET-04"], "3.1.2.3": ["NET-14"],
    "3.1.3.1": ["NET-04"], "3.1.3.2": ["NET-14"], "3.1.3.3": ["LOG-01"],
    "3.1.4.1": ["NET-05"], "3.1.4.2": ["NET-04"], "3.1.4.3": ["NET-04"],
    "3.1.4.4": ["NET-04"],
    "3.2.1.1": ["NET-04"], "3.2.2": ["NET-04"], "3.2.3": ["NET-04"],
    "3.2.4": ["NET-04"], "3.2.5": ["NET-04"],
    "3.3.1": ["NET-04"], "3.3.2": ["NET-04"],
    "3.4.1": ["NET-04"], "3.4.2": ["NET-04"],
    "3.5.1": ["NET-04"], "3.5.2": ["NET-04"],
    "4.1": ["BCD-05"], "4.2": ["BCD-05"], "4.3": ["LOG-01"],
}


# ── Native (non-CIS) security checks ──────────────────────────────────────
NATIVE_CHECKS: dict[str, tuple[int, list[str], list[str], list[str]]] = {
    "Weak Cipher Suite":           (33, ["3.10", "12.6"], ["4.2.1"], ["CRY-01"]),
    "Insecure Protocol Use":       (40, ["4.8", "12.6"], ["2.2.4", "2.2.7"], ["NET-14"]),
    "Shadow ACL Rule":             (34, ["12.3"], ["1.2.1"], ["NET-05"]),
    "Overly Permissive ACL":       (25, ["12.3"], ["1.2.1", "1.3.1"], ["NET-05"]),
    "Missing Interface Description": (45, ["4.2"], ["2.2.1"], ["AST-01"]),
    "Active Interface Not Shutdown": (43, ["4.2"], ["2.2.4"], ["NET-04"]),
}


WEAK_SSH_CIPHERS = {"3des-cbc", "des", "aes128-cbc"}

# ── Label formatters ─────────────────────────────────────────────────────────
def _cis_label(ids: list[str]) -> str:
    return ", ".join(f"CIS {i}" for i in ids) if ids else ""


def _pci_label(ids: list[str]) -> str:
    return ", ".join(f"PCI {i}" for i in ids) if ids else ""


def _scf_label(ids: list[str]) -> str:
    return ", ".join(ids) if ids else ""


# ══════════════════════════════════════════════════════════════════════════════
# Parser
# ══════════════════════════════════════════════════════════════════════════════
class NXOSParser:
    def __init__(self, config_file: str):
        self.config_file = config_file
        self.source_label = os.path.basename(config_file)
        with open(config_file, "r", encoding="utf-8", errors="replace") as fh:
            self.raw = fh.read()
        self.lines = self.raw.splitlines()
        self.hostname: str = ""
        self.nxos_version: str = ""
        self.platform: str = ""
        self.cis_benchmark_name: str = ""

        self.features: list[str] = []
        self.interfaces: list[dict] = []
        self.vlans: list[dict] = []
        self.acls: list[str] = []
        self.acl_entries: list[dict] = []
        self.users: list[dict] = []
        self.ntp_servers: list[dict] = []
        self.snmp_communities: list[dict] = []
        self.snmp_v3_users: list[dict] = []
        self.logging_hosts: list[str] = []
        self.dns_servers: list[str] = []
        self.tacacs_servers: list[str] = []
        self.radius_servers: list[str] = []
        self.vrfs: list[str] = []

        self.system: dict[str, tuple[str, int | str]] = {}
        self.catalog: dict[str, dict] = {}
        self.cis_results: dict[str, dict] = {}
        self.issues: list[dict] = []
        self._seen: set[tuple] = set()

    def _load_catalog(self):
        tar_path = _find_audits_tar()
        if not tar_path:
            return
        try:
            with tarfile.open(tar_path, "r:gz") as tf:
                for level, member_name in CIS_AUDIT_MEMBERS.items():
                    try:
                        f = tf.extractfile(member_name)
                    except KeyError:
                        for m in tf.getmembers():
                            if member_name in m.name:
                                f = tf.extractfile(m)
                                break
                        else:
                            continue
                    if f is None:
                        continue
                    content = f.read().decode("utf-8", errors="replace")
                    parsed = _parse_nxos_audit(content, level)
                    for cid, data in parsed.items():
                        if cid not in self.catalog or not self.catalog[cid].get("info"):
                            self.catalog[cid] = data
        except Exception as exc:
            print(f"[!] Warning: could not read audits.tar.gz: {exc}")
        if self.catalog:
            self.cis_benchmark_name = CIS_BENCHMARK_NAME
            print(f"[+] Loaded {len(self.catalog)} CIS benchmark item(s) from audit files")

    # ── Line helpers ────────────────────────────────────────────────────────
    def _has(self, pattern: str) -> tuple[bool, int | str, str]:
        for i, line in enumerate(self.lines, 1):
            if re.search(pattern, line):
                return True, i, line
        return False, "", ""

    def _all(self, pattern: str):
        for i, line in enumerate(self.lines, 1):
            m = re.search(pattern, line)
            if m:
                yield i, line, m

    def _val(self, pattern: str, group: int = 1) -> str:
        for _i, line in enumerate(self.lines, 1):
            m = re.search(pattern, line)
            if m:
                try:
                    return m.group(group)
                except IndexError:
                    return m.group(0)
        return ""

    # ── Core parser ─────────────────────────────────────────────────────────
    def parse(self):
        self._load_catalog()
        self._parse_basic()
        self._parse_features()
        self._parse_interfaces()
        self._parse_vlans()
        self._parse_acls()
        self._parse_users()
        self._parse_ntp()
        self._parse_snmp()
        self._parse_logging()
        self._parse_dns()
        self._parse_aaa()
        self._parse_vrfs()
        self._run_cis_checks()
        self._check_native()

    def _parse_basic(self):
        self.hostname = self._val(r'^hostname\s+(\S+)')
        self.nxos_version = self._val(r'^version\s+(\S+)') or self._val(r'nxos[.:]?([\d.()]+)')
        m = re.search(r'^boot nxos\s+(\S+)', self.raw, re.M)
        if m and not self.nxos_version:
            self.nxos_version = m.group(1)
        self.platform = "NX-OS"

        self.system["Hostname"] = (self.hostname or "(not set)", "")
        self.system["NX-OS Version"] = (self.nxos_version or "(unknown)", "")
        self.system["CIS Benchmark"] = (self.cis_benchmark_name or "(audit files not loaded)", "")

    def _parse_features(self):
        for ln, line, m in self._all(r'^feature\s+(\S+)'):
            self.features.append(m.group(1))
        self.system["Enabled Features"] = (", ".join(self.features) if self.features else "(none)", "")

    def _parse_interfaces(self):
        intf_re = re.compile(r'^interface\s+(\S+)', re.I)
        idx = 0
        while idx < len(self.lines):
            m = intf_re.match(self.lines[idx])
            if not m:
                idx += 1
                continue
            name = m.group(1)
            start_line = idx + 1
            info = {
                "name": name, "line": start_line, "shutdown": False,
                "ip": "", "description": "", "switchport": False,
                "acl_in": "", "acl_out": "",
                "no_ip_redirects": False, "no_ip_proxy_arp": False,
                "no_ip_directed_broadcast": False,
                "vlan": "", "speed": "", "duplex": "", "channel_group": "",
                "storm_control": False, "dhcp_trust": False,
                "ipv6_ra_guard": False,
            }
            idx += 1
            while idx < len(self.lines) and not re.match(r'^\S', self.lines[idx]):
                l = self.lines[idx].strip()
                if l == "shutdown":
                    info["shutdown"] = True
                elif l.startswith("description "):
                    info["description"] = l[12:].strip()
                elif re.match(r'ip address\s+(\d+\.\d+\.\d+\.\d+)', l):
                    info["ip"] = re.match(r'ip address\s+(\S+)', l).group(1)
                elif l == "switchport" or l.startswith("switchport "):
                    info["switchport"] = True
                    vm = re.match(r'switchport access vlan\s+(\d+)', l)
                    if vm:
                        info["vlan"] = vm.group(1)
                elif l.startswith("ip access-group "):
                    parts = l.split()
                    if len(parts) >= 4:
                        if parts[3] == "in":
                            info["acl_in"] = parts[2]
                        elif parts[3] == "out":
                            info["acl_out"] = parts[2]
                elif l == "no ip redirects":
                    info["no_ip_redirects"] = True
                elif l == "no ip proxy-arp":
                    info["no_ip_proxy_arp"] = True
                elif l == "no ip directed-broadcast":
                    info["no_ip_directed_broadcast"] = True
                elif l.startswith("storm-control"):
                    info["storm_control"] = True
                elif l == "ip dhcp snooping trust":
                    info["dhcp_trust"] = True
                elif l.startswith("ipv6 nd ra-guard"):
                    info["ipv6_ra_guard"] = True
                elif l.startswith("channel-group"):
                    cm = re.match(r'channel-group\s+(\d+)', l)
                    if cm:
                        info["channel_group"] = cm.group(1)
                idx += 1
            self.interfaces.append(info)

    def _parse_vlans(self):
        for ln, line, m in self._all(r'^vlan\s+(\d+)'):
            vid = m.group(1)
            name = ""
            li = ln
            while li < len(self.lines) and not re.match(r'^\S', self.lines[li]):
                nm = re.match(r'\s+name\s+(\S+)', self.lines[li])
                if nm:
                    name = nm.group(1)
                li += 1
            self.vlans.append({"id": vid, "name": name, "line": ln})

    def _parse_acls(self):
        acl_re = re.compile(r'^ip access-list\s+(\S+)', re.I)
        idx = 0
        while idx < len(self.lines):
            m = acl_re.match(self.lines[idx])
            if not m:
                idx += 1
                continue
            acl_name = m.group(1)
            if acl_name not in self.acls:
                self.acls.append(acl_name)
            idx += 1
            seq = 0
            while idx < len(self.lines) and not re.match(r'^\S', self.lines[idx]):
                l = self.lines[idx].strip()
                entry_m = re.match(r'(\d+\s+)?(permit|deny)\s+(.*)', l, re.I)
                if entry_m:
                    seq += 1
                    action = entry_m.group(2).lower()
                    rest = entry_m.group(3)
                    proto, src, dst = "ip", "any", "any"
                    parts = rest.split()
                    if parts:
                        proto = parts[0]
                        if len(parts) >= 2:
                            src = parts[1]
                        if len(parts) >= 3:
                            dst = parts[2]
                    self.acl_entries.append({
                        "acl": acl_name, "seq": seq, "action": action,
                        "protocol": proto, "src": src, "dst": dst,
                        "log": "log" in l.lower(), "line": idx + 1,
                        "raw": l,
                    })
                idx += 1

    def _parse_users(self):
        for ln, line, m in self._all(r'^username\s+(\S+)'):
            name = m.group(1)
            role = ""
            rm = re.search(r'role\s+(\S+)', line)
            if rm:
                role = rm.group(1)
            has_pass = bool(re.search(r'password\s+', line))
            self.users.append({"name": name, "role": role, "password": has_pass, "line": ln})

    def _parse_ntp(self):
        for ln, line, m in self._all(r'^ntp server\s+(\S+)'):
            srv = m.group(1)
            key = ""
            km = re.search(r'key\s+(\d+)', line)
            if km:
                key = km.group(1)
            self.ntp_servers.append({"server": srv, "key": key, "line": ln})

    def _parse_snmp(self):
        for ln, line, m in self._all(r'^snmp-server community\s+(\S+)'):
            comm = m.group(1)
            rw = "RW" if "rw" in line.lower() else "RO"
            self.snmp_communities.append({"community": comm, "access": rw, "line": ln})
        for ln, line, m in self._all(r'^snmp-server user\s+(\S+)'):
            self.snmp_v3_users.append({"user": m.group(1), "line": ln})

    def _parse_logging(self):
        for ln, line, m in self._all(r'^logging server\s+(\S+)'):
            self.logging_hosts.append(m.group(1))

    def _parse_dns(self):
        for ln, line, m in self._all(r'^(?:ip name-server|ip domain-name)\s+(\S+)'):
            self.dns_servers.append(m.group(1))

    def _parse_aaa(self):
        for ln, line, m in self._all(r'^tacacs-server host\s+(\S+)'):
            self.tacacs_servers.append(m.group(1))
        for ln, line, m in self._all(r'^radius-server host\s+(\S+)'):
            self.radius_servers.append(m.group(1))

    def _parse_vrfs(self):
        for ln, line, m in self._all(r'^vrf context\s+(\S+)'):
            self.vrfs.append(m.group(1))

    # ══════════════════════════════════════════════════════════════════════════
    # CIS Benchmark checks
    # ══════════════════════════════════════════════════════════════════════════
    def _cis_title(self, cid: str) -> tuple[str, str]:
        if cid in self.catalog:
            return self.catalog[cid]["level"], self.catalog[cid]["title"]
        entry = CIS_CATALOG.get(cid)
        if entry:
            return entry
        return "L1", f"CIS {cid}"

    def _run_cis_checks(self):
        checks = [m for m in dir(self) if m.startswith("_cis_") and callable(getattr(self, m))
                   and m != "_cis_title"]
        for method_name in sorted(checks):
            cid = method_name[5:].replace("_", ".")
            fn = getattr(self, method_name)
            try:
                result = fn()
                if result:
                    self._emit_cis(cid, result)
            except Exception as exc:
                self._emit_cis(cid, {"status": "MANUAL",
                    "evidence": f"Check raised an error: {exc}"})

    def _emit_cis(self, cid: str, res: dict):
        lvl, title = self._cis_title(cid)
        cat = self.catalog.get(cid, {})
        info = cat.get("info") or f"CIS {cid}: {title}."
        solution = cat.get("solution") or "See the CIS Cisco NX-OS Benchmark for remediation steps."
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
            self._issue(res.get("severity") or "INFO", f"{title} \u2014 Manual Review Required", cid, umbrella,
                        info, solution, details=res.get("evidence", ""), line=res.get("line", ""),
                        validated=False, vuln_id=res_vuln)
        elif status == "VERIFY":
            self._issue("INFO", f"{title} \u2014 Verify Environment-Specific Value", cid, umbrella,
                        f"{title}: configured \u2014 confirm the value is what your organization requires. " + info,
                        "No action needed if the value shown is correct.",
                        details=res.get("evidence", ""), line=res.get("line", ""), validated=False,
                        vuln_id=NO_VULN)
        self.cis_results[cid] = {
            "level": lvl, "title": title, "status": status, "severity": sev if status == "FAIL" else "",
            "evidence": res.get("evidence", "") or ("; ".join(f"{o}: {e}" for o, e, _l, _v in items[:15])
                                                   + (f" \u2026 (+{len(items) - 15} more)" if len(items) > 15 else "")),
            "count": len(items),
            "vulns": [v for v in dict.fromkeys(vulns_used) if v],
        }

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

    # ── Individual CIS checks ──────────────────────────────────────────────
    def _cis_1_1_1_1(self):
        ok, ln, _ = self._has(r'(?:tacacs-server host|aaa group server tacacs)')
        if ok:
            return {"status": "PASS", "evidence": "TACACS+ configured", "line": ln}
        return {"status": "FAIL", "evidence": "TACACS+ server not configured"}

    def _cis_1_1_1_2(self):
        ok, ln, _ = self._has(r'ssh key\s+')
        if ok:
            return {"status": "PASS", "evidence": "SSH key authentication configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify SSH key authentication is in use"}

    def _cis_1_1_1_3(self):
        ok, ln, _ = self._has(r'(?:radius-server host|aaa group server radius)')
        if ok:
            return {"status": "PASS", "evidence": "RADIUS configured", "line": ln}
        return {"status": "MANUAL", "evidence": "RADIUS server not configured — verify if applicable"}

    def _cis_1_1_2_1(self):
        ok, ln, _ = self._has(r'aaa authentication login')
        if ok:
            return {"status": "PASS", "evidence": "VTY line authentication configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authentication login configured for VTY"}

    def _cis_1_2_1(self):
        ok, ln, txt = self._has(r'line vty')
        if not ok:
            return {"status": "MANUAL", "evidence": "No VTY line configuration found"}
        has_acl = False
        for _, l, _ in self._all(r'^\s+access-class\s+'):
            has_acl = True
        if has_acl:
            return {"status": "PASS", "evidence": "Access-class applied to VTY", "line": ln}
        return {"status": "FAIL", "evidence": "No access-class restricting VTY access", "line": ln}

    def _cis_1_2_2(self):
        ok, ln, _ = self._has(r'login block-for\s+')
        if ok:
            return {"status": "PASS", "evidence": "IP blocking on failed logins configured", "line": ln}
        return {"status": "FAIL", "evidence": "No login block-for configured"}

    def _cis_1_2_3(self):
        ok, ln, txt = self._has(r'ssh login-attempts\s+(\d+)')
        if ok:
            m = re.search(r'ssh login-attempts\s+(\d+)', txt)
            if m and int(m.group(1)) <= 3:
                return {"status": "PASS", "evidence": f"SSH login attempts limited to {m.group(1)}", "line": ln}
            return {"status": "FAIL", "evidence": f"SSH login attempts set to {m.group(1)} (should be <= 3)", "line": ln}
        return {"status": "FAIL", "evidence": "ssh login-attempts not configured"}

    def _cis_1_2_4(self):
        ok, ln, txt = self._has(r'line con')
        if not ok:
            return {"status": "MANUAL", "evidence": "No console line configuration found"}
        for i, l, m in self._all(r'exec-timeout\s+(\d+)'):
            if "line con" in self.lines[max(0, i-5):i]:
                val = int(m.group(1))
                if val <= 10 and val > 0:
                    return {"status": "PASS", "evidence": f"Console exec-timeout set to {val}", "line": i}
                return {"status": "FAIL", "evidence": f"Console exec-timeout is {val} (should be <= 10)", "line": i}
        return {"status": "FAIL", "evidence": "No exec-timeout configured for console"}

    def _cis_1_2_5(self):
        ok, ln, txt = self._has(r'line vty')
        if not ok:
            return {"status": "MANUAL", "evidence": "No VTY line configuration found"}
        for i, l, m in self._all(r'exec-timeout\s+(\d+)'):
            return {"status": "PASS", "evidence": f"VTY exec-timeout configured", "line": i}
        return {"status": "FAIL", "evidence": "No exec-timeout configured for VTY sessions"}

    def _cis_1_2_6(self):
        ok, ln, txt = self._has(r'line vty\s+\d+\s+(\d+)')
        if ok:
            return {"status": "PASS", "evidence": "VTY session limit configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify maximum VTY sessions are limited"}

    def _cis_1_2_7(self):
        if "telnet" not in self.features:
            return {"status": "PASS", "evidence": "Telnet feature is not enabled"}
        ok, ln, _ = self._has(r'^feature telnet')
        return {"status": "FAIL", "evidence": "Telnet feature is enabled", "line": ln}

    def _cis_1_3_1(self):
        ok, ln, _ = self._has(r'^banner motd')
        if ok:
            return {"status": "PASS", "evidence": "Pre-authentication (MOTD) banner configured", "line": ln}
        return {"status": "FAIL", "evidence": "No pre-authentication banner (banner motd) configured"}

    def _cis_1_3_2(self):
        ok, ln, _ = self._has(r'^banner exec')
        if ok:
            return {"status": "PASS", "evidence": "Post-authentication (exec) banner configured", "line": ln}
        return {"status": "FAIL", "evidence": "No post-authentication banner (banner exec) configured"}

    def _cis_1_4_1(self):
        ok, ln, _ = self._has(r'password strength-check')
        if ok:
            return {"status": "PASS", "evidence": "Password complexity requirements enabled", "line": ln}
        return {"status": "FAIL", "evidence": "password strength-check not enabled"}

    def _cis_1_4_2(self):
        ok, ln, _ = self._has(r'(?:feature password|service password-encryption)')
        if ok:
            return {"status": "PASS", "evidence": "Password encryption configured", "line": ln}
        return {"status": "FAIL", "evidence": "Password encryption not configured"}

    def _cis_1_4_3(self):
        ok, ln, _ = self._has(r'username.*expire')
        if ok:
            return {"status": "PASS", "evidence": "Password lifetime configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify password lifetime/warning/grace settings for local credentials"}

    def _cis_1_4_4(self):
        ok, ln, txt = self._has(r'password.*min-length\s+(\d+)')
        if not ok:
            ok, ln, txt = self._has(r'security password min-length\s+(\d+)')
        if ok:
            return {"status": "PASS", "evidence": "Password minimum length configured", "line": ln}
        return {"status": "FAIL", "evidence": "No password minimum length configured"}

    def _cis_1_5_1(self):
        ok, ln, _ = self._has(r'^logging server\s+')
        if ok:
            return {"status": "PASS", "evidence": "Syslog logging configured", "line": ln}
        return {"status": "FAIL", "evidence": "No syslog logging server configured"}

    def _cis_1_5_2(self):
        ok, ln, _ = self._has(r'aaa accounting')
        if ok:
            return {"status": "PASS", "evidence": "AAA accounting configured for login events", "line": ln}
        return {"status": "FAIL", "evidence": "No AAA accounting configured for login events"}

    def _cis_1_5_3(self):
        if "netflow" in self.features:
            return {"status": "PASS", "evidence": "Netflow feature enabled"}
        ok, ln, _ = self._has(r'flow record\s+')
        if ok:
            return {"status": "PASS", "evidence": "Netflow flow record configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Netflow not configured — verify if required"}

    def _cis_1_5_4(self):
        ok, ln, _ = self._has(r'logging timestamp')
        if ok:
            return {"status": "PASS", "evidence": "Logging timestamps configured", "line": ln}
        return {"status": "FAIL", "evidence": "Logging timestamps not configured"}

    def _cis_1_6_1(self):
        count = len(self.ntp_servers)
        if count >= 2:
            return {"status": "PASS", "evidence": f"{count} NTP servers configured"}
        if count == 1:
            return {"status": "FAIL", "evidence": "Only 1 NTP server configured — need at least 2"}
        return {"status": "FAIL", "evidence": "No NTP servers configured"}

    def _cis_1_6_2(self):
        ok, ln, _ = self._has(r'^clock timezone\s+')
        if ok:
            return {"status": "PASS", "evidence": "Time zone configured", "line": ln}
        return {"status": "FAIL", "evidence": "No time zone configured (clock timezone)"}

    def _cis_1_6_3(self):
        ok, ln, _ = self._has(r'^clock summer-time')
        if ok:
            return {"status": "PASS", "evidence": "Daylight savings configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify if daylight savings time configuration is needed"}

    def _cis_1_6_4(self):
        ok, ln, _ = self._has(r'^ntp authenticate')
        if ok:
            return {"status": "PASS", "evidence": "NTP authentication enabled", "line": ln}
        return {"status": "FAIL", "evidence": "NTP authentication not enabled"}

    def _cis_1_7_1(self):
        ok, ln, _ = self._has(r'(?:no\s+)?system default switchport.*poap')
        ok2, ln2, _ = self._has(r'no boot poap enable')
        if ok2:
            return {"status": "PASS", "evidence": "POAP disabled", "line": ln2}
        if ok:
            return {"status": "PASS", "evidence": "POAP configuration found", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify POAP is disabled (Power on Auto Provisioning)"}

    def _cis_1_7_2(self):
        ok, ln, _ = self._has(r'no boot ipxe')
        if ok:
            return {"status": "PASS", "evidence": "iPXE disabled", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify iPXE is disabled"}

    def _cis_1_7_3(self):
        ok, ln, txt = self._has(r'ssh key rsa\s+(\d+)')
        if ok:
            m = re.search(r'ssh key rsa\s+(\d+)', txt)
            if m and int(m.group(1)) >= 2048:
                return {"status": "PASS", "evidence": f"SSH RSA key size: {m.group(1)} bits", "line": ln}
            return {"status": "FAIL", "evidence": f"SSH RSA key size {m.group(1)} < 2048", "line": ln}
        return {"status": "FAIL", "evidence": "SSH key modulus length not configured"}

    def _cis_1_8_1(self):
        ok, ln, _ = self._has(r'fips mode enable')
        if ok:
            return {"status": "PASS", "evidence": "FIPS mode enabled", "line": ln}
        return {"status": "MANUAL", "evidence": "FIPS mode not enabled — verify if required by policy"}

    def _cis_1_9_1(self):
        if self.snmp_v3_users:
            return {"status": "PASS", "evidence": f"SNMPv3 user(s) configured: {len(self.snmp_v3_users)}"}
        return {"status": "FAIL", "evidence": "No SNMPv3 users configured"}

    def _cis_1_9_2(self):
        ok, ln, _ = self._has(r'snmp-server enable traps')
        if ok:
            return {"status": "PASS", "evidence": "SNMP traps enabled", "line": ln}
        return {"status": "FAIL", "evidence": "No SNMP traps configured"}

    def _cis_1_9_3(self):
        ok, ln, _ = self._has(r'snmp-server source-interface traps')
        if ok:
            return {"status": "PASS", "evidence": "SNMP trap source interface configured", "line": ln}
        return {"status": "FAIL", "evidence": "No source interface configured for SNMP traps"}

    def _cis_1_9_4(self):
        for c in self.snmp_communities:
            if c["access"] == "RW":
                return {"status": "FAIL",
                        "items": [(f"community {c['community']}", "SNMP RW access configured", c["line"])]}
        return {"status": "PASS", "evidence": "No SNMP RW communities found"}

    def _cis_1_10(self):
        ok, ln, _ = self._has(r'^interface mgmt0')
        if ok:
            return {"status": "PASS", "evidence": "Dedicated management interface (mgmt0) configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify a dedicated management interface is in use"}

    def _cis_2_1_1(self):
        ok, ln, _ = self._has(r'(?:copp|control-plane)')
        if ok:
            return {"status": "PASS", "evidence": "Control Plane Policing configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify Control Plane Policing (CoPP) is configured"}

    def _cis_3_1_1_1(self):
        ok, _, _ = self._has(r'^router eigrp')
        if not ok:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        ok2, ln, _ = self._has(r'authentication')
        if ok2:
            return {"status": "PASS", "evidence": "EIGRP authentication configured", "line": ln}
        return {"status": "FAIL", "evidence": "EIGRP configured without authentication"}

    def _cis_3_1_1_2(self):
        ok, _, _ = self._has(r'^router eigrp')
        if not ok:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        ok2, ln, _ = self._has(r'passive-interface')
        if ok2:
            return {"status": "PASS", "evidence": "EIGRP passive interfaces configured", "line": ln}
        return {"status": "FAIL", "evidence": "No EIGRP passive interfaces configured"}

    def _cis_3_1_1_3(self):
        ok, _, _ = self._has(r'^router eigrp')
        if not ok:
            return {"status": "NA", "evidence": "EIGRP not configured"}
        ok2, ln, _ = self._has(r'log-adjacency-changes')
        if ok2:
            return {"status": "PASS", "evidence": "EIGRP log-adjacency-changes configured", "line": ln}
        return {"status": "FAIL", "evidence": "EIGRP log-adjacency-changes not configured"}

    def _cis_3_1_2_1(self):
        ok, _, _ = self._has(r'^router bgp')
        if not ok:
            return {"status": "NA", "evidence": "BGP not configured"}
        ok2, ln, _ = self._has(r'log-neighbor-changes')
        if ok2:
            return {"status": "PASS", "evidence": "BGP log-neighbor-changes configured", "line": ln}
        return {"status": "FAIL", "evidence": "BGP log-neighbor-changes not configured"}

    def _cis_3_1_2_2(self):
        ok, _, _ = self._has(r'^router bgp')
        if not ok:
            return {"status": "NA", "evidence": "BGP not configured"}
        ok2, ln, _ = self._has(r'maximum-prefix')
        if ok2:
            return {"status": "PASS", "evidence": "BGP maximum-prefix configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify BGP route limits are configured"}

    def _cis_3_1_2_3(self):
        ok, _, _ = self._has(r'^router bgp')
        if not ok:
            return {"status": "NA", "evidence": "BGP not configured"}
        ok2, ln, _ = self._has(r'password\s+')
        if ok2:
            return {"status": "PASS", "evidence": "BGP authentication configured", "line": ln}
        return {"status": "FAIL", "evidence": "BGP configured without neighbor authentication"}

    def _cis_3_1_3_1(self):
        ok, _, _ = self._has(r'^router ospf')
        if not ok:
            return {"status": "NA", "evidence": "OSPF not configured"}
        ok2, ln, _ = self._has(r'passive-interface')
        if ok2:
            return {"status": "PASS", "evidence": "OSPF passive interfaces configured", "line": ln}
        return {"status": "FAIL", "evidence": "No OSPF passive interfaces configured"}

    def _cis_3_1_3_2(self):
        ok, _, _ = self._has(r'^router ospf')
        if not ok:
            return {"status": "NA", "evidence": "OSPF not configured"}
        ok2, ln, _ = self._has(r'ip ospf authentication')
        if ok2:
            return {"status": "PASS", "evidence": "OSPF authentication configured", "line": ln}
        ok3, ln3, _ = self._has(r'ip ospf message-digest-key')
        if ok3:
            return {"status": "PASS", "evidence": "OSPF MD5 authentication configured", "line": ln3}
        return {"status": "FAIL", "evidence": "OSPF configured without authentication"}

    def _cis_3_1_3_3(self):
        ok, _, _ = self._has(r'^router ospf')
        if not ok:
            return {"status": "NA", "evidence": "OSPF not configured"}
        ok2, ln, _ = self._has(r'log-adjacency-changes')
        if ok2:
            return {"status": "PASS", "evidence": "OSPF log-adjacency-changes configured", "line": ln}
        return {"status": "FAIL", "evidence": "OSPF log-adjacency-changes not configured"}

    def _cis_3_1_4_1(self):
        items = []
        for intf in self.interfaces:
            if intf["ip"] and not intf["shutdown"] and not intf["switchport"]:
                if not re.match(r'(?i)(loopback|mgmt)', intf["name"]):
                    ok = False
                    for _, l, _ in self._all(r'ip verify unicast source reachable-via'):
                        ok = True
                        break
                    if not ok:
                        items.append((intf["name"], "No uRPF/ingress filtering", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "Anti-spoofing protections configured on L3 interfaces"}

    def _cis_3_1_4_2(self):
        loopbacks = [i for i in self.interfaces if re.match(r'(?i)loopback', i["name"])]
        if loopbacks:
            return {"status": "PASS", "evidence": f"{len(loopbacks)} loopback interface(s) configured"}
        return {"status": "FAIL", "evidence": "No loopback interface configured for routing protocol peering"}

    def _cis_3_1_4_3(self):
        ok, ln, _ = self._has(r'ip multicast-routing')
        if ok:
            return {"status": "MANUAL", "evidence": "Multicast routing is enabled — verify if required", "line": ln}
        return {"status": "PASS", "evidence": "Multicast routing not enabled — unicast only"}

    def _cis_3_1_4_4(self):
        ok, _, _ = self._has(r'hsrp')
        if not ok:
            return {"status": "NA", "evidence": "HSRP not configured"}
        ok2, ln, _ = self._has(r'(?:authentication|preempt)')
        if ok2:
            return {"status": "PASS", "evidence": "HSRP protections configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify HSRP is configured with proper protections"}

    def _cis_3_2_1_1(self):
        ok, ln, _ = self._has(r'ipv6 nd ra-guard')
        if ok:
            return {"status": "PASS", "evidence": "RA Guard configured", "line": ln}
        for intf in self.interfaces:
            if intf.get("ipv6_ra_guard"):
                return {"status": "PASS", "evidence": "RA Guard configured on interface(s)"}
        return {"status": "FAIL", "evidence": "IPv6 RA Guard not configured"}

    def _cis_3_2_2(self):
        items = []
        for intf in self.interfaces:
            if intf["ip"] and not intf["shutdown"] and not intf["switchport"]:
                if not re.match(r'(?i)(loopback|mgmt)', intf["name"]):
                    if not intf["no_ip_redirects"]:
                        items.append((intf["name"], "ICMP redirects not disabled", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "ICMP redirects disabled on all L3 interfaces"}

    def _cis_3_2_3(self):
        items = []
        for intf in self.interfaces:
            if intf["ip"] and not intf["shutdown"] and not intf["switchport"]:
                if not re.match(r'(?i)(loopback|mgmt)', intf["name"]):
                    if not intf["no_ip_proxy_arp"]:
                        items.append((intf["name"], "Proxy ARP not disabled", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "Proxy ARP disabled on all L3 interfaces"}

    def _cis_3_2_4(self):
        items = []
        for intf in self.interfaces:
            if intf["ip"] and not intf["shutdown"] and not intf["switchport"]:
                if not re.match(r'(?i)(loopback|mgmt)', intf["name"]):
                    if not intf["no_ip_directed_broadcast"]:
                        items.append((intf["name"], "IP directed-broadcast not disabled", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "IP directed broadcasts disabled on all L3 interfaces"}

    def _cis_3_2_5(self):
        ok, ln, _ = self._has(r'^no ip source-route')
        if ok:
            return {"status": "PASS", "evidence": "IP source-routing disabled", "line": ln}
        return {"status": "FAIL", "evidence": "IP source-routing not disabled"}

    def _cis_3_3_1(self):
        ok, ln, _ = self._has(r'ip dhcp snooping')
        if ok:
            return {"status": "PASS", "evidence": "DHCP snooping configured", "line": ln}
        return {"status": "FAIL", "evidence": "DHCP snooping not configured"}

    def _cis_3_3_2(self):
        for intf in self.interfaces:
            if intf.get("storm_control"):
                return {"status": "PASS", "evidence": "Storm control configured on interface(s)"}
        return {"status": "FAIL", "evidence": "Storm control not configured on any interface"}

    def _cis_3_4_1(self):
        if "lldp" in self.features:
            return {"status": "PASS", "evidence": "LLDP feature enabled"}
        ok, ln, _ = self._has(r'^feature lldp')
        if ok:
            return {"status": "PASS", "evidence": "LLDP enabled", "line": ln}
        return {"status": "MANUAL", "evidence": "LLDP not enabled — verify if required by policy"}

    def _cis_3_4_2(self):
        ok, ln, _ = self._has(r'^no cdp enable')
        if ok:
            return {"status": "PASS", "evidence": "CDP disabled globally", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify CDP is configured appropriately"}

    def _cis_3_5_1(self):
        ok, _, _ = self._has(r'(?:feature fcoe|feature fport)')
        if not ok:
            return {"status": "NA", "evidence": "FCoE/Fiber Channel not configured"}
        return {"status": "MANUAL", "evidence": "Verify Fiber Channel configuration follows best practices"}

    def _cis_3_5_2(self):
        ok, _, _ = self._has(r'(?:feature fcoe|feature fport)')
        if not ok:
            return {"status": "NA", "evidence": "FCoE not configured"}
        ok2, ln, _ = self._has(r'zone\s+')
        if ok2:
            return {"status": "PASS", "evidence": "FCoE zoning configured", "line": ln}
        return {"status": "FAIL", "evidence": "FCoE is configured but zoning is missing"}

    def _cis_4_1(self):
        ok, ln, _ = self._has(r'scheduler job name')
        if ok:
            return {"status": "PASS", "evidence": "Scheduler job configured for backup", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify local configuration backup schedule exists"}

    def _cis_4_2(self):
        ok, ln, _ = self._has(r'(?:copy running-config|archive)')
        if ok:
            return {"status": "MANUAL", "evidence": "Verify remote backup schedule", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify a remote backup schedule is configured"}

    def _cis_4_3(self):
        ok, ln, _ = self._has(r'logging level.*5')
        if ok:
            return {"status": "PASS", "evidence": "Configuration change alerting configured", "line": ln}
        return {"status": "MANUAL", "evidence": "Verify alerts on configuration changes are configured"}

    # ── Native checks ──────────────────────────────────────────────────────
    def _check_native(self):
        self._check_interfaces_native()
        self._check_acls_native()

    def _check_interfaces_native(self):
        for intf in self.interfaces:
            if intf["switchport"] and not intf["shutdown"] and not intf["description"]:
                self._issue("LOW", "Missing Interface Description", "",
                            intf["name"],
                            f"Interface {intf['name']} has no description.",
                            "Add a description to identify the purpose of each interface.",
                            line=intf["line"], vuln_id=45)

    def _check_acls_native(self):
        for e in self.acl_entries:
            if e["action"] == "permit" and e["src"] == "any" and e["dst"] == "any":
                self._issue("HIGH", "Overly Permissive ACL", "",
                            f"ACL {e['acl']} entry",
                            f"ACL {e['acl']} permits any to any — overly permissive.",
                            "Restrict ACL entries to specific source/destination addresses.",
                            line=e["line"], vuln_id=25)


# ══════════════════════════════════════════════════════════════════════════════
# Excel Reporter
# ══════════════════════════════════════════════════════════════════════════════
class ExcelReporter:
    SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    SEV_COLORS = {
        "CRITICAL": (C["critical"], C["critical_l"]),
        "HIGH": (C["high"], C["high_l"]),
        "MEDIUM": (C["medium"], C["medium_l"]),
        "LOW": (C["low"], C["low_l"]),
        "INFO": (C["info"], C["info_l"]),
    }
    STATUS_COLORS = {
        "PASS": ("375623", "E2EFDA"), "FAIL": ("C00000", "FFB3B3"),
        "MANUAL": ("7F6000", "FFF2CC"), "VERIFY": ("0070C0", "BDD7EE"),
        "NA": ("595959", "F2F2F2"),
    }

    def __init__(self, parser: NXOSParser, output_path: str):
        self.p = parser
        self.out = output_path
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

    def _sheet_summary(self):
        ws = self.wb.create_sheet("Summary", 0)
        ws.sheet_view.showGridLines = False
        ws.merge_cells("A1:F1")
        c = ws["A1"]
        c.value = "Cisco NX-OS \u2014 Configuration Security Report"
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
        kv("NX-OS Version", p.nxos_version or "(unknown)")
        kv("Platform", p.platform or "(unknown)")
        kv("CIS Benchmark", p.cis_benchmark_name or "(audit files not loaded)")
        kv("Interfaces", len(p.interfaces))
        kv("VLANs", len(p.vlans))
        kv("ACLs", len(p.acls))
        kv("ACL entries", len(p.acl_entries))
        kv("Features enabled", len(p.features))
        kv("Local users", len(p.users))
        kv("NTP servers", len(p.ntp_servers))
        kv("SNMP communities", len(p.snmp_communities))
        kv("SNMPv3 users", len(p.snmp_v3_users))
        kv("Syslog hosts", len(p.logging_hosts))
        kv("DNS servers", len(p.dns_servers))
        kv("TACACS+ servers", len(p.tacacs_servers))
        kv("RADIUS servers", len(p.radius_servers))
        kv("VRFs", len(p.vrfs))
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
            vuln_txt = "\n".join(f"{v} \u2014 {self._vulns.get(v, '?')}" for v in r["vulns"])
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

    def _sheet_interfaces(self):
        ws = self.wb.create_sheet("Interfaces")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Status", "IP Address", "Description", "ACL In", "ACL Out",
                   "Switchport", "VLAN", "Storm Control", "DHCP Trust", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        for i, intf in enumerate(self.p.interfaces, 1):
            row = i + 1
            shutdown = intf["shutdown"]
            row_bg = self._row_fill(row, shutdown)
            vals = [intf["name"], "shutdown" if shutdown else "up",
                    intf["ip"] or "", intf["description"],
                    intf["acl_in"], intf["acl_out"],
                    "yes" if intf["switchport"] else "", intf["vlan"],
                    "yes" if intf["storm_control"] else "",
                    "yes" if intf["dhcp_trust"] else "",
                    intf["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                c.font = _font(color=C["disabled"] if shutdown else "000000")
                c.alignment = _align("center" if col in (2, 7, 8, 9, 10, 11) else "left")
                if row_bg:
                    c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 24
        self._set_widths(ws, [26, 10, 30, 36, 16, 16, 10, 8, 12, 12, 7])

    def _sheet_acls(self):
        ws = self.wb.create_sheet("Access Lists")
        ws.sheet_view.showGridLines = False
        headers = ["ACL", "Seq", "Action", "Protocol", "Source", "Destination", "Log", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        for i, e in enumerate(self.p.acl_entries, 1):
            row = i + 1
            row_bg = self._row_fill(row)
            is_permit = e["action"] == "permit"
            vals = [e["acl"], e["seq"], e["action"].upper(), e["protocol"],
                    e["src"], e["dst"], "yes" if e["log"] else "", e["line"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 3:
                    c.fill = _fill(C["allow_l"] if is_permit else C["deny_l"])
                    c.font = _font(bold=True, color=C["allow"] if is_permit else C["deny"])
                    c.alignment = _align("center")
                else:
                    c.font = _font()
                    c.alignment = _align("center" if col in (1, 2, 7, 8) else "left")
                    if row_bg:
                        c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 24
        self._set_widths(ws, [22, 8, 10, 10, 30, 30, 6, 7])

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
            m = re.match(r'^([A-Z]+)-?(\d+)(?:\.(\d+))?$', k)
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
        self._sheet_issues()
        self._sheet_export()
        self._mapping_sheet("CIS Controls Mapping",
                            "CIS Controls v8.1 \u2014 Finding Cross-Reference",
                            "Each CIS Control safeguard lists all findings from this config that map to it.",
                            "17375E", "cis_ids", CIS_CTRL_DESC, lambda k: f"CIS {k}")
        self._mapping_sheet("PCI DSS Mapping",
                            "PCI DSS v4.0.1 \u2014 Finding Cross-Reference",
                            "Each PCI DSS v4.0.1 requirement lists all findings from this config that map to it.",
                            "5C1A8C", "pci_ids", PCI_DSS_DESC, lambda k: f"PCI DSS {k}")
        self._mapping_sheet("SCF Mapping",
                            "Secure Controls Framework (SCF 2026.3) \u2014 Finding Cross-Reference",
                            "Each SCF control with at least one finding from this config.",
                            "1A5C3A", "scf_ids", {}, lambda k: f"SCF {k}", show_empty=False)
        self._sheet_pci_detail()
        self.wb.save(self.out)


# ── Batch / CLI ──────────────────────────────────────────────────────────────
_BATCH_SKIP_EXT = {".xlsx", ".xls", ".pyc", ".zip", ".tar", ".gz", ".py", ".json", ".csv", ".pdf"}


def _looks_like_nxos_config(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(200_000)
    except OSError:
        return False
    if re.search(r'(?m)^!Command:\s+show running-config', sample):
        return True
    feat_count = len(re.findall(r'(?m)^feature\s+\S+', sample))
    if feat_count >= 2:
        return True
    if re.search(r'(?m)^boot nxos', sample):
        return True
    if re.search(r'(?m)^version\s+\d+\.\d+\(\d+\)', sample):
        return True
    return False


def _run_one(config_file: str, output_path: str) -> NXOSParser | None:
    print(f"[*] Parsing: {config_file}")
    try:
        parser = NXOSParser(config_file)
        parser.parse()
    except SystemExit as exc:
        print(f"[!] Skipped {config_file}: {exc}")
        return None

    sev_counts: dict[str, int] = defaultdict(int)
    for iss in parser.issues:
        sev_counts[iss["severity"]] += 1

    print(f"[+] Loaded {len(parser.lines)} line(s) from {parser.source_label} "
          f"(NX-OS {parser.nxos_version or '?'})")
    print(f"      Interfaces: {len(parser.interfaces)}   VLANs: {len(parser.vlans)}   "
          f"ACLs: {len(parser.acls)}")
    print(f"      Features: {len(parser.features)}   Users: {len(parser.users)}")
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
            if _looks_like_nxos_config(path):
                configs.append(path)
    if not configs:
        sys.exit(f"No Cisco NX-OS configuration files found under {directory}")
    print(f"[*] Found {len(configs)} NX-OS config file(s)")
    results = []
    for cfg in configs:
        out_dir = output_dir or os.path.dirname(cfg) or "."
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(cfg))[0]
        results.append((cfg, _run_one(cfg, os.path.join(out_dir, f"{stem}_analysis.xlsx"))))
        print()
    ok = sum(1 for _, p in results if p is not None)
    print(f"[*] Batch complete: {ok}/{len(results)} report(s) written.")


def main():
    ap = argparse.ArgumentParser(
        description="Cisco NX-OS Config Analyzer — CIS Benchmark, CIS Controls v8.1, "
                    "PCI DSS v4.0.1, SCF — outputs Excel report(s)",
    )
    ap.add_argument("config", help="Cisco NX-OS running-config file, or directory (batch mode).")
    ap.add_argument("-o", "--output", default=None)
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--recursive", action="store_true")
    args = ap.parse_args()

    if os.path.isdir(args.config):
        _run_batch(args.config, args.output_dir, args.recursive)
        return
    output_path = args.output or f"{os.path.splitext(os.path.basename(args.config))[0]}_analysis.xlsx"
    if _run_one(args.config, output_path) is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
