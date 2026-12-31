#!/usr/bin/env python3
"""
Cisco ASA 9.x Firewall Configuration Analyzer
Parses a Cisco ASA 'show running-config' capture, checks it against
the CIS Cisco ASA 9.x Firewall Benchmark v1.1.0 and the repo's own
vendor-neutral checks (vulns.txt), maps every finding to CIS Controls
v8.1, PCI DSS v4.0.1, SCF 2026.3, and exports findings + config
inventory to Excel.

Usage:
    python cisco_asa_analyzer.py show-run.txt
    python cisco_asa_analyzer.py show-run.txt -o audit.xlsx
    python cisco_asa_analyzer.py ./configs/                 # batch mode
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


# ── vulns.txt ─────────────────────────────────────────────────────────────────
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
    print("[!] Warning: vulns.txt not found — Vuln column will be empty.")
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
            print(f"[!] Warning: vuln_controls.json entries {stale} don't match vulns.txt")
        for cid, desc in data.get("cis_v8_desc", {}).items():
            CIS_CTRL_DESC.setdefault(cid, desc)
        for pid, desc in data.get("pci_dss_desc", {}).items():
            PCI_DSS_DESC.setdefault(pid, desc)
        return _VULN_CONTROLS
    print("[!] Warning: vuln_controls.json not found")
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


def _parse_asa_audit(content: str, level: str) -> dict[str, dict]:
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


# ── CIS Cisco ASA Audit file members ────────────────────────────────────────
CIS_AUDIT_MEMBERS = {
    "L1": "portal_audits/Cisco/CIS_Cisco_ASA_9.x_Firewall_v1.1.0_L1.audit",
    "L2": "portal_audits/Cisco/CIS_Cisco_ASA_9.x_Firewall_v1.1.0_L2.audit",
}
CIS_BENCHMARK_NAME = "CIS Cisco ASA 9.x Firewall Benchmark v1.1.0"


# ── CIS Controls v8.1 descriptions ──────────────────────────────────────────
CIS_CTRL_DESC: dict[str, str] = {
    "3.10":  "Encrypt Sensitive Data in Transit",
    "3.11":  "Encrypt Sensitive Data at Rest",
    "4.1":   "Establish and Maintain a Secure Configuration Process",
    "4.2":   "Establish and Maintain a Secure Configuration Process for Network Infrastructure",
    "4.3":   "Configure Automatic Session Locking on Enterprise Assets",
    "4.4":   "Implement and Manage a Firewall on Servers",
    "4.6":   "Securely Manage Enterprise Assets and Software",
    "4.7":   "Manage Default Accounts on Enterprise Assets and Software",
    "4.8":   "Uninstall or Disable Unnecessary Services on Enterprise Assets and Software",
    "5.1":   "Establish and Maintain an Inventory of Accounts",
    "5.2":   "Use Unique Passwords",
    "5.3":   "Disable Dormant Accounts",
    "5.4":   "Restrict Administrator Privileges to Dedicated Administrator Accounts",
    "6.1":   "Establish an Access Granting Process",
    "6.2":   "Establish an Access Revoking Process",
    "6.7":   "Centralize Access Control",
    "8.1":   "Establish and Maintain an Audit Log Management Process",
    "8.2":   "Collect Audit Logs",
    "8.4":   "Standardize Time Synchronization",
    "8.5":   "Collect Detailed Audit Logs",
    "8.8":   "Collect Audit Logs on DNS Queries",
    "8.9":   "Centralize Audit Logs",
    "8.10":  "Retain Audit Logs",
    "11.3":  "Protect Recovery Data",
    "11.4":  "Establish and Maintain an Isolated Instance of Recovery Data",
    "12.2":  "Establish and Maintain a Secure Network Architecture",
    "12.3":  "Securely Manage Network Infrastructure",
    "12.5":  "Centralize Network Authentication, Authorization, and Auditing (AAA)",
    "12.6":  "Use of Secure Network Management and Communication Protocols",
    "12.7":  "Ensure Remote Devices Utilize a VPN and are Connecting to an Enterprise AAA Infrastructure",
    "13.3":  "Deploy a Network Intrusion Detection Solution",
    "13.4":  "Perform Traffic Filtering Between Network Segments",
    "13.5":  "Manage Access Control for Remote Assets",
    "13.8":  "Deploy a Network Intrusion Prevention Solution",
}

# ── PCI DSS v4.0.1 descriptions ─────────────────────────────────────────────
PCI_DSS_DESC: dict[str, str] = {
    "1.2.1":  "Configuration standards for NSC rulesets are defined, implemented, and maintained",
    "1.2.5":  "All allowed services, protocols, and ports are identified",
    "1.3.1":  "Inbound traffic to the CDE is restricted",
    "1.3.2":  "Outbound traffic from the CDE is restricted",
    "1.4.1":  "NSCs are implemented between trusted and untrusted networks",
    "2.2.1":  "Configuration standards are developed, implemented, and maintained",
    "2.2.2":  "Vendor default accounts are managed",
    "2.2.4":  "Only necessary services, protocols, and functions are enabled",
    "2.2.7":  "All non-console administrative access is encrypted",
    "3.3.2":  "SAD is not stored after authorization, even if encrypted",
    "3.5.1":  "PAN is rendered unreadable",
    "4.2.1":  "Strong cryptography safeguards PAN during transmission",
    "7.2.1":  "An access control model is defined",
    "7.2.2":  "Access is assigned to users based on job classification and function",
    "8.2.8":  "If idle for more than 15 minutes, the session re-authenticates",
    "8.3.4":  "Invalid authentication attempts are limited",
    "8.3.6":  "Passwords meet minimum complexity and length requirements",
    "10.2.1": "Audit logs are enabled and active",
    "10.2.2": "Audit logs record all individual user access",
    "10.3.3": "Audit logs are promptly backed up",
    "10.5.1": "Audit log history is retained",
    "10.6.1": "System clocks are synchronized",
    "11.4.1": "Intrusion-detection/prevention techniques are used",
}


# ── CIS Cisco ASA 9.x v1.1.0 — built-in catalog ────────────────────────────
CIS_CATALOG: dict[str, tuple[str, str]] = {
    # 1.1.x — Passwords
    "1.1.1":   ("L1", "Ensure 'Logon Password' is set"),
    "1.1.2":   ("L1", "Ensure 'Enable Password' is set"),
    "1.1.3":   ("L1", "Ensure 'Master Key Passphrase' is set"),
    "1.1.4":   ("L1", "Ensure 'Password Recovery' is disabled"),
    "1.1.5":   ("L1", "Ensure 'Password Policy' is enabled"),
    # 1.2.x — Device management
    "1.2.1":   ("L1", "Ensure 'Domain Name' is set"),
    "1.2.2":   ("L1", "Ensure 'Host Name' is set"),
    "1.2.3":   ("L1", "Ensure 'Failover' is enabled"),
    "1.2.4":   ("L1", "Ensure 'Unused Interfaces' is disable"),
    # 1.3.x — Image
    "1.3.1":   ("L1", "Ensure 'Image Integrity' is correct"),
    "1.3.2":   ("L1", "Ensure 'Image Authenticity' is correct"),
    # 1.4.x — AAA
    "1.4.1.1": ("L1", "Ensure 'aaa local authentication max failed attempts' is set to less than or equal to 3"),
    "1.4.1.2": ("L1", "Ensure 'Emergency' account is set"),
    "1.4.1.3": ("L1", "Ensure known default accounts do not exist"),
    "1.4.2.1": ("L2", "Ensure 'TACACS+/RADIUS' is configured correctly"),
    "1.4.3.1": ("L1", "Ensure 'aaa authentication enable console' is configured correctly"),
    "1.4.3.2": ("L1", "Ensure 'aaa authentication http console' is configured correctly"),
    "1.4.3.3": ("L1", "Ensure 'aaa authentication secure-http-client' is configured correctly"),
    "1.4.3.4": ("L1", "Ensure 'aaa authentication ssh console' is configured correctly"),
    "1.4.4.1": ("L1", "Ensure 'aaa command authorization' is configured correctly"),
    "1.4.4.2": ("L1", "Ensure 'aaa authorization exec' is configured correctly"),
    "1.4.5.1": ("L1", "Ensure 'aaa accounting command' is configured correctly"),
    "1.4.5.2": ("L1", "Ensure 'aaa accounting for SSH' is configured correctly"),
    "1.4.5.3": ("L1", "Ensure 'aaa accounting for EXEC mode' is configured correctly"),
    # 1.5.x — Banners
    "1.5.1":   ("L1", "Ensure 'ASDM banner' is set"),
    "1.5.2":   ("L1", "Ensure 'EXEC banner' is set"),
    "1.5.3":   ("L1", "Ensure 'LOGIN banner' is set"),
    "1.5.4":   ("L1", "Ensure 'MOTD banner' is set"),
    # 1.6.x — SSH
    "1.6.1":   ("L1", "Ensure 'SSH source restriction' is set to an authorized IP address"),
    "1.6.2":   ("L1", "Ensure 'SSH version 2' is enabled"),
    "1.6.3":   ("L2", "Ensure 'RSA key pair' is greater than or equal to 2048 bits"),
    "1.6.4":   ("L2", "Ensure 'SCP protocol' is set to Enable for files transfers"),
    "1.6.5":   ("L1", "Ensure 'Telnet' is disabled"),
    # 1.7.x — HTTP/TLS
    "1.7.1":   ("L2", "Ensure 'HTTP source restriction' is set to an authorized IP address"),
    "1.7.2":   ("L1", "Ensure 'TLS 1.2' is set for HTTPS access"),
    "1.7.3":   ("L1", "Ensure 'SSL AES 256 encryption' is set for HTTPS access"),
    # 1.8.x — Timeouts
    "1.8.1":   ("L1", "Ensure 'console session timeout' is less than or equal to '5' minutes"),
    "1.8.2":   ("L1", "Ensure 'SSH session timeout' is less than or equal to '5' minutes"),
    "1.8.3":   ("L1", "Ensure 'HTTP idle timeout' is less than or equal to '5' minutes"),
    # 1.9.x — NTP
    "1.9.1.1": ("L1", "Ensure 'NTP authentication' is enabled"),
    "1.9.1.2": ("L1", "Ensure 'NTP authentication key' is configured correctly"),
    "1.9.1.3": ("L1", "Ensure 'trusted NTP server' exists"),
    "1.9.2":   ("L1", "Ensure 'local timezone' is properly configured"),
    # 1.10.x — Logging
    "1.10.1":  ("L1", "Ensure 'logging' is enabled"),
    "1.10.2":  ("L1", "Ensure 'logging to monitor' is disabled"),
    "1.10.3":  ("L1", "Ensure 'syslog hosts' is configured correctly"),
    "1.10.4":  ("L1", "Ensure 'logging with the device ID' is configured correctly"),
    "1.10.5":  ("L1", "Ensure 'logging history severity level' is set to >= 5"),
    "1.10.6":  ("L1", "Ensure 'logging with timestamps' is enabled"),
    "1.10.7":  ("L1", "Ensure 'logging buffer size' is >= 524288 bytes"),
    "1.10.8":  ("L1", "Ensure 'logging buffered severity level' is >= 3"),
    "1.10.9":  ("L1", "Ensure 'logging trap severity level' is >= 5"),
    "1.10.10": ("L1", "Ensure email logging is configured for critical to emergency"),
    # 1.11.x — SNMP
    "1.11.1":  ("L1", "Ensure 'snmp-server group' is set to 'v3 priv'"),
    "1.11.2":  ("L1", "Ensure 'snmp-server user' is set to 'v3 auth SHA'"),
    "1.11.3":  ("L1", "Ensure 'snmp-server host' is set to 'version 3'"),
    "1.11.4":  ("L1", "Ensure 'SNMP traps' is enabled"),
    "1.11.5":  ("L1", "Ensure 'SNMP community string' is not the default string"),
    # 2.x — Routing & network services
    "2.1.1":   ("L2", "Ensure 'OSPF authentication' is enabled"),
    "2.1.2":   ("L2", "Ensure 'EIGRP authentication' is enabled"),
    "2.1.3":   ("L2", "Ensure 'BGP authentication' is enabled"),
    "2.2":     ("L2", "Ensure 'noproxyarp' is enabled for untrusted interfaces"),
    "2.3":     ("L2", "Ensure 'DNS Guard' is enabled"),
    "2.4":     ("L1", "Ensure DHCP services are disabled for untrusted interfaces"),
    "2.5":     ("L1", "Ensure ICMP is restricted for untrusted interfaces"),
    # 3.x — Firewall policies
    "3.1":     ("L1", "Ensure DNS services are configured correctly"),
    "3.2":     ("L1", "Ensure intrusion prevention is enabled for untrusted interfaces"),
    "3.3":     ("L1", "Ensure packet fragments are restricted for untrusted interfaces"),
    "3.4":     ("L1", "Ensure non-default application inspection is configured correctly"),
    "3.5":     ("L1", "Ensure DOS protection is enabled for untrusted interfaces"),
    "3.6":     ("L1", "Ensure 'threat-detection statistics' is set to 'tcp-intercept'"),
    "3.7":     ("L1", "Ensure 'ip verify' is set to 'reverse-path' for untrusted interfaces"),
    "3.8":     ("L1", "Ensure 'security-level' is set to '0' for Internet-facing interface"),
    "3.9":     ("L2", "Ensure Botnet protection is enabled for untrusted interfaces"),
    "3.10":    ("L2", "Ensure ActiveX filtering is enabled"),
    "3.11":    ("L2", "Ensure Java applet filtering is enabled"),
    "3.12":    ("L1", "Ensure explicit deny in access lists is configured correctly"),
    "3.13":    ("L2", "Ensure VPN traffic goes through the relevant ACL"),
}

NO_VULN = 0

SEVERITY_BY_CIS_ID: dict[str, str] = {
    "1.1.1": "HIGH", "1.1.2": "CRITICAL", "1.1.3": "HIGH", "1.1.4": "MEDIUM", "1.1.5": "MEDIUM",
    "1.2.1": "LOW", "1.2.2": "LOW", "1.2.3": "MEDIUM", "1.2.4": "MEDIUM",
    "1.3.1": "MEDIUM", "1.3.2": "MEDIUM",
    "1.4.1.1": "HIGH", "1.4.1.2": "MEDIUM", "1.4.1.3": "CRITICAL",
    "1.4.2.1": "MEDIUM",
    "1.4.3.1": "HIGH", "1.4.3.2": "MEDIUM", "1.4.3.3": "MEDIUM", "1.4.3.4": "HIGH",
    "1.4.4.1": "MEDIUM", "1.4.4.2": "MEDIUM",
    "1.4.5.1": "MEDIUM", "1.4.5.2": "MEDIUM", "1.4.5.3": "MEDIUM",
    "1.5.1": "LOW", "1.5.2": "LOW", "1.5.3": "LOW", "1.5.4": "LOW",
    "1.6.1": "HIGH", "1.6.2": "HIGH", "1.6.3": "HIGH", "1.6.4": "LOW", "1.6.5": "CRITICAL",
    "1.7.1": "MEDIUM", "1.7.2": "HIGH", "1.7.3": "MEDIUM",
    "1.8.1": "MEDIUM", "1.8.2": "MEDIUM", "1.8.3": "MEDIUM",
    "1.9.1.1": "MEDIUM", "1.9.1.2": "MEDIUM", "1.9.1.3": "MEDIUM", "1.9.2": "LOW",
    "1.10.1": "HIGH", "1.10.2": "LOW", "1.10.3": "HIGH", "1.10.4": "LOW",
    "1.10.5": "MEDIUM", "1.10.6": "MEDIUM", "1.10.7": "MEDIUM", "1.10.8": "MEDIUM",
    "1.10.9": "MEDIUM", "1.10.10": "LOW",
    "1.11.1": "HIGH", "1.11.2": "HIGH", "1.11.3": "MEDIUM", "1.11.4": "LOW", "1.11.5": "CRITICAL",
    "2.1.1": "MEDIUM", "2.1.2": "MEDIUM", "2.1.3": "MEDIUM",
    "2.2": "LOW", "2.3": "LOW", "2.4": "MEDIUM", "2.5": "MEDIUM",
    "3.1": "MEDIUM", "3.2": "MEDIUM", "3.3": "MEDIUM", "3.4": "MEDIUM",
    "3.5": "MEDIUM", "3.6": "MEDIUM", "3.7": "MEDIUM", "3.8": "HIGH",
    "3.9": "LOW", "3.10": "LOW", "3.11": "LOW", "3.12": "HIGH", "3.13": "MEDIUM",
}

VULN_BY_CIS_ID: dict[str, int] = {
    "1.1.1": 2, "1.1.2": 2, "1.1.3": 33, "1.1.4": 4, "1.1.5": 15,
    "1.2.1": 4, "1.2.2": 4, "1.2.3": 4, "1.2.4": 40,
    "1.3.1": NO_VULN, "1.3.2": NO_VULN,
    "1.4.1.1": 27, "1.4.1.2": 39, "1.4.1.3": 2,
    "1.4.2.1": 39,
    "1.4.3.1": 39, "1.4.3.2": 39, "1.4.3.3": 33, "1.4.3.4": 39,
    "1.4.4.1": 39, "1.4.4.2": 39,
    "1.4.5.1": 32, "1.4.5.2": 32, "1.4.5.3": 32,
    "1.5.1": 48, "1.5.2": 48, "1.5.3": 48, "1.5.4": 48,
    "1.6.1": 52, "1.6.2": 33, "1.6.3": 33, "1.6.4": 33, "1.6.5": 40,
    "1.7.1": 52, "1.7.2": 33, "1.7.3": 33,
    "1.8.1": 23, "1.8.2": 23, "1.8.3": 23,
    "1.9.1.1": 7, "1.9.1.2": 7, "1.9.1.3": 56, "1.9.2": 56,
    "1.10.1": 32, "1.10.2": 32, "1.10.3": 24, "1.10.4": 32,
    "1.10.5": 32, "1.10.6": 32, "1.10.7": 32, "1.10.8": 32,
    "1.10.9": 32, "1.10.10": 32,
    "1.11.1": 53, "1.11.2": 53, "1.11.3": 53, "1.11.4": 53, "1.11.5": 2,
    "2.1.1": 7, "2.1.2": 7, "2.1.3": 7,
    "2.2": 40, "2.3": 40, "2.4": 40, "2.5": 40,
    "3.1": 4, "3.2": 44, "3.3": 40, "3.4": 40,
    "3.5": 40, "3.6": 40, "3.7": 40, "3.8": 25,
    "3.9": 44, "3.10": 40, "3.11": 40, "3.12": 25, "3.13": 25,
}

CIS_V8_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["5.2"], "1.1.2": ["5.2"], "1.1.3": ["3.11", "11.3"], "1.1.4": ["11.3", "11.4"],
    "1.1.5": ["5.2", "6.1", "6.2", "6.7"],
    "1.2.1": ["4.1", "4.2"], "1.2.2": ["4.2"], "1.2.3": ["4.1", "4.2"], "1.2.4": ["4.2"],
    "1.3.1": ["12.2"], "1.3.2": ["4.2"],
    "1.4.1.1": ["6.1"], "1.4.1.2": ["5.1", "5.2"], "1.4.1.3": ["5.2", "5.3"],
    "1.4.2.1": ["4.2"],
    "1.4.3.1": ["4.2"], "1.4.3.2": ["4.2"], "1.4.3.3": ["4.2"], "1.4.3.4": ["4.2"],
    "1.4.4.1": ["4.1", "4.2"], "1.4.4.2": ["4.2"],
    "1.4.5.1": ["4.2", "4.7"], "1.4.5.2": ["4.2", "5.4"], "1.4.5.3": ["4.1", "4.2", "5.4"],
    "1.5.1": ["12.2"], "1.5.2": ["12.2"], "1.5.3": ["12.2"], "1.5.4": ["12.2"],
    "1.6.1": ["6.7", "13.5"], "1.6.2": ["12.7", "13.5"], "1.6.3": ["12.2"],
    "1.6.4": ["4.6"], "1.6.5": ["4.6"],
    "1.7.1": ["4.6"], "1.7.2": ["4.6"], "1.7.3": ["4.6"],
    "1.8.1": ["4.3"], "1.8.2": ["4.3"], "1.8.3": ["4.3"],
    "1.9.1.1": ["8.4", "12.6"], "1.9.1.2": ["8.4", "12.6"], "1.9.1.3": ["8.4"], "1.9.2": ["8.4"],
    "1.10.1": ["8.2"], "1.10.2": ["8.2"], "1.10.3": ["8.2", "8.8"],
    "1.10.4": ["8.2", "8.8"], "1.10.5": ["8.1"],
    "1.10.6": ["8.5"], "1.10.7": ["8.5"], "1.10.8": ["8.5"], "1.10.9": ["8.5"],
    "1.10.10": ["8.9", "8.10"],
    "1.11.1": ["12.2", "12.5"], "1.11.2": ["12.2"], "1.11.3": ["12.2"],
    "1.11.4": ["12.2"], "1.11.5": ["12.2"],
    "2.1.1": ["12.2", "12.5"], "2.1.2": ["12.2", "12.5"], "2.1.3": ["12.2", "12.5"],
    "2.2": ["12.2", "12.5"], "2.3": ["12.2", "12.5"],
    "2.4": ["12.2", "12.3"], "2.5": ["12.2", "12.3"],
    "3.1": ["12.2", "12.3"], "3.2": ["12.2", "13.3", "13.8"],
    "3.3": ["12.2", "12.3"], "3.4": ["4.6", "12.2"],
    "3.5": ["12.2"], "3.6": ["12.2"], "3.7": ["12.2"],
    "3.8": ["12.2", "12.3"], "3.9": ["12.2"], "3.10": ["12.2"],
    "3.11": ["12.2"], "3.12": ["4.4", "12.2"], "3.13": ["12.2"],
}

PCI_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["8.3.6"], "1.1.2": ["8.3.6"], "1.1.3": ["3.3.2", "3.5.1"],
    "1.1.4": ["3.3.2", "3.5.1"], "1.1.5": ["8.3.6"],
    "1.2.1": ["2.2.1"], "1.2.2": ["2.2.1"], "1.2.3": ["2.2.1"], "1.2.4": ["2.2.4"],
    "1.3.1": ["1.2.1", "1.4.1"], "1.3.2": ["2.2.1"],
    "1.4.1.1": ["8.3.4"], "1.4.1.2": ["8.2.1"], "1.4.1.3": ["2.2.2"],
    "1.4.2.1": ["8.2.1"],
    "1.4.3.1": ["8.2.1"], "1.4.3.2": ["8.2.1"], "1.4.3.3": ["2.2.7"], "1.4.3.4": ["8.2.1"],
    "1.4.4.1": ["7.2.1"], "1.4.4.2": ["7.2.1"],
    "1.4.5.1": ["10.2.2"], "1.4.5.2": ["7.2.1", "7.2.2"], "1.4.5.3": ["7.2.1", "7.2.2"],
    "1.5.1": ["1.2.1", "1.4.1"], "1.5.2": ["1.2.1", "1.4.1"],
    "1.5.3": ["1.2.1", "1.4.1"], "1.5.4": ["1.2.1", "1.4.1"],
    "1.6.1": ["1.2.1", "1.4.1"], "1.6.2": ["1.2.1", "1.4.1"],
    "1.6.3": ["1.2.1", "1.4.1"], "1.6.4": ["2.2.7"], "1.6.5": ["2.2.4"],
    "1.7.1": ["1.2.1"], "1.7.2": ["2.2.7", "4.2.1"], "1.7.3": ["4.2.1"],
    "1.8.1": ["8.2.8"], "1.8.2": ["8.2.8"], "1.8.3": ["8.2.8"],
    "1.9.1.1": ["10.6.1"], "1.9.1.2": ["10.6.1"], "1.9.1.3": ["10.6.1"], "1.9.2": ["10.6.1"],
    "1.10.1": ["10.2.1"], "1.10.2": ["10.2.1"], "1.10.3": ["10.3.3"],
    "1.10.4": ["10.2.1"], "1.10.5": ["10.2.1"],
    "1.10.6": ["10.2.2"], "1.10.7": ["10.2.2"], "1.10.8": ["10.2.2"],
    "1.10.9": ["10.2.2"], "1.10.10": ["10.5.1"],
    "1.11.1": ["1.2.1", "1.4.1"], "1.11.2": ["1.2.1", "1.4.1"],
    "1.11.3": ["1.2.1", "1.4.1"], "1.11.4": ["1.2.1", "1.4.1"],
    "1.11.5": ["1.2.1", "1.4.1"],
    "2.1.1": ["1.2.1", "1.4.1"], "2.1.2": ["1.2.1", "1.4.1"], "2.1.3": ["1.2.1", "1.4.1"],
    "2.2": ["1.2.1", "1.4.1"], "2.3": ["1.2.1", "1.4.1"],
    "2.4": ["1.2.1", "1.4.1"], "2.5": ["1.2.1", "1.4.1"],
    "3.1": ["1.2.1", "1.4.1"], "3.2": ["1.2.1", "1.4.1", "11.4.1"],
    "3.3": ["1.2.1", "1.4.1"], "3.4": ["1.2.1", "1.4.1"],
    "3.5": ["1.2.1", "1.4.1"], "3.6": ["1.2.1", "1.4.1"],
    "3.7": ["1.2.1", "1.4.1"], "3.8": ["1.2.1", "1.4.1"],
    "3.9": ["1.2.1", "1.4.1"], "3.10": ["1.2.1", "1.4.1"],
    "3.11": ["1.2.1", "1.4.1"], "3.12": ["1.2.1", "1.4.1"], "3.13": ["1.2.1", "1.4.1"],
}

SCF_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["IAC-14", "IAC-15"], "1.1.2": ["IAC-14", "IAC-15"],
    "1.1.3": ["CRY-04", "CRY-05"], "1.1.4": ["CFG-02"],
    "1.1.5": ["IAC-15.1", "IAC-15"],
    "1.2.1": ["AST-03"], "1.2.2": ["AST-03"], "1.2.3": ["CFG-02"], "1.2.4": ["CFG-03"],
    "1.3.1": ["CFG-02"], "1.3.2": ["CFG-02"],
    "1.4.1.1": ["CFG-04.1"], "1.4.1.2": ["IAC-03"], "1.4.1.3": ["IAC-14.4"],
    "1.4.2.1": ["IAC-03", "IAC-32"],
    "1.4.3.1": ["IAC-03"], "1.4.3.2": ["IAC-03"], "1.4.3.3": ["CRY-05"], "1.4.3.4": ["IAC-03"],
    "1.4.4.1": ["IAC-10"], "1.4.4.2": ["IAC-10"],
    "1.4.5.1": ["MON-04"], "1.4.5.2": ["MON-04"], "1.4.5.3": ["MON-04"],
    "1.5.1": ["SEA-28"], "1.5.2": ["SEA-28"], "1.5.3": ["SEA-28"], "1.5.4": ["SEA-28"],
    "1.6.1": ["NET-09", "NET-06.1"], "1.6.2": ["CRY-04", "CRY-05"],
    "1.6.3": ["CRY-04"], "1.6.4": ["CRY-05"], "1.6.5": ["CFG-03"],
    "1.7.1": ["NET-09"], "1.7.2": ["CRY-04", "CRY-05"], "1.7.3": ["CRY-04"],
    "1.8.1": ["CFG-04.5"], "1.8.2": ["CFG-04.5"], "1.8.3": ["CFG-04.5"],
    "1.9.1.1": ["MON-11.1", "CRY-06"], "1.9.1.2": ["MON-11.1", "CRY-06"],
    "1.9.1.3": ["MON-11.1", "SEA-30"], "1.9.2": ["MON-11.1"],
    "1.10.1": ["MON-04"], "1.10.2": ["MON-04"], "1.10.3": ["MON-05"],
    "1.10.4": ["MON-04"], "1.10.5": ["MON-04"],
    "1.10.6": ["MON-04"], "1.10.7": ["MON-04"], "1.10.8": ["MON-04"],
    "1.10.9": ["MON-04"], "1.10.10": ["MON-05"],
    "1.11.1": ["CFG-04.7", "CRY-05"], "1.11.2": ["CFG-04.7", "CRY-05"],
    "1.11.3": ["CFG-04.7"], "1.11.4": ["MON-04"], "1.11.5": ["IAC-14.4"],
    "2.1.1": ["CRY-06"], "2.1.2": ["CRY-06"], "2.1.3": ["CRY-06"],
    "2.2": ["NET-03.6"], "2.3": ["NET-03.6"],
    "2.4": ["CFG-03"], "2.5": ["NET-03.6"],
    "3.1": ["NET-03"], "3.2": ["THR-01"],
    "3.3": ["NET-04.1"], "3.4": ["NET-04.1"],
    "3.5": ["NET-04.1"], "3.6": ["NET-04.1"],
    "3.7": ["NET-04.1"], "3.8": ["NET-04.1"],
    "3.9": ["THR-01"], "3.10": ["NET-04.1"],
    "3.11": ["NET-04.1"], "3.12": ["NET-04.1", "IAC-30"], "3.13": ["NET-04.1"],
}

NATIVE_CHECKS: dict[str, tuple[int, list[str], list[str], list[str]]] = {
    "Weak SSL/TLS Configuration":    (33, ["3.10"],          ["4.2.1"],          ["CRY-04", "CRY-05"]),
    "ACL Permits Any Source":        (25, ["13.4"],          ["1.3.1"],          ["NET-04.1"]),
    "ACL Permits Any Destination":   (25, ["13.4"],          ["1.3.2"],          ["NET-04.1"]),
    "ACL Permits Any Source+Dest":   (59, ["13.4"],          ["1.3.1", "1.3.2"], ["NET-04.1", "IAC-30"]),
    "ACL Permits Insecure Protocol": (17, ["3.10", "4.8"],   ["2.2.4", "4.2.1"], ["CRY-05", "CFG-03"]),
}


def _cis_label(ids: list[str]) -> str:
    return " \u00b7 ".join(f"CIS {i}" for i in ids)


def _pci_label(ids: list[str]) -> str:
    return " \u00b7 ".join(f"PCI {i}" for i in ids)


def _scf_label(ids: list[str]) -> str:
    return " \u00b7 ".join(ids)


def _fmt_list(vals: list[str], limit: int = 0) -> str:
    if not vals:
        return ""
    if limit and len(vals) > limit:
        return ", ".join(vals[:limit]) + f", \u2026 (+{len(vals) - limit} more)"
    return ", ".join(vals)


# ── ASA running-config parser ───────────────────────────────────────────────
_ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>]')
_PAGER_RE = re.compile(r'--More--\s*(?:\x08+\s*\x08+)?|\r')

INSECURE_PORTS: dict[int, str] = {
    21: "FTP", 23: "Telnet", 69: "TFTP", 80: "HTTP",
    110: "POP3", 119: "NNTP", 143: "IMAP", 161: "SNMP",
    162: "SNMP-trap", 512: "rexec", 513: "rlogin", 514: "rsh",
}

DEFAULT_COMMUNITIES = {"public", "private", "community"}

LOG_LEVELS = {
    "emergencies": 0, "alerts": 1, "critical": 2, "errors": 3,
    "warnings": 4, "notifications": 5, "informational": 6, "debugging": 7,
    "0": 0, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7,
}


class ASAParser:
    def __init__(self, config_file: str):
        self.config_file = config_file
        self.source_label = os.path.basename(config_file)
        self.lines: list[tuple[int, str]] = []
        self.raw_lines: list[str] = []

        self.hostname = ""
        self.version_line = ""
        self.asa_version = ""
        self.system: dict[str, tuple[str, int]] = {}
        self.interfaces: list[dict] = []
        self.acls: list[dict] = []
        self.acl_entries: list[dict] = []
        self.ntp_servers: list[dict] = []
        self.snmp_groups: list[dict] = []
        self.snmp_users: list[dict] = []
        self.snmp_hosts: list[dict] = []
        self.snmp_communities: list[str] = []
        self.users: list[dict] = []
        self.aaa_config: dict[str, list[str]] = defaultdict(list)
        self.logging_hosts: list[str] = []

        self.issues: list[dict] = []
        self._seen: set[tuple[str, str]] = set()
        self.cis_results: dict[str, dict] = {}
        self.catalog: dict[str, dict] = {}
        self.cis_benchmark_name = ""
        self.audits_tar_path = ""

    def parse(self):
        self._load()
        self._parse_global()
        self._parse_interfaces()
        self._parse_acls()
        self._parse_ntp()
        self._parse_snmp()
        self._parse_users()
        self._parse_aaa()
        self._parse_logging()
        self._load_catalog()
        self._run_cis_checks()
        self._check_native()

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
        current: list[tuple[int, str]] = []
        in_section = False
        for ln, text in self.lines:
            if re.match(start_pattern, text):
                if current:
                    all_secs.append(current)
                current = [(ln, text)]
                in_section = True
            elif in_section:
                if text and not text[0].isspace() and text != "!":
                    all_secs.append(current)
                    current = []
                    in_section = False
                else:
                    current.append((ln, text))
        if current:
            all_secs.append(current)
        return all_secs

    def _parse_global(self):
        self.hostname, _ = self._val(r'^hostname\s+(\S+)')
        v, _ = self._val(r'^ASA Version\s+(.+)$')
        if not v:
            v, _ = self._val(r'^Cisco Adaptive Security Appliance Software Version\s+(.+)')
        self.asa_version = v or ""
        self.version_line = self.asa_version

        self.system["Hostname"] = (self.hostname or "(not set)", 0)
        self.system["ASA Version"] = (self.asa_version or "(unknown)", 0)

        v, ln = self._val(r'^domain-name\s+(\S+)')
        self.system["Domain Name"] = (v or "(not set)", ln)

        ok, ln, _ = self._has(r'^enable password\s+')
        self.system["Enable Password"] = ("configured" if ok else "NOT configured", ln)

        ok, ln, _ = self._has(r'^passwd\s+')
        self.system["Logon Password"] = ("configured" if ok else "NOT configured", ln)

        ok, ln, _ = self._has(r'^no service password-recovery')
        self.system["Password Recovery"] = ("disabled" if ok else "enabled (default)", ln)

        ok, ln, _ = self._has(r'^password-policy')
        self.system["Password Policy"] = ("configured" if ok else "not configured", ln)

        ok, ln, _ = self._has(r'^ssh version\s+2')
        self.system["SSH Version"] = ("2" if ok else "(not set or v1)", ln)

        ok, ln, _ = self._has(r'^banner login')
        self.system["Login Banner"] = ("configured" if ok else "NOT configured", ln)
        ok, ln, _ = self._has(r'^banner motd')
        self.system["MOTD Banner"] = ("configured" if ok else "NOT configured", ln)
        ok, ln, _ = self._has(r'^banner exec')
        self.system["Exec Banner"] = ("configured" if ok else "NOT configured", ln)
        ok, ln, _ = self._has(r'^banner asdm')
        self.system["ASDM Banner"] = ("configured" if ok else "NOT configured", ln)

        ok, ln, _ = self._has(r'^failover\s*$')
        no_fo, ln2, _ = self._has(r'^no failover')
        if no_fo:
            self.system["Failover"] = ("disabled", ln2)
        elif ok:
            self.system["Failover"] = ("enabled", ln)
        else:
            self.system["Failover"] = ("disabled (default)", 0)

        ok, ln, _ = self._has(r'^logging enable')
        self.system["Logging"] = ("enabled" if ok else "disabled", ln)

        v, ln = self._val(r'^clock timezone\s+(.+)')
        self.system["Timezone"] = (v or "(not set)", ln)

        ok, ln, _ = self._has(r'^ntp authenticate')
        self.system["NTP Authentication"] = ("enabled" if ok else "not configured", ln)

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
                "name": name, "nameif": "", "security_level": "",
                "ip_address": "", "subnet": "", "shutdown": False, "line": first_ln,
            }
            for _ln, text in sec[1:]:
                text = text.strip()
                m2 = re.match(r'^nameif\s+(\S+)', text)
                if m2:
                    intf["nameif"] = m2.group(1)
                m2 = re.match(r'^security-level\s+(\d+)', text)
                if m2:
                    intf["security_level"] = m2.group(1)
                m2 = re.match(r'^ip address\s+(\S+)\s+(\S+)', text)
                if m2:
                    intf["ip_address"] = m2.group(1)
                    intf["subnet"] = m2.group(2)
                if text == "shutdown":
                    intf["shutdown"] = True
            self.interfaces.append(intf)

    def _parse_acls(self):
        seen_names: set[str] = set()
        for ln, text, m in self._all(r'^access-list\s+(\S+)\s+(.+)$'):
            acl_name = m.group(1)
            rest = m.group(2)
            if acl_name not in seen_names:
                seen_names.add(acl_name)
                self.acls.append({"name": acl_name, "line": ln})
            self.acl_entries.append({
                "acl_name": acl_name, "entry": rest.strip(), "line": ln,
            })

    def _parse_ntp(self):
        for ln, text, m in self._all(r'^ntp server\s+(\S+)'):
            self.ntp_servers.append({"server": m.group(1), "line": ln})

    def _parse_snmp(self):
        for ln, text, m in self._all(r'^snmp-server group\s+(.+)$'):
            self.snmp_groups.append({"config": m.group(1).strip(), "line": ln})
        for ln, text, m in self._all(r'^snmp-server user\s+(.+)$'):
            self.snmp_users.append({"config": m.group(1).strip(), "line": ln})
        for ln, text, m in self._all(r'^snmp-server host\s+(.+)$'):
            self.snmp_hosts.append({"config": m.group(1).strip(), "line": ln})
        for ln, text, m in self._all(r'^snmp-server community\s+(\S+)'):
            self.snmp_communities.append(m.group(1))

    def _parse_users(self):
        for ln, text, m in self._all(r'^username\s+(\S+)\s+(.+)$'):
            self.users.append({
                "name": m.group(1), "config": m.group(2).strip(), "line": ln,
            })

    def _parse_aaa(self):
        for ln, text, _ in self._all(r'^aaa authentication\s+(.+)$'):
            self.aaa_config["authentication"].append(text.strip())
        for ln, text, _ in self._all(r'^aaa authorization\s+(.+)$'):
            self.aaa_config["authorization"].append(text.strip())
        for ln, text, _ in self._all(r'^aaa accounting\s+(.+)$'):
            self.aaa_config["accounting"].append(text.strip())

    def _parse_logging(self):
        for ln, text, m in self._all(r'^logging host\s+\S+\s+(\S+)'):
            self.logging_hosts.append(m.group(1))
        for ln, text, m in self._all(r'^logging host\s+(\d+\.\d+\.\d+\.\d+)'):
            if m.group(1) not in self.logging_hosts:
                self.logging_hosts.append(m.group(1))

    def _load_catalog(self):
        tar_path = _find_audits_tar()
        if not tar_path:
            print("[!] audits.tar.gz not found — using built-in CIS titles only.")
            return
        self.audits_tar_path = tar_path
        self.cis_benchmark_name = CIS_BENCHMARK_NAME
        with tarfile.open(tar_path, "r:*") as tf:
            for level, member in CIS_AUDIT_MEMBERS.items():
                try:
                    f = tf.extractfile(member)
                except KeyError:
                    f = None
                if f is None:
                    print(f"[!] {member} not found inside {tar_path}")
                    continue
                items = _parse_asa_audit(f.read().decode("utf-8", errors="replace"), level)
                for cid, it in items.items():
                    self.catalog.setdefault(cid, it)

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
        solution = cat.get("solution") or "See the CIS Cisco ASA Benchmark for remediation steps."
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
                        f"{title}: configured \u2014 confirm the value is correct. " + info,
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

    # ══════════════════════════════════════════════════════════════════════════
    # Individual CIS Benchmark checks
    # ══════════════════════════════════════════════════════════════════════════

    # 1.1.x — Passwords
    def _cis_1_1_1(self):
        ok, ln, _ = self._has(r'^passwd\s+')
        if ok:
            return {"status": "PASS", "evidence": "Logon password is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No logon password configured"}

    def _cis_1_1_2(self):
        ok, ln, _ = self._has(r'^enable password\s+')
        if ok:
            return {"status": "PASS", "evidence": "Enable password is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No enable password configured"}

    def _cis_1_1_3(self):
        ok, ln, _ = self._has(r'^key config-key password-encrypt')
        if not ok:
            ok, ln, _ = self._has(r'^master-key')
        if ok:
            return {"status": "PASS", "evidence": "Master key passphrase is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No master key passphrase configured"}

    def _cis_1_1_4(self):
        ok, ln, _ = self._has(r'^no service password-recovery')
        if ok:
            return {"status": "PASS", "evidence": "Password recovery is disabled", "line": ln}
        return {"status": "FAIL", "evidence": "Password recovery is not disabled"}

    def _cis_1_1_5(self):
        ok, ln, _ = self._has(r'^password-policy')
        if ok:
            return {"status": "PASS", "evidence": "Password policy is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No password policy configured"}

    # 1.2.x — Device management
    def _cis_1_2_1(self):
        ok, ln, _ = self._has(r'^domain-name\s+')
        if ok:
            return {"status": "PASS", "evidence": f"Domain name: {self.system['Domain Name'][0]}", "line": ln}
        return {"status": "FAIL", "evidence": "No domain-name configured"}

    def _cis_1_2_2(self):
        ok, ln, _ = self._has(r'^hostname\s+')
        if ok:
            return {"status": "PASS", "evidence": f"Hostname: {self.hostname}", "line": ln}
        return {"status": "FAIL", "evidence": "No hostname configured"}

    def _cis_1_2_3(self):
        no_fo, ln, _ = self._has(r'^no failover')
        if no_fo:
            return {"status": "FAIL", "evidence": "Failover is explicitly disabled", "line": ln}
        ok, ln, _ = self._has(r'^failover\s*$')
        if ok:
            return {"status": "PASS", "evidence": "Failover is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "Failover is not configured"}

    def _cis_1_2_4(self):
        items = []
        for intf in self.interfaces:
            if not intf["nameif"] and not intf["shutdown"]:
                items.append((f"interface {intf['name']}", "No nameif and not shutdown", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All unused interfaces are shut down"}

    # 1.3.x — Image
    def _cis_1_3_1(self):
        return {"status": "MANUAL", "evidence": "Image integrity must be verified manually (verify /md5)"}

    def _cis_1_3_2(self):
        return {"status": "MANUAL", "evidence": "Image authenticity must be verified manually"}

    # 1.4.x — AAA
    def _cis_1_4_1_1(self):
        v, ln = self._val(r'^aaa local authentication attempts max-fail\s+(\d+)')
        if v:
            if int(v) <= 3:
                return {"status": "PASS", "evidence": f"Max failed attempts: {v}", "line": ln}
            return {"status": "FAIL", "evidence": f"Max failed attempts {v} > 3", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa local authentication max-fail configured"}

    def _cis_1_4_1_2(self):
        for u in self.users:
            if "privilege 15" in u["config"].lower():
                return {"status": "PASS", "evidence": f"Emergency admin account: {u['name']}", "line": u["line"]}
        return {"status": "FAIL", "evidence": "No local privilege 15 emergency account found"}

    def _cis_1_4_1_3(self):
        defaults = {"pix", "cisco", "admin"}
        items = []
        for u in self.users:
            if u["name"].lower() in defaults:
                items.append((f"username {u['name']}", "Default account exists", u["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "No known default accounts found"}

    def _cis_1_4_2_1(self):
        ok_t, ln_t, _ = self._has(r'^aaa-server\s+\S+\s+protocol\s+tacacs\+', re.IGNORECASE)
        ok_r, ln_r, _ = self._has(r'^aaa-server\s+\S+\s+protocol\s+radius', re.IGNORECASE)
        if ok_t or ok_r:
            ln = ln_t or ln_r
            return {"status": "PASS", "evidence": "TACACS+/RADIUS server group configured", "line": ln}
        return {"status": "FAIL", "evidence": "No TACACS+/RADIUS server group configured"}

    def _cis_1_4_3_1(self):
        ok, ln, _ = self._has(r'^aaa authentication enable console\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication enable console configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authentication enable console configured"}

    def _cis_1_4_3_2(self):
        ok, ln, _ = self._has(r'^aaa authentication http console\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication http console configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authentication http console configured"}

    def _cis_1_4_3_3(self):
        ok, ln, _ = self._has(r'^aaa authentication secure-http-client')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication secure-http-client configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authentication secure-http-client configured"}

    def _cis_1_4_3_4(self):
        ok, ln, _ = self._has(r'^aaa authentication ssh console\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa authentication ssh console configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authentication ssh console configured"}

    def _cis_1_4_4_1(self):
        ok, ln, _ = self._has(r'^aaa authorization command\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa authorization command configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authorization command configured"}

    def _cis_1_4_4_2(self):
        ok, ln, _ = self._has(r'^aaa authorization exec\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa authorization exec configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa authorization exec configured"}

    def _cis_1_4_5_1(self):
        ok, ln, _ = self._has(r'^aaa accounting command\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting command configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa accounting command configured"}

    def _cis_1_4_5_2(self):
        ok, ln, _ = self._has(r'^aaa accounting ssh\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting ssh configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa accounting ssh configured"}

    def _cis_1_4_5_3(self):
        ok, ln, _ = self._has(r'^aaa accounting (exec|serial|enable)\s+')
        if ok:
            return {"status": "PASS", "evidence": "aaa accounting exec configured", "line": ln}
        return {"status": "FAIL", "evidence": "No aaa accounting exec configured"}

    # 1.5.x — Banners
    def _cis_1_5_1(self):
        ok, ln, _ = self._has(r'^banner asdm\s+')
        if ok:
            return {"status": "PASS", "evidence": "ASDM banner is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No ASDM banner configured"}

    def _cis_1_5_2(self):
        ok, ln, _ = self._has(r'^banner exec\s+')
        if ok:
            return {"status": "PASS", "evidence": "EXEC banner is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No EXEC banner configured"}

    def _cis_1_5_3(self):
        ok, ln, _ = self._has(r'^banner login\s+')
        if ok:
            return {"status": "PASS", "evidence": "Login banner is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No login banner configured"}

    def _cis_1_5_4(self):
        ok, ln, _ = self._has(r'^banner motd\s+')
        if ok:
            return {"status": "PASS", "evidence": "MOTD banner is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No MOTD banner configured"}

    # 1.6.x — SSH
    def _cis_1_6_1(self):
        matches = self._all(r'^ssh\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)\s+(\S+)')
        if matches:
            return {"status": "PASS", "evidence": f"{len(matches)} SSH source restriction(s) configured",
                    "line": matches[0][0]}
        return {"status": "FAIL", "evidence": "No SSH source restriction configured"}

    def _cis_1_6_2(self):
        ok, ln, _ = self._has(r'^ssh version\s+2')
        if ok:
            return {"status": "PASS", "evidence": "SSH version 2 is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "SSH version 2 is not configured"}

    def _cis_1_6_3(self):
        v, ln = self._val(r'^crypto key generate rsa.*modulus\s+(\d+)')
        if not v:
            v, ln = self._val(r'^ssh key-exchange group\s+(\S+)')
            if v:
                return {"status": "VERIFY", "evidence": f"SSH key-exchange group: {v}", "line": ln}
        if v:
            if int(v) >= 2048:
                return {"status": "PASS", "evidence": f"RSA key modulus: {v} bits", "line": ln}
            return {"status": "FAIL", "evidence": f"RSA key modulus {v} < 2048 bits", "line": ln}
        return {"status": "MANUAL", "evidence": "RSA key modulus cannot be determined from running-config"}

    def _cis_1_6_4(self):
        ok, ln, _ = self._has(r'^ssh scopy enable')
        if ok:
            return {"status": "PASS", "evidence": "SCP is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "SCP is not enabled"}

    def _cis_1_6_5(self):
        matches = self._all(r'^telnet\s+')
        no_telnet = True
        for ln, text, _ in matches:
            if not re.match(r'^telnet timeout\s+', text):
                no_telnet = False
                break
        if no_telnet:
            return {"status": "PASS", "evidence": "No telnet access configured"}
        items = [(text, "Telnet access configured", ln) for ln, text, _ in matches
                 if not re.match(r'^telnet timeout\s+', text)]
        return {"status": "FAIL", "items": items}

    # 1.7.x — HTTP/TLS
    def _cis_1_7_1(self):
        matches = self._all(r'^http\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)\s+(\S+)')
        if matches:
            return {"status": "PASS", "evidence": f"{len(matches)} HTTP source restriction(s)",
                    "line": matches[0][0]}
        return {"status": "FAIL", "evidence": "No HTTP source restriction configured"}

    def _cis_1_7_2(self):
        ok, ln, txt = self._has(r'^ssl server-version\s+tlsv1\.2')
        if ok:
            return {"status": "PASS", "evidence": "TLS 1.2 is configured", "line": ln}
        ok, ln, txt = self._has(r'^ssl server-version\s+')
        if ok:
            return {"status": "FAIL", "evidence": f"SSL/TLS version not 1.2: {txt.strip()}", "line": ln}
        return {"status": "FAIL", "evidence": "No ssl server-version configured (default may allow older TLS)"}

    def _cis_1_7_3(self):
        ok, ln, txt = self._has(r'^ssl cipher\s+')
        if ok:
            if "aes256" in txt.lower() or "aes-256" in txt.lower():
                return {"status": "PASS", "evidence": "AES-256 cipher configured for SSL", "line": ln}
            return {"status": "FAIL", "evidence": f"SSL cipher does not include AES-256: {txt.strip()}", "line": ln}
        return {"status": "FAIL", "evidence": "No SSL cipher configuration found"}

    # 1.8.x — Timeouts
    def _cis_1_8_1(self):
        v, ln = self._val(r'^console timeout\s+(\d+)')
        if v:
            if int(v) <= 5:
                return {"status": "PASS", "evidence": f"Console timeout: {v} minutes", "line": ln}
            return {"status": "FAIL", "evidence": f"Console timeout {v} > 5 minutes", "line": ln}
        return {"status": "FAIL", "evidence": "No console timeout configured"}

    def _cis_1_8_2(self):
        v, ln = self._val(r'^ssh timeout\s+(\d+)')
        if v:
            if int(v) <= 5:
                return {"status": "PASS", "evidence": f"SSH timeout: {v} minutes", "line": ln}
            return {"status": "FAIL", "evidence": f"SSH timeout {v} > 5 minutes", "line": ln}
        return {"status": "FAIL", "evidence": "No SSH timeout configured"}

    def _cis_1_8_3(self):
        v, ln = self._val(r'^http idle-timeout\s+(\d+)')
        if not v:
            v, ln = self._val(r'^http server idle-timeout\s+(\d+)')
        if v:
            if int(v) <= 5:
                return {"status": "PASS", "evidence": f"HTTP idle timeout: {v} minutes", "line": ln}
            return {"status": "FAIL", "evidence": f"HTTP idle timeout {v} > 5 minutes", "line": ln}
        return {"status": "FAIL", "evidence": "No HTTP idle timeout configured"}

    # 1.9.x — NTP
    def _cis_1_9_1_1(self):
        ok, ln, _ = self._has(r'^ntp authenticate\b')
        if ok:
            return {"status": "PASS", "evidence": "NTP authentication is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "NTP authentication is not enabled"}

    def _cis_1_9_1_2(self):
        ok, ln, _ = self._has(r'^ntp authentication-key\s+')
        if ok:
            return {"status": "PASS", "evidence": "NTP authentication key is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No NTP authentication key configured"}

    def _cis_1_9_1_3(self):
        if self.ntp_servers:
            return {"status": "PASS", "evidence": f"{len(self.ntp_servers)} NTP server(s) configured",
                    "line": self.ntp_servers[0]["line"]}
        return {"status": "FAIL", "evidence": "No NTP servers configured"}

    def _cis_1_9_2(self):
        v, ln = self._val(r'^clock timezone\s+(.+)')
        if v:
            return {"status": "PASS", "evidence": f"Timezone: {v}", "line": ln}
        return {"status": "FAIL", "evidence": "No timezone configured"}

    # 1.10.x — Logging
    def _cis_1_10_1(self):
        ok, ln, _ = self._has(r'^logging enable')
        if ok:
            return {"status": "PASS", "evidence": "Logging is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "Logging is not enabled"}

    def _cis_1_10_2(self):
        ok, ln, txt = self._has(r'^logging monitor\s+')
        no_mon, ln2, _ = self._has(r'^no logging monitor')
        if no_mon:
            return {"status": "PASS", "evidence": "Logging to monitor is disabled", "line": ln2}
        if ok:
            return {"status": "FAIL", "evidence": f"Logging to monitor is enabled: {txt.strip()}", "line": ln}
        return {"status": "PASS", "evidence": "Logging to monitor is not configured (disabled by default)"}

    def _cis_1_10_3(self):
        if self.logging_hosts:
            return {"status": "PASS", "evidence": f"{len(self.logging_hosts)} syslog host(s) configured"}
        return {"status": "FAIL", "evidence": "No syslog hosts configured"}

    def _cis_1_10_4(self):
        ok, ln, _ = self._has(r'^logging device-id\s+')
        if ok:
            return {"status": "PASS", "evidence": "Logging device-id is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No logging device-id configured"}

    def _cis_1_10_5(self):
        v, ln = self._val(r'^logging history\s+(\S+)')
        if v:
            level = LOG_LEVELS.get(v.lower(), -1)
            if level == -1:
                return {"status": "VERIFY", "evidence": f"Logging history: {v}", "line": ln}
            if level <= 5:
                return {"status": "PASS", "evidence": f"Logging history level: {v} ({level})", "line": ln}
            return {"status": "FAIL", "evidence": f"Logging history level {v} ({level}) > 5", "line": ln}
        return {"status": "FAIL", "evidence": "No logging history configured"}

    def _cis_1_10_6(self):
        ok, ln, _ = self._has(r'^logging timestamp')
        if ok:
            return {"status": "PASS", "evidence": "Logging timestamps enabled", "line": ln}
        return {"status": "FAIL", "evidence": "Logging timestamps not enabled"}

    def _cis_1_10_7(self):
        v, ln = self._val(r'^logging buffer-size\s+(\d+)')
        if v:
            if int(v) >= 524288:
                return {"status": "PASS", "evidence": f"Logging buffer size: {v} bytes", "line": ln}
            return {"status": "FAIL", "evidence": f"Logging buffer size {v} < 524288 bytes", "line": ln}
        return {"status": "FAIL", "evidence": "No logging buffer-size configured"}

    def _cis_1_10_8(self):
        v, ln = self._val(r'^logging buffered\s+(\S+)')
        if v:
            level = LOG_LEVELS.get(v.lower(), -1)
            if level == -1:
                try:
                    level = int(v)
                except ValueError:
                    return {"status": "VERIFY", "evidence": f"Logging buffered: {v}", "line": ln}
            if level <= 3:
                return {"status": "PASS", "evidence": f"Logging buffered severity: {v} ({level})", "line": ln}
            return {"status": "FAIL", "evidence": f"Logging buffered severity {v} ({level}) > 3", "line": ln}
        return {"status": "FAIL", "evidence": "No logging buffered configured"}

    def _cis_1_10_9(self):
        v, ln = self._val(r'^logging trap\s+(\S+)')
        if v:
            level = LOG_LEVELS.get(v.lower(), -1)
            if level == -1:
                try:
                    level = int(v)
                except ValueError:
                    return {"status": "VERIFY", "evidence": f"Logging trap: {v}", "line": ln}
            if level <= 5:
                return {"status": "PASS", "evidence": f"Logging trap severity: {v} ({level})", "line": ln}
            return {"status": "FAIL", "evidence": f"Logging trap severity {v} ({level}) > 5", "line": ln}
        return {"status": "FAIL", "evidence": "No logging trap configured"}

    def _cis_1_10_10(self):
        ok, ln, _ = self._has(r'^logging mail\s+')
        if ok:
            return {"status": "PASS", "evidence": "Email logging is configured", "line": ln}
        return {"status": "FAIL", "evidence": "No email logging configured"}

    # 1.11.x — SNMP
    def _cis_1_11_1(self):
        items = []
        if not self.snmp_groups:
            return {"status": "FAIL", "evidence": "No snmp-server group configured"}
        for g in self.snmp_groups:
            if "v3" not in g["config"].lower() or "priv" not in g["config"].lower():
                items.append((f"snmp-server group {g['config']}", "Not v3 priv", g["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMP groups use v3 priv"}

    def _cis_1_11_2(self):
        if not self.snmp_users:
            return {"status": "FAIL", "evidence": "No snmp-server user configured"}
        items = []
        for u in self.snmp_users:
            cfg = u["config"].lower()
            if "v3" not in cfg or ("auth sha" not in cfg and "auth sha256" not in cfg and "auth sha512" not in cfg):
                items.append((f"snmp-server user {u['config'][:60]}", "Not v3 auth SHA", u["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMP users use v3 auth SHA"}

    def _cis_1_11_3(self):
        if not self.snmp_hosts:
            return {"status": "FAIL", "evidence": "No snmp-server host configured"}
        items = []
        for h in self.snmp_hosts:
            if "version 3" not in h["config"].lower():
                items.append((f"snmp-server host {h['config'][:60]}", "Not version 3", h["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMP hosts use version 3"}

    def _cis_1_11_4(self):
        ok, ln, _ = self._has(r'^snmp-server enable traps')
        if ok:
            return {"status": "PASS", "evidence": "SNMP traps are enabled", "line": ln}
        return {"status": "FAIL", "evidence": "SNMP traps are not enabled"}

    def _cis_1_11_5(self):
        items = []
        for comm in self.snmp_communities:
            if comm.lower() in DEFAULT_COMMUNITIES:
                items.append((f"snmp-server community {comm}", "Default community string"))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "No default SNMP community strings found"}

    # 2.x — Routing & network services
    def _cis_2_1_1(self):
        ok, ln, _ = self._has(r'^router ospf\s+')
        if not ok:
            return {"status": "NA", "evidence": "OSPF is not configured"}
        auth_ok, ln2, _ = self._has(r'^\s+area\s+\S+\s+authentication')
        if auth_ok:
            return {"status": "PASS", "evidence": "OSPF authentication is configured", "line": ln2}
        return {"status": "FAIL", "evidence": "OSPF is configured but authentication is not set", "line": ln}

    def _cis_2_1_2(self):
        ok, ln, _ = self._has(r'^router eigrp\s+')
        if not ok:
            return {"status": "NA", "evidence": "EIGRP is not configured"}
        return {"status": "MANUAL", "evidence": "EIGRP configured — verify authentication is set", "line": ln}

    def _cis_2_1_3(self):
        ok, ln, _ = self._has(r'^router bgp\s+')
        if not ok:
            return {"status": "NA", "evidence": "BGP is not configured"}
        auth_ok, ln2, _ = self._has(r'^\s+neighbor\s+\S+\s+password\s+')
        if auth_ok:
            return {"status": "PASS", "evidence": "BGP neighbor password is configured", "line": ln2}
        return {"status": "FAIL", "evidence": "BGP is configured but no neighbor passwords set", "line": ln}

    def _cis_2_2(self):
        items = []
        for intf in self.interfaces:
            if intf["nameif"] and not intf["shutdown"]:
                npa_ok = False
                for ln, text, _ in self._all(rf'^sysopt noproxyarp\s+{re.escape(intf["nameif"])}'):
                    npa_ok = True
                    break
                if not npa_ok:
                    items.append((f"interface {intf['nameif']}", "noproxyarp not set", intf["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "noproxyarp set on all active interfaces"}

    def _cis_2_3(self):
        no_dns, ln, _ = self._has(r'^no dns-guard')
        if no_dns:
            return {"status": "FAIL", "evidence": "DNS Guard is explicitly disabled", "line": ln}
        return {"status": "PASS", "evidence": "DNS Guard is enabled (default)"}

    def _cis_2_4(self):
        ok, ln, _ = self._has(r'^dhcpd enable\s+')
        if ok:
            return {"status": "VERIFY", "evidence": "DHCP is enabled — verify not on untrusted interfaces", "line": ln}
        return {"status": "PASS", "evidence": "DHCP services not enabled"}

    def _cis_2_5(self):
        matches = self._all(r'^icmp\s+(permit|deny)\s+')
        if matches:
            return {"status": "VERIFY",
                    "evidence": f"{len(matches)} ICMP rule(s) — verify untrusted interfaces are restricted",
                    "line": matches[0][0]}
        return {"status": "FAIL", "evidence": "No ICMP restrictions configured"}

    # 3.x — Firewall policies
    def _cis_3_1(self):
        ok, ln, _ = self._has(r'^dns domain-lookup\s+')
        ok2, ln2, _ = self._has(r'^dns server-group\s+')
        if ok or ok2:
            return {"status": "PASS", "evidence": "DNS services configured", "line": ok and ln or ln2}
        return {"status": "MANUAL", "evidence": "DNS configuration should be reviewed manually"}

    def _cis_3_2(self):
        ok, ln, _ = self._has(r'^\s*ips\s+')
        ok2, ln2, _ = self._has(r'^ip audit\s+')
        if ok or ok2:
            return {"status": "PASS", "evidence": "IPS/audit is configured", "line": ok and ln or ln2}
        return {"status": "FAIL", "evidence": "No intrusion prevention configured"}

    def _cis_3_3(self):
        ok, ln, _ = self._has(r'^fragment\s+')
        if ok:
            return {"status": "PASS", "evidence": "Fragment settings configured", "line": ln}
        return {"status": "FAIL", "evidence": "No fragment restriction configured"}

    def _cis_3_4(self):
        matches = self._all(r'^\s*inspect\s+')
        if matches:
            return {"status": "PASS", "evidence": f"{len(matches)} inspect rule(s) configured",
                    "line": matches[0][0]}
        return {"status": "FAIL", "evidence": "No application inspection rules configured"}

    def _cis_3_5(self):
        ok, ln, _ = self._has(r'^threat-detection basic-threat')
        if ok:
            return {"status": "PASS", "evidence": "Basic threat detection is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "No threat-detection basic-threat configured"}

    def _cis_3_6(self):
        ok, ln, _ = self._has(r'^threat-detection statistics tcp-intercept')
        if ok:
            return {"status": "PASS", "evidence": "threat-detection statistics tcp-intercept is configured",
                    "line": ln}
        return {"status": "FAIL", "evidence": "No threat-detection statistics tcp-intercept configured"}

    def _cis_3_7(self):
        matches = self._all(r'^ip verify reverse-path interface\s+')
        if matches:
            return {"status": "PASS", "evidence": f"ip verify reverse-path on {len(matches)} interface(s)",
                    "line": matches[0][0]}
        return {"status": "FAIL", "evidence": "No ip verify reverse-path configured"}

    def _cis_3_8(self):
        for intf in self.interfaces:
            if intf["security_level"] == "0" and intf["nameif"]:
                return {"status": "PASS",
                        "evidence": f"Interface {intf['nameif']} has security-level 0",
                        "line": intf["line"]}
        return {"status": "FAIL", "evidence": "No interface with security-level 0 found"}

    def _cis_3_9(self):
        ok, ln, _ = self._has(r'^dynamic-filter enable')
        if ok:
            return {"status": "PASS", "evidence": "Botnet/dynamic filter is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "No dynamic-filter (botnet) protection configured"}

    def _cis_3_10(self):
        ok, ln, _ = self._has(r'^filter activex\s+')
        if ok:
            return {"status": "PASS", "evidence": "ActiveX filtering is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "No ActiveX filtering configured"}

    def _cis_3_11(self):
        ok, ln, _ = self._has(r'^filter java\s+')
        if ok:
            return {"status": "PASS", "evidence": "Java applet filtering is enabled", "line": ln}
        return {"status": "FAIL", "evidence": "No Java applet filtering configured"}

    def _cis_3_12(self):
        for entry in self.acl_entries:
            if re.search(r'\bdeny\s+ip\s+any\s+any\b', entry["entry"], re.IGNORECASE):
                return {"status": "PASS", "evidence": "Explicit deny found in ACLs", "line": entry["line"]}
        return {"status": "FAIL", "evidence": "No explicit deny ip any any found in access lists"}

    def _cis_3_13(self):
        ok, ln, _ = self._has(r'^sysopt connection permit-vpn')
        if ok:
            return {"status": "VERIFY",
                    "evidence": "sysopt connection permit-vpn — VPN traffic bypasses ACLs",
                    "line": ln}
        return {"status": "PASS", "evidence": "VPN traffic goes through ACLs (default)"}

    # ── Native checks ───────────────────────────────────────────────────────
    def _check_native(self):
        for entry in self.acl_entries:
            e = entry["entry"]
            ln = entry["line"]
            if re.search(r'\bpermit\s+ip\s+any\s+any\b', e, re.IGNORECASE):
                self._issue("CRITICAL", "ACL Permits Any Source+Dest", "",
                            f"ACL {entry['acl_name']} line {ln}",
                            "Access-list permits all IP traffic (any source, any destination).",
                            "Replace with specific source and destination addresses.",
                            details=e, line=ln)
            elif re.search(r'\bpermit\s+\S+\s+any\s+', e, re.IGNORECASE) and "any any" not in e.lower():
                self._issue("HIGH", "ACL Permits Any Source", "",
                            f"ACL {entry['acl_name']} line {ln}",
                            "Access-list permits traffic from any source.",
                            "Replace 'any' source with specific addresses.",
                            details=e, line=ln)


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

    def __init__(self, parser: ASAParser, output_file: str):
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

    def _sorted_issues(self):
        return sorted(self.p.issues, key=lambda x: self.SEV_ORDER.get(x["severity"], 9))

    # ── Summary ──────────────────────────────────────────────────────────────
    def _sheet_summary(self):
        ws = self.wb.create_sheet("Summary", 0)
        ws.sheet_view.showGridLines = False

        ws.merge_cells("A1:F1")
        c = ws["A1"]
        c.value = "Cisco ASA \u2014 Configuration Security Report"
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
        kv("ASA Version", p.asa_version or "(unknown)")
        kv("CIS Benchmark", p.cis_benchmark_name or "(audit files not loaded)")
        kv("Interfaces", len(p.interfaces))
        kv("ACLs", len(p.acls))
        kv("ACL entries", len(p.acl_entries))
        kv("Local users", len(p.users))
        kv("NTP servers", len(p.ntp_servers))
        kv("SNMP groups", len(p.snmp_groups))
        kv("SNMP users", len(p.snmp_users))
        kv("Syslog hosts", len(p.logging_hosts))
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

    # ── System ──────────────────────────────────────────────────────────────
    def _sheet_system(self):
        ws = self.wb.create_sheet("System Configuration")
        ws.sheet_view.showGridLines = False
        self._hdr(ws, ["Setting", "Value", "Config Line"])
        ws.freeze_panes = "A2"
        for idx, (key, (val, ln)) in enumerate(self.p.system.items(), 1):
            row = idx + 1
            ws.cell(row=row, column=1, value=key).font = _font(bold=True)
            ws.cell(row=row, column=2, value=val).font = _font()
            ws.cell(row=row, column=3, value=str(ln) if ln else "").font = _font(color=C["info"], size=9)
            for col in range(1, 4):
                ws.cell(row=row, column=col).border = THIN
                ws.cell(row=row, column=col).alignment = _align()
                if row % 2 == 0:
                    ws.cell(row=row, column=col).fill = _fill(C["alt_row"])
        self._set_widths(ws, [32, 48, 12])

    # ── CIS Status ──────────────────────────────────────────────────────────
    def _sheet_cis_status(self):
        ws = self.wb.create_sheet("CIS Benchmark")
        ws.sheet_view.showGridLines = False
        self._title(ws, "CIS Cisco ASA 9.x Benchmark v1.1.0",
                    "Status of each CIS check evaluated against this configuration", C["hdr_bg"])
        headers = ["CIS ID", "Level", "Title", "Status", "Severity", "Evidence"]
        self._hdr(ws, headers, row=4)
        ws.freeze_panes = "A5"
        row = 5
        for cid in sorted(self.p.cis_results, key=_id_key):
            r = self.p.cis_results[cid]
            fg, bg = self.STATUS_COLORS.get(r["status"], (C["info"], C["info_l"]))
            vals = [cid, r["level"], r["title"], r["status"], r.get("severity", ""), r["evidence"][:200]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 4:
                    c.fill = _fill(bg); c.font = _font(bold=True, color=fg)
                    c.alignment = _align("center")
                elif col == 5 and val:
                    sfg, sbg = self.SEV_COLORS.get(val, (C["info"], C["info_l"]))
                    c.fill = _fill(sbg); c.font = _font(bold=True, color=sfg)
                    c.alignment = _align("center")
                else:
                    c.font = _font(); c.alignment = _align()
                    if row % 2 == 0:
                        c.fill = _fill(C["alt_row"])
            ws.row_dimensions[row].height = 28
            row += 1
        self._set_widths(ws, [12, 6, 55, 10, 10, 65])

    # ── Interfaces ──────────────────────────────────────────────────────────
    def _sheet_interfaces(self):
        ws = self.wb.create_sheet("Interfaces")
        ws.sheet_view.showGridLines = False
        headers = ["Interface", "Nameif", "Security Level", "IP Address", "Subnet", "Status", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, intf in enumerate(self.p.interfaces, 1):
            row = idx + 1
            status = "shutdown" if intf["shutdown"] else "active"
            vals = [intf["name"], intf["nameif"], intf["security_level"],
                    intf["ip_address"], intf["subnet"], status, intf["line"]]
            rb = self._row_fill(row, intf["shutdown"])
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(); c.alignment = _align()
                if rb:
                    c.fill = _fill(rb)
        self._set_widths(ws, [24, 16, 14, 18, 18, 10, 8])

    # ── ACLs ────────────────────────────────────────────────────────────────
    def _sheet_acls(self):
        ws = self.wb.create_sheet("ACLs")
        ws.sheet_view.showGridLines = False
        headers = ["ACL Name", "Entry", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, entry in enumerate(self.p.acl_entries, 1):
            row = idx + 1
            vals = [entry["acl_name"], entry["entry"], entry["line"]]
            rb = self._row_fill(row)
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(); c.alignment = _align()
                if rb:
                    c.fill = _fill(rb)
        self._set_widths(ws, [24, 80, 8])

    # ── Issues ──────────────────────────────────────────────────────────────
    def _sheet_issues(self):
        ws = self.wb.create_sheet("Security Findings")
        ws.sheet_view.showGridLines = False
        headers = ["#", "Severity", "CIS ID", "Category", "Rule / Object", "Line",
                   "Description", "Recommendation", "Details",
                   "CIS Controls v8", "PCI DSS v4.0", "SCF",
                   "Vuln ID", "Vuln Description", "Validated"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        vulns = self._vulns
        for idx, iss in enumerate(self._sorted_issues(), 1):
            row = idx + 1
            vuln_id = iss.get("vuln_id") or ""
            vuln_desc = vulns.get(vuln_id, "") if isinstance(vuln_id, int) else ""
            vals = [idx, iss["severity"], iss.get("item_id", ""), iss["category"],
                    iss["rule_name"], iss.get("line", ""),
                    iss["description"], iss["recommendation"], iss.get("details", ""),
                    iss.get("cis_controls", ""), iss.get("pci_dss", ""), iss.get("scf", ""),
                    vuln_id, vuln_desc, iss.get("validated", "")]
            fg, bg = self.SEV_COLORS.get(iss["severity"], (C["info"], C["info_l"]))
            rb = self._row_fill(row)
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN
                if col == 2:
                    c.fill = _fill(bg); c.font = _font(bold=True, color=fg)
                    c.alignment = _align("center")
                elif col in (7, 8, 9):
                    c.font = _font(); c.alignment = _align(wrap=True)
                    if rb:
                        c.fill = _fill(rb)
                else:
                    c.font = _font(); c.alignment = _align("center")
                    if rb:
                        c.fill = _fill(rb)
            ws.row_dimensions[row].height = 48
        self._set_widths(ws, [5, 10, 10, 30, 30, 8, 55, 55, 40, 28, 28, 28, 8, 40, 5])

    # ── Export ──────────────────────────────────────────────────────────────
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
            vals = [hostname, iss.get("line", ""), "tcp", 0, output_text]
            rb = self._row_fill(row)
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("left" if col == 5 else "center", wrap=(col == 5))
                if rb:
                    c.fill = _fill(rb)
            ws.row_dimensions[row].height = 60
        self._set_widths(ws, [24, 10, 10, 8, 80])

    # ── Framework mapping sheets ────────────────────────────────────────────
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

    # ── Save ────────────────────────────────────────────────────────────────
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


# ── Batch mode & CLI ────────────────────────────────────────────────────────
_BATCH_SKIP_EXT = {".xlsx", ".xls", ".pyc", ".zip", ".tar", ".gz", ".py", ".json", ".csv", ".pdf"}


def _looks_like_asa_config(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(200_000)
    except OSError:
        return False
    has_asa = bool(re.search(r'(?m)^ASA Version\s+\d', sample))
    has_nameif = bool(re.search(r'(?m)^\s*nameif\s+\S+', sample))
    has_seclevel = bool(re.search(r'(?m)^\s*security-level\s+\d+', sample))
    return has_asa or (has_nameif and has_seclevel)


def _run_one(config_file: str, output_path: str) -> ASAParser | None:
    print(f"[*] Parsing: {config_file}")
    try:
        parser = ASAParser(config_file)
        parser.parse()
    except SystemExit as exc:
        print(f"[!] Skipped {config_file}: {exc}")
        return None

    sev_counts: dict[str, int] = defaultdict(int)
    for iss in parser.issues:
        sev_counts[iss["severity"]] += 1

    print(f"[+] Loaded {len(parser.lines)} line(s) from {parser.source_label} "
          f"(ASA {parser.asa_version or '?'})")
    print(f"      Interfaces: {len(parser.interfaces)}   ACLs: {len(parser.acls)}   "
          f"ACL entries: {len(parser.acl_entries)}")
    print(f"      Users: {len(parser.users)}   NTP: {len(parser.ntp_servers)}   "
          f"SNMP groups: {len(parser.snmp_groups)}")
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
            if _looks_like_asa_config(path):
                configs.append(path)
    if not configs:
        sys.exit(f"No Cisco ASA configuration files found under {directory}")
    print(f"[*] Found {len(configs)} ASA config file(s) under {directory}")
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
        description="Cisco ASA 9.x Config Analyzer \u2014 CIS Benchmark, CIS Controls v8.1, "
                    "PCI DSS v4.0.1, SCF \u2014 outputs Excel report(s)")
    ap.add_argument("config", help="Cisco ASA running-config file, or a directory (batch mode).")
    ap.add_argument("-o", "--output", default=None, help="Output Excel file.")
    ap.add_argument("--output-dir", default=None, help="Batch mode: directory for reports.")
    ap.add_argument("--recursive", action="store_true", help="Batch mode: scan subdirectories.")
    args = ap.parse_args()

    if os.path.isdir(args.config):
        _run_batch(args.config, args.output_dir, args.recursive)
        return
    output_path = args.output or f"{os.path.splitext(os.path.basename(args.config))[0]}_analysis.xlsx"
    if _run_one(args.config, output_path) is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
