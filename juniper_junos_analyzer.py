#!/usr/bin/env python3
"""
Juniper JunOS (SRX/EX/MX) Configuration Analyzer
Parses a JunOS configuration (hierarchical curly-brace OR flat set-style),
checks it against the CIS Juniper OS Benchmark v2.1.0 and the repo's own
vendor-neutral checks (vulns.txt), maps every finding to CIS Controls
v8.1, PCI DSS v4.0.1, SCF 2026.3, and exports findings + config
inventory to Excel.

Usage:
    python juniper_junos_analyzer.py config.txt
    python juniper_junos_analyzer.py config.txt -o audit.xlsx
    python juniper_junos_analyzer.py ./configs/                 # batch mode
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


def _parse_junos_audit(content: str, level: str) -> dict[str, dict]:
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


# ── CIS Juniper OS Audit file members ─────────────────────────────────────
CIS_AUDIT_MEMBERS = {
    "L1": "portal_audits/JUNOS/CIS_Juniper_OS_v2.1.0_L1.audit",
    "L2": "portal_audits/JUNOS/CIS_Juniper_OS_v2.1.0_L2.audit",
}
CIS_BENCHMARK_NAME = "CIS Juniper OS Benchmark v2.1.0"


# ── CIS Controls v8.1 descriptions ──────────────────────────────────────────
CIS_CTRL_DESC: dict[str, str] = {
    "2.2":   "Ensure Authorized Software is Currently Installed",
    "4":     "Secure Configuration of Enterprise Assets and Software",
    "4.2":   "Establish and Maintain a Secure Configuration Process for Network Infrastructure",
    "4.4":   "Implement and Manage a Firewall on Servers",
    "4.6":   "Securely Manage Enterprise Assets and Software",
    "4.7":   "Manage Default Accounts on Enterprise Assets and Software",
    "6.1":   "Establish an Access Granting Process",
    "6.2":   "Establish an Access Revoking Process",
    "6.3":   "Require MFA for Externally-Exposed Applications",
    "6.5":   "Require MFA for Administrative Access",
    "9":     "Email and Web Browser Protections",
    "9.1":   "Ensure Use of Only Fully Supported Browsers and Email Clients",
    "9.2":   "Use DNS Filtering Services",
    "9.4":   "Restrict Unnecessary or Unauthorized Browser and Email Client Extensions",
    "10.1":  "Deploy and Maintain Anti-Malware Software",
    "10.4":  "Configure Automatic Anti-Malware Signature Updates",
    "11":    "Data Recovery",
    "11.2":  "Perform Automated Backups",
    "11.4":  "Establish and Maintain an Isolated Instance of Recovery Data",
    "11.5":  "Test Data Recovery",
    "11.7":  "Conduct Post-Incident Reviews",
    "12":    "Network Infrastructure Management",
    "12.2":  "Establish and Maintain a Secure Network Architecture",
    "12.3":  "Securely Manage Network Infrastructure",
    "12.4":  "Establish and Maintain Architecture Diagram(s)",
    "14.4":  "Encrypt All Sensitive Data in Transit",
    "14.6":  "Protect Information Through Access Control Lists",
    "16":    "Application Software Security",
    "16.2":  "Establish and Maintain a Process to Accept and Address Software Vulnerabilities",
    "16.3":  "Perform Root Cause Analysis on Security Vulnerabilities",
    "16.4":  "Establish and Manage an Inventory of Third-Party Software Components",
    "16.5":  "Use Up-to-Date and Trusted Third-Party Software Components",
    "16.11": "Use Standard Hardening Configuration Templates for Databases",
}

# ── PCI DSS v4.0.1 descriptions ─────────────────────────────────────────────
PCI_DSS_DESC: dict[str, str] = {
    "1.2.1":  "Configuration standards for NSC rulesets are defined, implemented, and maintained",
    "1.2.5":  "All allowed services, protocols, and ports are identified",
    "1.3.1":  "Inbound traffic to the CDE is restricted",
    "1.4.1":  "NSCs are implemented between trusted and untrusted networks",
    "1.4.2":  "Inbound traffic from untrusted networks to trusted networks is restricted",
    "1.4.3":  "Anti-spoofing measures are implemented",
    "1.5.1":  "Security controls are implemented on any computing device that connects to both untrusted and trusted networks",
    "2.2.1":  "Configuration standards are developed, implemented, and maintained",
    "2.2.4":  "Only necessary services, protocols, and functions are enabled",
    "2.2.7":  "All non-console administrative access is encrypted",
    "4.2.1":  "Strong cryptography safeguards PAN during transmission",
    "6.3":    "Security vulnerabilities are identified and addressed",
    "6.3.3":  "All system components are protected from known vulnerabilities",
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
}


# ── CIS Juniper OS v2.1.0 — built-in catalog ──────────────────────────────
CIS_CATALOG: dict[str, tuple[str, str]] = {
    # 1.x — Software / Device management
    "1.1": ("L1", "Ensure Device is running Current Junos Software"),
    "1.2": ("L1", "Ensure End of Life JUNOS Devices are not used"),
    # 2.x — Protect RE / firewall filter
    "2.1": ("L1", "Ensure Protect RE Firewall Filter is set for inbound traffic to the Routing Engine"),
    "2.2": ("L2", "Ensure Protect RE Firewall Filter includes explicit terms for all Management Services"),
    "2.3": ("L2", "Ensure Protect RE Firewall filter includes Rate-Limiting for Management Services"),
    "2.4": ("L2", "Ensure Protect RE Firewall Filter includes explicit terms for all Protocols"),
    "2.5": ("L2", "Ensure firewall filters contain explicit deny and log term"),
    "2.6": ("L2", "Ensure firewall filters contain explicit deny and log term"),
    "2.7": ("L2", "Ensure internal sources are blocked on external networks"),
    # 3.x — Interfaces
    "3.1.1": ("L1", "Ensure Caller ID is set"),
    "3.1.2": ("L1", "Ensure access profile is set to use CHAP"),
    "3.1.3": ("L2", "Forbid Dial in Access"),
    "3.2.1": ("L2", "Ensure VRRP authentication-key is set"),
    "3.2.2": ("L2", "Ensure authentication-type is set to MD5"),
    "3.3": ("L1", "Ensure unused interfaces are set to disable"),
    "3.4": ("L1", "Ensure interface description is set"),
    "3.5": ("L2", "Ensure proxy-arp is disabled"),
    "3.6": ("L1", "Ensure ICMP Redirects are set to disabled (on all untrusted IPv4 networks)"),
    "3.7": ("L1", "Ensure ICMP Redirects are set to disabled (on all untrusted IPv6 networks)"),
    "3.8": ("L2", "Ensure Loopback interface address is set"),
    "3.9": ("L1", "Ensure only one loopback address is set"),
    "3.10": ("L2", "Ensure inbound firewall filter is set for Loopback interface"),
    # 4.x — Routing protocols
    "4.1.1": ("L1", "Ensure peer authentication is set to MD5"),
    "4.1.2": ("L2", "Ensure peer authentication is set to IPSEC SA"),
    "4.1.3": ("L1", "Ensure EBGP peers are set to use GTSM"),
    "4.1.5": ("L1", "Ensure Ingress Filtering is set for EBGP peers"),
    "4.1.6": ("L2", "Ensure RPKI is set for Origin Validation of EBGP peers"),
    "4.2.1": ("L1", "Ensure IS-IS neighbor authentication is set to MD5"),
    "4.2.2": ("L2", "Ensure IS-IS neighbor authentication is set to SHA1"),
    "4.2.3": ("L1", "Ensure authentication check is not suppressed"),
    "4.2.4": ("L1", "Ensure loose authentication check is not configured"),
    "4.2.5": ("L1", "Ensure IS-IS Hello authentication check is not suppressed"),
    "4.2.6": ("L1", "Ensure PSNP authentication check is not set to suppressed"),
    "4.2.7": ("L1", "Ensure CSNP authentication check is not set to suppressed"),
    "4.3.1": ("L1", "Ensure OSPF authentication is set to MD5"),
    "4.3.2": ("L2", "Ensure OSPF authentication is set to IPSEC SA with SHA"),
    "4.4.1": ("L1", "Ensure OSPFv3 authentication is set to IPSEC SA - md5"),
    "4.5.1": ("L1", "Ensure RIP authentication is set to MD5"),
    "4.5.2": ("L1", "Ensure RIP is set to check for zero values in reserved fields"),
    "4.6.1": ("L2", "Ensure BFD Authentication is Set"),
    "4.6.2": ("L2", "Ensure BFD Authentication is Not Set to Loose-Check"),
    "4.7.1": ("L1", "Ensure MSDP authentication is set to MD5"),
    "4.7.2": ("L2", "Ensure MSDP authentication is set to AES-CMAC"),
    "4.8.1": ("L1", "Ensure PIM authentication is set to MD5"),
    "4.9.1": ("L2", "Ensure Secure Neighbor Discovery is configured"),
    "4.10.1": ("L1", "Ensure ICMP Router Discovery is disabled"),
    "4.11.1": ("L1", "Ensure VRRP authentication is set to MD5"),
    "4.12.1": ("L2", "Ensure LLDP is Disabled if not Required"),
    "4.12.2": ("L2", "Ensure LLDP-MED is Disabled if not Required"),
    # 5.x — SNMP
    "5.1": ("L1", "Ensure Common SNMP Community Strings are NOT used"),
    "5.2": ("L1", "Ensure SNMPv1/2 are set to Read Only"),
    "5.3": ("L1", "Ensure a client list is set for SNMPv1/v2 communities"),
    "5.4": ("L1", "Ensure Default Restrict is set in all client lists"),
    "5.5": ("L2", "Ensure SNMP Write Access is not set"),
    "5.6": ("L2", "Ensure AES128 is set for all SNMPv3 users"),
    "5.7": ("L2", "Ensure SHA1 is set for SNMPv3 authentication"),
    "5.8": ("L1", "Ensure interface restrictions are set for SNMP"),
    "5.9": ("L2", "Ensure SNMP is set to OOB management only"),
    # 6.x — Services / AAA / logging
    "6.1.1": ("L1", "Ensure Accounting Destination is configured"),
    "6.1.2": ("L1", "Ensure Accounting of Logins"),
    "6.1.3": ("L1", "Ensure Accounting of Configuration Changes"),
    "6.1.4": ("L2", "Recommend Accounting of Interactive Commands"),
    "6.2.1": ("L2", "Ensure Archive on Commit"),
    "6.2.2": ("L2", "Ensure at least one SCP Archive Site is configured"),
    "6.2.3": ("L1", "Ensure NO Plain Text Archive Sites are configured"),
    "6.3.1": ("L1", "Ensure external AAA is used"),
    "6.3.2": ("L1", "Ensure Local Accounts can ONLY be used during loss of external AAA"),
    "6.4.1": ("L1", "Ensure Authentication is configured for Diagnostic Ports"),
    "6.4.2": ("L1", "Ensure Diagnostic Port Authentication uses a complex password"),
    "6.5.1": ("L2", "Ensure ICMPv4 rate-limit is Set"),
    "6.5.2": ("L2", "Ensure ICMPv6 rate-limit is Set"),
    "6.5.3": ("L1", "Ensure ICMP Source-Quench is Set to Disabled"),
    "6.5.4": ("L1", "Ensure TCP SYN/FIN is Set to Drop"),
    "6.5.5": ("L1", "Ensure TCP RST is Set to Disabled"),
    "6.6.1.1": ("L1", "Ensure Max 3 Failed Login Attempts"),
    "6.6.1.2": ("L1", "Ensure Max Login Backoff Threshold of 2"),
    "6.6.1.3": ("L1", "Ensure Minimum Backoff Factor of 5"),
    "6.6.1.4": ("L1", "Ensure Minimum Session Time of at least 20 seconds"),
    "6.6.1.5": ("L1", "Ensure Lockout-period is set to at least 30 minutes"),
    "6.6.2": ("L1", "Ensure Login Class is set for all Users Accounts"),
    "6.6.3": ("L1", "Ensure Idle Timeout is set for all Login Classes"),
    "6.6.4": ("L1", "Ensure Custom Login Classes have Permissions Defined"),
    "6.6.5": ("L1", "Ensure all Custom Login Classes Forbid Shell Access"),
    "6.6.6": ("L1", "Ensure Predefined Login Classes are not used"),
    "6.6.7": ("L2", "Ensure Remote Login Class for Authorization through External AAA"),
    "6.6.8": ("L1", "Ensure login message is set"),
    "6.6.9": ("L1", "Ensure local passwords require multiple character sets"),
    "6.6.10": ("L1", "Ensure at least 4 set changes in local passwords"),
    "6.6.11": ("L1", "Ensure local passwords are at least 10 characters"),
    "6.6.12": ("L1", "Ensure SHA512 is used to hash local passwords"),
    "6.6.13": ("L1", "Ensure SSH Key Authentication is not set for User Logins"),
    "6.7.1": ("L1", "Ensure External NTP Servers are set"),
    "6.7.2": ("L2", "Ensure Multiple External NTP Servers are set"),
    "6.7.3": ("L2", "Ensure NTP Boot-Server is set"),
    "6.7.4": ("L1", "Ensure NTP uses version 4"),
    "6.7.5": ("L2", "Ensure Authentication Keys are used for all NTP Servers"),
    "6.7.6": ("L2", "Ensure Different Authentication Keys for each NTP Server"),
    "6.7.7": ("L2", "Ensure Strong Authentication Methods are used for NTP Authentication"),
    "6.8.1": ("L1", "Ensure External AAA Server is set"),
    "6.8.2": ("L1", "Ensure Share-Secret is set for External AAA Servers"),
    "6.8.3": ("L1", "Ensure a Different Shared Secret is Set for each External AAA Server"),
    "6.8.4": ("L1", "Ensure MS-CHAPv2 RADIUS Authentication"),
    "6.8.5": ("L1", "Ensure Source-Address is set for External AAA Servers"),
    "6.9.1": ("L1", "Ensure a complex Root Password is Set"),
    "6.9.2": ("L1", "Ensure Root Password is Unique"),
    "6.9.3": ("L1", "Ensure SSH Key Authentication is not set for Root Login"),
    "6.10.1.1": ("L1", "Ensure SSH Service is Configured if Remote CLI is Required"),
    "6.10.1.2": ("L1", "Ensure SSH is Restricted to Version 2"),
    "6.10.1.3": ("L1", "Ensure SSH Connection Limit is Set"),
    "6.10.1.4": ("L1", "Ensure SSH Rate Limit is Configured"),
    "6.10.1.5": ("L1", "Ensure Remote Root-Login is denied via SSH"),
    "6.10.1.6": ("L1", "Ensure Strong Ciphers are set for SSH"),
    "6.10.1.7": ("L2", "Ensure Only Suite B Ciphers are set for SSH"),
    "6.10.1.8": ("L1", "Ensure Strong MACs are set for SSH"),
    "6.10.1.9": ("L1", "Ensure Strong Key Exchange Methods are set for SSH"),
    "6.10.1.10": ("L2", "Ensure Only Suite B Key Exchange Methods are set for SSH"),
    "6.10.1.11": ("L1", "Ensure Strong Key Signing Algorithms are set for SSH"),
    "6.10.1.12": ("L2", "Ensure Only Suite B Based Key Signing Algorithms are set for SSH"),
    "6.10.1.13": ("L2", "Ensure SSH Key Authentication is Disabled"),
    "6.10.2.1": ("L1", "Ensure Web-Management is not Set to HTTP"),
    "6.10.2.2": ("L1", "Ensure Web-Management is Set to use HTTPS"),
    "6.10.2.3": ("L2", "Ensure Web-Management is Set to use PKI Certificate for HTTPS"),
    "6.10.2.4": ("L1", "Ensure Idle Timeout is Set for Web-Management"),
    "6.10.2.5": ("L1", "Ensure Session Limited is Set for Web-Management"),
    "6.10.2.6": ("L1", "Ensure Web-Management Interface Restriction is Set"),
    "6.10.2.7": ("L2", "Ensure Web-Management Interface Restriction is set to OOB Management"),
    "6.10.3.1": ("L1", "Ensure XNM-Clear-Text Service is Not Set"),
    "6.10.3.2": ("L2", "Ensure XNM-SSL Connection Limit is Set"),
    "6.10.3.3": ("L2", "Ensure XNM-SSL Rate Limit is Set"),
    "6.10.3.4": ("L1", "Ensure XNM-SSL SSLv3 Support is Not Set"),
    "6.10.4.1": ("L1", "Ensure NETCONF Rate Limit is Set"),
    "6.10.4.2": ("L1", "Ensure NETCONF Connection Limit is Set"),
    "6.10.5.1": ("L1", "Ensure REST is Not Set to HTTP"),
    "6.10.5.2": ("L1", "Ensure REST is Set to HTTPS"),
    "6.10.5.3": ("L2", "Ensure REST is Set to use PKI Certificate for HTTPS"),
    "6.10.5.4": ("L2", "Ensure REST HTTPS is Set to use Mutual Authentication"),
    "6.10.5.5": ("L1", "Ensure REST HTTPS Cipher List is Set"),
    "6.10.5.6": ("L2", "Ensure REST HTTPS Cipher List is Set to Suite B Only"),
    "6.10.5.7": ("L1", "Ensure REST API Explorer is Not Set"),
    "6.10.5.8": ("L1", "Ensure REST Allowed Sources is Set"),
    "6.10.5.9": ("L1", "Ensure REST Connection Limit is Set"),
    "6.10.5.10": ("L1", "Ensure REST Service Address is Set"),
    "6.10.5.11": ("L2", "Ensure REST Service Address is Set to OOB Management Only"),
    "6.10.6": ("L1", "Ensure Telnet is Not Set"),
    "6.10.7": ("L1", "Ensure Reverse Telnet is Not Set"),
    "6.10.8": ("L1", "Ensure FTP Service is Not Set"),
    "6.10.9": ("L1", "Ensure Finger Service is Not Set"),
    "6.10.10": ("L1", "Ensure Unused DHCP Service is Not Set"),
    "6.11.1": ("L1", "Ensure Auxiliary Port is Set to Disabled"),
    "6.11.2": ("L2", "Ensure Auxiliary Port is Set as Insecure If Used"),
    "6.11.3": ("L2", "Ensure Console Port is Set to Disabled"),
    "6.11.4": ("L2", "Ensure Console Port is Set as Insecure"),
    "6.11.5": ("L1", "Ensure Log-out-on-disconnect is Set for Console"),
    "6.12.1": ("L1", "Ensure External SYSLOG Host is Set with Any Facility and Informational"),
    "6.12.2": ("L2", "Ensure At Least 2 External SYSLOG Hosts are Set"),
    "6.12.3": ("L1", "Ensure Local Logging is Set for Firewall Events"),
    "6.12.4": ("L1", "Ensure Local Logging is Set for Authentication and Authorization Events"),
    "6.12.5": ("L1", "Ensure Local Logging is Set for Interactive-Commands"),
    "6.12.6": ("L1", "Ensure Local Logging is Set to Messages File"),
    "6.13": ("L1", "Ensure Autoinstallation is Set to Disabled"),
    "6.14": ("L2", "Ensure Configuration File Encryption is Set"),
    "6.15": ("L2", "Ensure Multicast Echo is Set to Disabled"),
    "6.16": ("L1", "Ensure Ping Record Route is Set to Disabled"),
    "6.17": ("L1", "Ensure Ping Timestamps are Set to Disabled"),
    "6.18": ("L2", "Ensure Time-Zone is Set to UTC"),
    "6.19": ("L1", "Ensure Hostname is Not Set to Device Make or Model"),
    "6.20": ("L2", "Ensure Default Address Selection is Set"),
    "6.21": ("L1", "Ensure ICMP Redirects are Disabled for IPv4"),
    "6.22": ("L1", "Ensure ICMP Redirects are Disabled for IPv6"),
    "6.23": ("L1", "Ensure Password is Set for PIC-Console-Authentication"),
}

NO_VULN = 0

SEVERITY_BY_CIS_ID: dict[str, str] = {
    "1.1": "MEDIUM", "1.2": "MEDIUM",
    "2.1": "HIGH", "2.2": "MEDIUM", "2.3": "LOW", "2.4": "MEDIUM", "2.5": "MEDIUM", "2.6": "MEDIUM", "2.7": "MEDIUM",
    "3.1.1": "LOW", "3.1.2": "LOW", "3.1.3": "MEDIUM",
    "3.2.1": "MEDIUM", "3.2.2": "MEDIUM",
    "3.3": "MEDIUM", "3.4": "LOW", "3.5": "LOW", "3.6": "MEDIUM", "3.7": "MEDIUM",
    "3.8": "LOW", "3.9": "LOW", "3.10": "MEDIUM",
    "4.1.1": "HIGH", "4.1.2": "HIGH", "4.1.3": "MEDIUM", "4.1.5": "MEDIUM", "4.1.6": "LOW",
    "4.2.1": "HIGH", "4.2.2": "HIGH", "4.2.3": "HIGH", "4.2.4": "HIGH",
    "4.2.5": "HIGH", "4.2.6": "HIGH", "4.2.7": "HIGH",
    "4.3.1": "HIGH", "4.3.2": "HIGH",
    "4.4.1": "HIGH",
    "4.5.1": "MEDIUM", "4.5.2": "LOW",
    "4.6.1": "MEDIUM", "4.6.2": "MEDIUM",
    "4.7.1": "MEDIUM", "4.7.2": "MEDIUM",
    "4.8.1": "MEDIUM",
    "4.9.1": "LOW",
    "4.10.1": "MEDIUM",
    "4.11.1": "MEDIUM",
    "4.12.1": "LOW", "4.12.2": "LOW",
    "5.1": "CRITICAL", "5.2": "HIGH", "5.3": "HIGH", "5.4": "HIGH",
    "5.5": "MEDIUM", "5.6": "MEDIUM", "5.7": "MEDIUM", "5.8": "MEDIUM", "5.9": "LOW",
    "6.1.1": "HIGH", "6.1.2": "MEDIUM", "6.1.3": "MEDIUM", "6.1.4": "LOW",
    "6.2.1": "LOW", "6.2.2": "LOW", "6.2.3": "MEDIUM",
    "6.3.1": "HIGH", "6.3.2": "MEDIUM",
    "6.4.1": "MEDIUM", "6.4.2": "MEDIUM",
    "6.5.1": "LOW", "6.5.2": "LOW", "6.5.3": "MEDIUM", "6.5.4": "MEDIUM", "6.5.5": "MEDIUM",
    "6.6.1.1": "HIGH", "6.6.1.2": "MEDIUM", "6.6.1.3": "MEDIUM", "6.6.1.4": "MEDIUM", "6.6.1.5": "MEDIUM",
    "6.6.2": "MEDIUM", "6.6.3": "MEDIUM", "6.6.4": "MEDIUM", "6.6.5": "MEDIUM", "6.6.6": "MEDIUM",
    "6.6.7": "LOW", "6.6.8": "LOW",
    "6.6.9": "MEDIUM", "6.6.10": "MEDIUM", "6.6.11": "MEDIUM", "6.6.12": "HIGH", "6.6.13": "LOW",
    "6.7.1": "HIGH", "6.7.2": "MEDIUM", "6.7.3": "LOW", "6.7.4": "MEDIUM",
    "6.7.5": "MEDIUM", "6.7.6": "LOW", "6.7.7": "MEDIUM",
    "6.8.1": "HIGH", "6.8.2": "HIGH", "6.8.3": "MEDIUM", "6.8.4": "MEDIUM", "6.8.5": "MEDIUM",
    "6.9.1": "CRITICAL", "6.9.2": "HIGH", "6.9.3": "HIGH",
    "6.10.1.1": "HIGH", "6.10.1.2": "HIGH", "6.10.1.3": "MEDIUM", "6.10.1.4": "MEDIUM",
    "6.10.1.5": "HIGH", "6.10.1.6": "HIGH", "6.10.1.7": "MEDIUM",
    "6.10.1.8": "HIGH", "6.10.1.9": "HIGH", "6.10.1.10": "MEDIUM",
    "6.10.1.11": "HIGH", "6.10.1.12": "MEDIUM", "6.10.1.13": "MEDIUM",
    "6.10.2.1": "HIGH", "6.10.2.2": "MEDIUM", "6.10.2.3": "MEDIUM",
    "6.10.2.4": "MEDIUM", "6.10.2.5": "MEDIUM", "6.10.2.6": "HIGH", "6.10.2.7": "MEDIUM",
    "6.10.3.1": "HIGH", "6.10.3.2": "MEDIUM", "6.10.3.3": "MEDIUM", "6.10.3.4": "HIGH",
    "6.10.4.1": "MEDIUM", "6.10.4.2": "MEDIUM",
    "6.10.5.1": "HIGH", "6.10.5.2": "MEDIUM", "6.10.5.3": "MEDIUM", "6.10.5.4": "MEDIUM",
    "6.10.5.5": "MEDIUM", "6.10.5.6": "MEDIUM", "6.10.5.7": "MEDIUM",
    "6.10.5.8": "MEDIUM", "6.10.5.9": "MEDIUM", "6.10.5.10": "MEDIUM", "6.10.5.11": "MEDIUM",
    "6.10.6": "CRITICAL", "6.10.7": "CRITICAL", "6.10.8": "HIGH", "6.10.9": "HIGH", "6.10.10": "MEDIUM",
    "6.11.1": "MEDIUM", "6.11.2": "LOW", "6.11.3": "LOW", "6.11.4": "LOW", "6.11.5": "MEDIUM",
    "6.12.1": "HIGH", "6.12.2": "MEDIUM", "6.12.3": "HIGH", "6.12.4": "HIGH", "6.12.5": "MEDIUM", "6.12.6": "MEDIUM",
    "6.13": "MEDIUM", "6.14": "MEDIUM", "6.15": "LOW", "6.16": "LOW", "6.17": "LOW",
    "6.18": "LOW", "6.19": "LOW", "6.20": "LOW", "6.21": "MEDIUM", "6.22": "MEDIUM", "6.23": "MEDIUM",
}

VULN_BY_CIS_ID: dict[str, int] = {
    "1.1": 11, "1.2": 11,
    "2.1": 25, "2.2": 25, "2.3": 25, "2.4": 25, "2.5": 25, "2.6": 25, "2.7": 25,
    "3.1.1": 40, "3.1.2": 7, "3.1.3": 40,
    "3.2.1": 7, "3.2.2": 7,
    "3.3": 40, "3.4": 4, "3.5": 40, "3.6": 40, "3.7": 40,
    "3.8": 4, "3.9": 4, "3.10": 25,
    "4.1.1": 7, "4.1.2": 7, "4.1.3": 7, "4.1.5": 25, "4.1.6": 7,
    "4.2.1": 7, "4.2.2": 7, "4.2.3": 7, "4.2.4": 7, "4.2.5": 7, "4.2.6": 7, "4.2.7": 7,
    "4.3.1": 7, "4.3.2": 7, "4.4.1": 7,
    "4.5.1": 7, "4.5.2": 7,
    "4.6.1": 7, "4.6.2": 7,
    "4.7.1": 7, "4.7.2": 7, "4.8.1": 7,
    "4.9.1": 7, "4.10.1": 40, "4.11.1": 7,
    "4.12.1": 40, "4.12.2": 40,
    "5.1": 2, "5.2": 53, "5.3": 53, "5.4": 53,
    "5.5": 53, "5.6": 53, "5.7": 53, "5.8": 53, "5.9": 53,
    "6.1.1": 32, "6.1.2": 32, "6.1.3": 32, "6.1.4": 32,
    "6.2.1": 4, "6.2.2": 4, "6.2.3": 33,
    "6.3.1": 39, "6.3.2": 39,
    "6.4.1": 39, "6.4.2": 15,
    "6.5.1": 40, "6.5.2": 40, "6.5.3": 40, "6.5.4": 40, "6.5.5": 40,
    "6.6.1.1": 27, "6.6.1.2": 27, "6.6.1.3": 27, "6.6.1.4": 27, "6.6.1.5": 27,
    "6.6.2": 39, "6.6.3": 23, "6.6.4": 39, "6.6.5": 39, "6.6.6": 39,
    "6.6.7": 39, "6.6.8": 48,
    "6.6.9": 15, "6.6.10": 15, "6.6.11": 15, "6.6.12": 33, "6.6.13": 39,
    "6.7.1": 56, "6.7.2": 56, "6.7.3": 56, "6.7.4": 56,
    "6.7.5": 7, "6.7.6": 7, "6.7.7": 7,
    "6.8.1": 39, "6.8.2": 33, "6.8.3": 33, "6.8.4": 33, "6.8.5": 39,
    "6.9.1": 2, "6.9.2": 2, "6.9.3": 39,
    "6.10.1.1": 33, "6.10.1.2": 33, "6.10.1.3": 4, "6.10.1.4": 4,
    "6.10.1.5": 39, "6.10.1.6": 33, "6.10.1.7": 33,
    "6.10.1.8": 33, "6.10.1.9": 33, "6.10.1.10": 33,
    "6.10.1.11": 33, "6.10.1.12": 33, "6.10.1.13": 39,
    "6.10.2.1": 33, "6.10.2.2": 33, "6.10.2.3": 33,
    "6.10.2.4": 23, "6.10.2.5": 4, "6.10.2.6": 52, "6.10.2.7": 52,
    "6.10.3.1": 33, "6.10.3.2": 4, "6.10.3.3": 4, "6.10.3.4": 33,
    "6.10.4.1": 4, "6.10.4.2": 4,
    "6.10.5.1": 33, "6.10.5.2": 33, "6.10.5.3": 33, "6.10.5.4": 33,
    "6.10.5.5": 33, "6.10.5.6": 33, "6.10.5.7": 40,
    "6.10.5.8": 52, "6.10.5.9": 4, "6.10.5.10": 52, "6.10.5.11": 52,
    "6.10.6": 40, "6.10.7": 40, "6.10.8": 40, "6.10.9": 40, "6.10.10": 40,
    "6.11.1": 40, "6.11.2": 4, "6.11.3": 40, "6.11.4": 4, "6.11.5": 23,
    "6.12.1": 24, "6.12.2": 24, "6.12.3": 32, "6.12.4": 32, "6.12.5": 32, "6.12.6": 32,
    "6.13": 40, "6.14": 33, "6.15": 40, "6.16": 40, "6.17": 40,
    "6.18": 56, "6.19": 4, "6.20": 4, "6.21": 40, "6.22": 40, "6.23": 15,
}

CIS_V8_BY_CIS_ID: dict[str, list[str]] = {
    "1.1": ["11.4"], "1.2": ["2.2"],
    "2.1": ["12.4"], "2.2": ["9", "9.4"], "2.3": ["9.4"], "2.4": ["9", "9.4"],
    "2.5": ["9.4"], "2.6": ["9.4"], "2.7": ["12.2", "12.3"],
    "3.1.1": ["11.7"], "3.1.2": ["11.7"], "3.1.3": ["9.2", "11.5"],
    "3.2.1": ["11"], "3.2.2": ["16.4"],
    "3.3": ["9.2"], "3.4": ["9", "11.2"], "3.5": ["12"], "3.6": ["12"], "3.7": ["12"],
    "3.8": ["11"], "3.9": ["11"], "3.10": ["9.1"],
    "4.1.1": ["16.4"], "4.1.2": ["16.4"], "4.1.3": ["11"], "4.1.5": ["12"], "4.1.6": ["12"],
    "4.2.1": ["16.4"], "4.2.2": ["16.4"], "4.2.3": ["16.4"], "4.2.4": ["16.4"],
    "4.2.5": ["16.4"], "4.2.6": ["16.4"], "4.2.7": ["16.4"],
    "4.3.1": ["16.4"], "4.3.2": ["16.4"], "4.4.1": ["16.4"],
    "4.5.1": ["16.4"], "4.5.2": ["11"],
    "4.6.1": ["11"], "4.6.2": ["11"],
    "4.7.1": ["16.4"], "4.7.2": ["16.4"], "4.8.1": ["16.4"],
    "4.9.1": ["16.4"], "4.10.1": ["9.2"], "4.11.1": ["16.4"],
    "4.12.1": ["9"], "4.12.2": ["9"],
    "5.1": ["11.7"], "5.2": ["4"], "5.3": ["4.6", "11.7"], "5.4": ["4.6"],
    "5.5": ["4", "14.4"], "5.6": ["14.4"], "5.7": ["16.4"], "5.8": ["11.7"], "5.9": ["11.7"],
    "6.1.1": ["6.2", "6.5"], "6.1.2": ["6.2", "6.3"], "6.1.3": ["6.2", "6.3"], "6.1.4": ["6.2", "6.3"],
    "6.2.1": ["10.4"], "6.2.2": ["10.1", "10.4"], "6.2.3": ["10.4"],
    "6.3.1": ["16"], "6.3.2": ["16", "16.2"],
    "6.4.1": ["4.2"], "6.4.2": ["4.2", "4.4"],
    "6.5.1": ["11"], "6.5.2": ["11"], "6.5.3": ["11"], "6.5.4": ["11"], "6.5.5": ["11"],
    "6.6.1.1": ["16"], "6.6.1.2": ["16"], "6.6.1.3": ["16"], "6.6.1.4": ["16"], "6.6.1.5": ["16"],
    "6.6.2": ["14.6", "16"], "6.6.3": ["16", "16.11"], "6.6.4": ["14.6", "16"], "6.6.5": ["4.7", "16"],
    "6.6.6": ["16"], "6.6.7": ["16.2"], "6.6.8": ["16"],
    "6.6.9": ["11"], "6.6.10": ["11"], "6.6.11": ["11"], "6.6.12": ["16.4"], "6.6.13": ["11.5"],
    "6.7.1": ["6.1"], "6.7.2": ["6.1"], "6.7.3": ["6.1"], "6.7.4": ["6.1"],
    "6.7.5": ["6.1", "16.4"], "6.7.6": ["6.1", "16.4"], "6.7.7": ["6.1"],
    "6.8.1": ["16.2", "16.5"], "6.8.2": ["16.2"], "6.8.3": ["16.2"],
    "6.8.4": ["16.2", "16.4"], "6.8.5": ["16.2", "16.5"],
    "6.9.1": ["4.4"], "6.9.2": ["4.4"], "6.9.3": ["4", "11.5", "16.2"],
    "6.10.1.1": ["11.5"], "6.10.1.2": ["11.5"], "6.10.1.3": ["11.5"], "6.10.1.4": ["11.5"],
    "6.10.1.5": ["4", "11.5"], "6.10.1.6": ["11.5"], "6.10.1.7": ["11.5"],
    "6.10.1.8": ["11.5"], "6.10.1.9": ["11.5"], "6.10.1.10": ["11.5"],
    "6.10.1.11": ["11.5"], "6.10.1.12": ["11.5"], "6.10.1.13": ["11.5", "16.2", "16.3"],
    "6.10.2.1": ["11.5"], "6.10.2.2": ["11.5"], "6.10.2.3": ["11.5"],
    "6.10.2.4": ["11.5"], "6.10.2.5": ["11.5"], "6.10.2.6": ["11.7"], "6.10.2.7": ["11.7"],
    "6.10.3.1": ["11.5"], "6.10.3.2": ["4.7", "11.5"], "6.10.3.3": ["4.7", "11.5"],
    "6.10.3.4": ["11.5"],
    "6.10.4.1": ["4.7", "11.5"], "6.10.4.2": ["4.7", "11.5"],
    "6.10.5.1": ["11.5"], "6.10.5.2": ["11.5"], "6.10.5.3": ["11.5"],
    "6.10.5.4": ["11.5"], "6.10.5.5": ["11.5"], "6.10.5.6": ["11.5"],
    "6.10.5.7": ["9.2"], "6.10.5.8": ["11"], "6.10.5.9": ["4.7"],
    "6.10.5.10": ["4.7", "11"], "6.10.5.11": ["4.7"],
    "6.10.6": ["9.2", "11.5"], "6.10.7": ["9.2", "11.5"],
    "6.10.8": ["9.2"], "6.10.9": ["9", "9.2"], "6.10.10": ["9.2"],
    "6.11.1": ["9.2"], "6.11.2": ["9.2", "11"], "6.11.3": ["9.2"], "6.11.4": ["4"], "6.11.5": ["4"],
    "6.12.1": ["6.5"], "6.12.2": ["6.5"], "6.12.3": ["6.2"], "6.12.4": ["6.2"],
    "6.12.5": ["6.2"], "6.12.6": ["6.2"],
    "6.13": ["9.2", "11"], "6.14": ["11"], "6.15": ["9.2"], "6.16": ["9.2"], "6.17": ["9.2"],
    "6.18": ["6.1"], "6.19": ["11"], "6.20": ["11"], "6.21": ["9.2"], "6.22": ["9.2"], "6.23": ["11"],
}

PCI_BY_CIS_ID: dict[str, list[str]] = {
    "1.1": ["6.3", "6.3.3"], "1.2": [],
    "2.1": ["1.2.1", "1.4.1"], "2.2": ["1.5.1", "2.2.4"], "2.3": ["1.5.1"],
    "2.4": ["1.5.1", "2.2.4"], "2.5": ["1.5.1"], "2.6": ["1.5.1"],
    "2.7": ["1.3.1", "1.4.2", "1.4.3"],
    "3.1.1": ["1.2.1", "1.4.1"], "3.1.2": ["1.2.1", "1.4.1"], "3.1.3": [],
    "3.2.1": [], "3.2.2": [],
    "3.3": ["2.2.4"], "3.4": ["2.2.4"], "3.5": ["1.2.1", "1.4.1"],
    "3.6": ["1.2.1", "1.4.1"], "3.7": ["1.2.1", "1.4.1"],
    "3.8": [], "3.9": [], "3.10": [],
    "4.1.1": [], "4.1.2": [], "4.1.3": [], "4.1.5": ["1.2.1", "1.4.1"], "4.1.6": ["1.2.1", "1.4.1"],
    "4.2.1": [], "4.2.2": [], "4.2.3": [], "4.2.4": [], "4.2.5": [], "4.2.6": [], "4.2.7": [],
    "4.3.1": [], "4.3.2": [], "4.4.1": [],
    "4.5.1": [], "4.5.2": [],
    "4.6.1": [], "4.6.2": [],
    "4.7.1": [], "4.7.2": [], "4.8.1": [],
    "4.9.1": [], "4.10.1": ["2.2.4"], "4.11.1": [],
    "4.12.1": ["2.2.4"], "4.12.2": ["2.2.4"],
    "5.1": ["1.2.1", "1.4.1"], "5.2": [], "5.3": ["1.2.1", "1.4.1"], "5.4": [],
    "5.5": ["2.2.7", "4.2.1"], "5.6": ["2.2.7", "4.2.1"], "5.7": [],
    "5.8": ["1.2.1", "1.4.1"], "5.9": ["1.2.1", "1.4.1"],
    "6.1.1": ["10.2.2", "10.3.3"], "6.1.2": ["10.2.2"], "6.1.3": ["10.2.2"], "6.1.4": ["10.2.2"],
    "6.2.1": [], "6.2.2": [], "6.2.3": [],
    "6.3.1": [], "6.3.2": [],
    "6.4.1": [], "6.4.2": [],
    "6.5.1": [], "6.5.2": [], "6.5.3": [], "6.5.4": [], "6.5.5": [],
    "6.6.1.1": [], "6.6.1.2": [], "6.6.1.3": [], "6.6.1.4": [], "6.6.1.5": [],
    "6.6.2": [], "6.6.3": ["8.2.8"], "6.6.4": [], "6.6.5": ["7.2.1", "7.2.2"],
    "6.6.6": [], "6.6.7": [], "6.6.8": [],
    "6.6.9": [], "6.6.10": [], "6.6.11": [], "6.6.12": [], "6.6.13": [],
    "6.7.1": [], "6.7.2": [], "6.7.3": [], "6.7.4": [],
    "6.7.5": [], "6.7.6": [], "6.7.7": [],
    "6.8.1": [], "6.8.2": [], "6.8.3": [], "6.8.4": [], "6.8.5": [],
    "6.9.1": [], "6.9.2": [], "6.9.3": [],
    "6.10.1.1": [], "6.10.1.2": [], "6.10.1.3": [], "6.10.1.4": [],
    "6.10.1.5": [], "6.10.1.6": [], "6.10.1.7": [],
    "6.10.1.8": [], "6.10.1.9": [], "6.10.1.10": [],
    "6.10.1.11": [], "6.10.1.12": [], "6.10.1.13": [],
    "6.10.2.1": [], "6.10.2.2": [], "6.10.2.3": [],
    "6.10.2.4": [], "6.10.2.5": [], "6.10.2.6": ["1.2.1", "1.4.1"], "6.10.2.7": ["1.2.1", "1.4.1"],
    "6.10.3.1": [], "6.10.3.2": ["7.2.1", "7.2.2"], "6.10.3.3": ["7.2.1", "7.2.2"],
    "6.10.3.4": [],
    "6.10.4.1": ["7.2.1", "7.2.2"], "6.10.4.2": ["7.2.1", "7.2.2"],
    "6.10.5.1": [], "6.10.5.2": [], "6.10.5.3": [], "6.10.5.4": [],
    "6.10.5.5": [], "6.10.5.6": [], "6.10.5.7": ["2.2.4"],
    "6.10.5.8": [], "6.10.5.9": ["7.2.1", "7.2.2"],
    "6.10.5.10": ["7.2.1", "7.2.2"], "6.10.5.11": ["7.2.1", "7.2.2"],
    "6.10.6": ["2.2.4"], "6.10.7": ["2.2.4"], "6.10.8": ["2.2.4"], "6.10.9": ["2.2.4"],
    "6.10.10": ["2.2.4"],
    "6.11.1": ["2.2.4"], "6.11.2": [], "6.11.3": [], "6.11.4": [], "6.11.5": [],
    "6.12.1": ["10.3.3"], "6.12.2": ["10.3.3"], "6.12.3": ["10.2.2"], "6.12.4": ["10.2.2"],
    "6.12.5": ["10.2.2"], "6.12.6": ["10.2.2"],
    "6.13": ["2.2.4"], "6.14": [], "6.15": [], "6.16": ["2.2.4"], "6.17": ["2.2.4"],
    "6.18": [], "6.19": [], "6.20": [], "6.21": ["2.2.4"], "6.22": ["2.2.4"], "6.23": [],
}

SCF_BY_CIS_ID: dict[str, list[str]] = {
    "1.1": ["VPM-06"], "1.2": ["AST-03"],
    "2.1": ["NET-04", "NET-04.1"], "2.2": ["NET-04", "NET-04.1"], "2.3": ["NET-04.1"],
    "2.4": ["NET-04", "NET-04.1"], "2.5": ["NET-04.1"], "2.6": ["NET-04.1"],
    "2.7": ["NET-04", "NET-04.1"],
    "3.1.1": ["NET-06.1"], "3.1.2": ["CRY-06"], "3.1.3": ["CFG-03"],
    "3.2.1": ["CRY-06"], "3.2.2": ["CRY-06"],
    "3.3": ["CFG-03"], "3.4": ["AST-03"], "3.5": ["NET-03.6"], "3.6": ["NET-03.6"], "3.7": ["NET-03.6"],
    "3.8": ["NET-03"], "3.9": ["NET-03"], "3.10": ["NET-04.1"],
    "4.1.1": ["CRY-06"], "4.1.2": ["CRY-06"], "4.1.3": ["NET-06.1"],
    "4.1.5": ["NET-04.1"], "4.1.6": ["NET-04.1"],
    "4.2.1": ["CRY-06"], "4.2.2": ["CRY-06"], "4.2.3": ["CRY-06"], "4.2.4": ["CRY-06"],
    "4.2.5": ["CRY-06"], "4.2.6": ["CRY-06"], "4.2.7": ["CRY-06"],
    "4.3.1": ["CRY-06"], "4.3.2": ["CRY-06"], "4.4.1": ["CRY-06"],
    "4.5.1": ["CRY-06"], "4.5.2": ["NET-06.1"],
    "4.6.1": ["CRY-06"], "4.6.2": ["CRY-06"],
    "4.7.1": ["CRY-06"], "4.7.2": ["CRY-06"], "4.8.1": ["CRY-06"],
    "4.9.1": ["CRY-06"], "4.10.1": ["CFG-03"], "4.11.1": ["CRY-06"],
    "4.12.1": ["CFG-03"], "4.12.2": ["CFG-03"],
    "5.1": ["IAC-14.4"], "5.2": ["CFG-04.7"], "5.3": ["CFG-04.7", "NET-09"],
    "5.4": ["CFG-04.7"], "5.5": ["CFG-04.7", "CRY-05"], "5.6": ["CRY-04"], "5.7": ["CRY-06"],
    "5.8": ["NET-09"], "5.9": ["NET-09"],
    "6.1.1": ["MON-05"], "6.1.2": ["MON-04"], "6.1.3": ["MON-04"], "6.1.4": ["MON-04"],
    "6.2.1": ["CFG-02"], "6.2.2": ["CFG-02"], "6.2.3": ["CRY-05"],
    "6.3.1": ["IAC-32"], "6.3.2": ["IAC-32"],
    "6.4.1": ["IAC-03"], "6.4.2": ["IAC-15"],
    "6.5.1": ["NET-04.1"], "6.5.2": ["NET-04.1"], "6.5.3": ["NET-04.1"],
    "6.5.4": ["NET-04.1"], "6.5.5": ["NET-04.1"],
    "6.6.1.1": ["CFG-04.1"], "6.6.1.2": ["CFG-04.1"], "6.6.1.3": ["CFG-04.1"],
    "6.6.1.4": ["CFG-04.1"], "6.6.1.5": ["CFG-04.1"],
    "6.6.2": ["IAC-10"], "6.6.3": ["CFG-04.5"], "6.6.4": ["IAC-10"], "6.6.5": ["IAC-10"],
    "6.6.6": ["IAC-10"], "6.6.7": ["IAC-32"], "6.6.8": ["SEA-28"],
    "6.6.9": ["IAC-15.1"], "6.6.10": ["IAC-15.1"], "6.6.11": ["IAC-15"],
    "6.6.12": ["CRY-04"], "6.6.13": ["IAC-03"],
    "6.7.1": ["MON-11.1"], "6.7.2": ["MON-11.1"], "6.7.3": ["MON-11.1"], "6.7.4": ["MON-11.1"],
    "6.7.5": ["CRY-06"], "6.7.6": ["CRY-06"], "6.7.7": ["CRY-06"],
    "6.8.1": ["IAC-32"], "6.8.2": ["CRY-05"], "6.8.3": ["CRY-05"],
    "6.8.4": ["CRY-06"], "6.8.5": ["IAC-32"],
    "6.9.1": ["IAC-14", "IAC-15"], "6.9.2": ["IAC-14"], "6.9.3": ["IAC-03"],
    "6.10.1.1": ["CRY-05"], "6.10.1.2": ["CRY-04", "CRY-05"], "6.10.1.3": ["CFG-04"],
    "6.10.1.4": ["CFG-04"], "6.10.1.5": ["IAC-03"], "6.10.1.6": ["CRY-04"],
    "6.10.1.7": ["CRY-04"], "6.10.1.8": ["CRY-04"], "6.10.1.9": ["CRY-04"],
    "6.10.1.10": ["CRY-04"], "6.10.1.11": ["CRY-04"], "6.10.1.12": ["CRY-04"],
    "6.10.1.13": ["IAC-03"],
    "6.10.2.1": ["CRY-05"], "6.10.2.2": ["CRY-05"], "6.10.2.3": ["CRY-05"],
    "6.10.2.4": ["CFG-04.5"], "6.10.2.5": ["CFG-04"], "6.10.2.6": ["NET-09"],
    "6.10.2.7": ["NET-09"],
    "6.10.3.1": ["CRY-05"], "6.10.3.2": ["CFG-04"], "6.10.3.3": ["CFG-04"],
    "6.10.3.4": ["CRY-04"],
    "6.10.4.1": ["CFG-04"], "6.10.4.2": ["CFG-04"],
    "6.10.5.1": ["CRY-05"], "6.10.5.2": ["CRY-05"], "6.10.5.3": ["CRY-05"],
    "6.10.5.4": ["CRY-05"], "6.10.5.5": ["CRY-04"], "6.10.5.6": ["CRY-04"],
    "6.10.5.7": ["CFG-03"], "6.10.5.8": ["NET-09"], "6.10.5.9": ["CFG-04"],
    "6.10.5.10": ["NET-09"], "6.10.5.11": ["NET-09"],
    "6.10.6": ["CFG-03"], "6.10.7": ["CFG-03"], "6.10.8": ["CFG-03"],
    "6.10.9": ["CFG-03"], "6.10.10": ["CFG-03"],
    "6.11.1": ["CFG-03"], "6.11.2": ["CFG-04"], "6.11.3": ["CFG-03"],
    "6.11.4": ["CFG-04"], "6.11.5": ["CFG-04.5"],
    "6.12.1": ["MON-05"], "6.12.2": ["MON-05"], "6.12.3": ["MON-04"], "6.12.4": ["MON-04"],
    "6.12.5": ["MON-04"], "6.12.6": ["MON-04"],
    "6.13": ["CFG-03"], "6.14": ["CRY-04"], "6.15": ["CFG-03"], "6.16": ["CFG-03"],
    "6.17": ["CFG-03"], "6.18": ["MON-11.1"], "6.19": ["AST-03"], "6.20": ["NET-03"],
    "6.21": ["NET-03.6"], "6.22": ["NET-03.6"], "6.23": ["IAC-15"],
}

NATIVE_CHECKS: dict[str, tuple[int, list[str], list[str], list[str]]] = {
    "Weak SSH Configuration":        (33, ["11.5"],         [],            ["CRY-04", "CRY-05"]),
    "Telnet Enabled":                (40, ["9.2", "11.5"],  ["2.2.4"],     ["CFG-03"]),
    "Insecure Service Enabled":      (40, ["9.2"],          ["2.2.4"],     ["CFG-03"]),
    "Default SNMP Community":        (2,  ["11.7"],         ["1.2.1"],     ["IAC-14.4"]),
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


# ── JunOS configuration parser ────────────────────────────────────────────────
_ANSI_RE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>]')
_PAGER_RE = re.compile(r'--More--\s*(?:\x08+\s*\x08+)?|\r')

DEFAULT_COMMUNITIES = {"public", "private", "community"}


class JunOSParser:
    def __init__(self, config_file: str):
        self.config_file = config_file
        self.source_label = os.path.basename(config_file)
        self.lines: list[tuple[int, str]] = []
        self.raw_lines: list[str] = []
        self.set_lines: list[str] = []
        self.is_set_style = False

        self.hostname = ""
        self.version = ""
        self.model = ""
        self.system: dict[str, tuple[str, int]] = {}
        self.interfaces: list[dict] = []
        self.security_zones: list[dict] = []
        self.security_policies: list[dict] = []
        self.firewall_filters: list[dict] = []
        self.ntp_servers: list[dict] = []
        self.snmp_communities: list[dict] = []
        self.snmp_v3_users: list[dict] = []
        self.users: list[dict] = []
        self.syslog_hosts: list[str] = []
        self.routing_protocols: list[str] = []

        self.issues: list[dict] = []
        self._seen: set[tuple[str, str]] = set()
        self.cis_results: dict[str, dict] = {}
        self.catalog: dict[str, dict] = {}
        self.cis_benchmark_name = ""
        self.audits_tar_path = ""

    def parse(self):
        self._load()
        self._detect_format()
        if self.is_set_style:
            self._normalize_set_to_flat()
        self._parse_global()
        self._parse_interfaces()
        self._parse_security_zones()
        self._parse_security_policies()
        self._parse_firewall_filters()
        self._parse_snmp()
        self._parse_users()
        self._parse_ntp()
        self._parse_syslog()
        self._parse_routing()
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

    def _detect_format(self):
        set_count = sum(1 for _, l in self.lines if l.strip().startswith("set "))
        brace_count = sum(1 for _, l in self.lines if "{" in l)
        self.is_set_style = set_count > brace_count

    def _normalize_set_to_flat(self):
        self.set_lines = [l.strip() for _, l in self.lines if l.strip().startswith("set ")]

    def _has_set(self, pattern: str) -> tuple[bool, str]:
        pat = re.compile(pattern)
        for sl in self.set_lines:
            if pat.search(sl):
                return True, sl
        return False, ""

    def _all_set(self, pattern: str) -> list[str]:
        pat = re.compile(pattern)
        return [sl for sl in self.set_lines if pat.search(sl)]

    def _has_hier(self, pattern: str, flags=0) -> tuple[bool, int, str]:
        pat = re.compile(pattern, flags)
        for ln, text in self.lines:
            if pat.search(text):
                return True, ln, text
        return False, 0, ""

    def _all_hier(self, pattern: str, flags=0) -> list[tuple[int, str, re.Match]]:
        pat = re.compile(pattern, flags)
        out = []
        for ln, text in self.lines:
            m = pat.search(text)
            if m:
                out.append((ln, text, m))
        return out

    def _val_hier(self, pattern: str, group: int = 1, flags=0) -> tuple[str, int]:
        pat = re.compile(pattern, flags)
        for ln, text in self.lines:
            m = pat.search(text)
            if m:
                return m.group(group), ln
        return "", 0

    def _has_config(self, path_pattern: str) -> bool:
        if self.is_set_style:
            ok, _ = self._has_set(r'^set\s+' + path_pattern)
            return ok
        ok, _, _ = self._has_hier(path_pattern)
        return ok

    def _get_config_val(self, set_pattern: str, hier_pattern: str, group: int = 1) -> tuple[str, int]:
        if self.is_set_style:
            pat = re.compile(set_pattern)
            for sl in self.set_lines:
                m = pat.search(sl)
                if m:
                    return m.group(group), 0
            return "", 0
        return self._val_hier(hier_pattern, group)

    def _config_lines_matching(self, set_pattern: str, hier_pattern: str) -> list[str]:
        if self.is_set_style:
            return self._all_set(set_pattern)
        return [t for _, t, _ in self._all_hier(hier_pattern)]

    def _parse_global(self):
        h, ln = self._get_config_val(
            r'^set system host-name\s+(\S+)', r'host-name\s+(\S+)')
        self.hostname = h
        self.system["Hostname"] = (h or "(not set)", ln)

        v, ln = self._get_config_val(
            r'^set version\s+(.+)', r'^\s*version\s+(\S+)')
        self.version = v
        self.system["JunOS Version"] = (v or "(unknown)", ln)

        m, ln = self._get_config_val(
            r'^set chassis\s+(\S+)', r'chassis\s+\{')
        self.model = m
        self.system["Model/Chassis"] = (m or "(not detected)", ln)

        ok = self._has_config(r'system\s+services\s+ssh')
        self.system["SSH"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+telnet')
        self.system["Telnet"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+web-management\s+https')
        self.system["Web HTTPS"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+web-management\s+http(?!\s*s)')
        self.system["Web HTTP"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+netconf')
        self.system["NETCONF"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+ftp')
        self.system["FTP"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+services\s+finger')
        self.system["Finger"] = ("enabled" if ok else "not configured", 0)

        ok = self._has_config(r'system\s+login\s+message')
        self.system["Login Message"] = ("configured" if ok else "NOT configured", 0)

        ok = self._has_config(r'system\s+root-authentication')
        self.system["Root Auth"] = ("configured" if ok else "NOT configured", 0)

        ok = self._has_config(r'system\s+no-redirects')
        self.system["ICMP Redirects (IPv4)"] = ("disabled" if ok else "enabled (default)", 0)

        ok = self._has_config(r'system\s+no-redirects-ipv6')
        self.system["ICMP Redirects (IPv6)"] = ("disabled" if ok else "enabled (default)", 0)

        ok = self._has_config(r'system\s+no-ping-record-route')
        self.system["Ping Record-Route"] = ("disabled" if ok else "enabled (default)", 0)

        ok = self._has_config(r'system\s+no-ping-time-stamp')
        self.system["Ping Timestamps"] = ("disabled" if ok else "enabled (default)", 0)

        ok = self._has_config(r'system\s+autoinstallation\s+delete')
        self.system["Autoinstallation"] = ("disabled" if ok else "enabled (default)", 0)

        ok = self._has_config(r'system\s+ntp')
        self.system["NTP"] = ("configured" if ok else "not configured", 0)

    def _parse_interfaces(self):
        if self.is_set_style:
            seen = {}
            for sl in self.set_lines:
                m = re.match(r'^set interfaces\s+(\S+)\s+(.*)', sl)
                if m:
                    name = m.group(1)
                    rest = m.group(2)
                    if name not in seen:
                        seen[name] = {"name": name, "description": "", "ip_address": "",
                                       "disable": False, "line": 0, "unit": ""}
                    if "description" in rest:
                        dm = re.search(r'description\s+"?([^"]+)"?', rest)
                        if dm:
                            seen[name]["description"] = dm.group(1)
                    if "address" in rest:
                        am = re.search(r'address\s+(\S+)', rest)
                        if am:
                            seen[name]["ip_address"] = am.group(1)
                    if rest.strip() == "disable":
                        seen[name]["disable"] = True
            self.interfaces = list(seen.values())
        else:
            for ln, text, m in self._all_hier(r'^(?:\s*)(\S+)\s*\{', re.MULTILINE):
                if text.strip().startswith("interfaces"):
                    continue
                intf_m = re.match(r'\s*([\w\-/.:]+)\s*\{', text)
                if not intf_m:
                    continue

    def _parse_security_zones(self):
        if self.is_set_style:
            seen = {}
            for sl in self.set_lines:
                m = re.match(r'^set security zones security-zone\s+(\S+)\s*(.*)', sl)
                if m:
                    zname = m.group(1)
                    rest = m.group(2)
                    if zname not in seen:
                        seen[zname] = {"name": zname, "interfaces": [], "services": []}
                    im = re.match(r'interfaces\s+(\S+)', rest)
                    if im:
                        iname = im.group(1)
                        if iname not in seen[zname]["interfaces"]:
                            seen[zname]["interfaces"].append(iname)
                    sm = re.match(r'host-inbound-traffic\s+system-services\s+(\S+)', rest)
                    if sm:
                        sname = sm.group(1)
                        if sname not in seen[zname]["services"]:
                            seen[zname]["services"].append(sname)
            self.security_zones = list(seen.values())
        else:
            in_zones = False
            current_zone = None
            depth = 0
            for ln, text in self.lines:
                stripped = text.strip()
                if "security-zone" in stripped and "{" in stripped:
                    zm = re.match(r'security-zone\s+(\S+)\s*\{', stripped)
                    if zm:
                        current_zone = {"name": zm.group(1), "interfaces": [], "services": []}
                        in_zones = True
                        depth = 1
                        continue
                if in_zones and current_zone:
                    depth += stripped.count("{") - stripped.count("}")
                    if depth <= 0:
                        self.security_zones.append(current_zone)
                        current_zone = None
                        in_zones = False
                        continue
                    im = re.match(r'(\S+)\s*\{', stripped)
                    if im and "interfaces" not in stripped:
                        iname = im.group(1)
                        if re.match(r'[a-z]', iname):
                            current_zone["interfaces"].append(iname)

    def _parse_security_policies(self):
        if self.is_set_style:
            seen = {}
            for sl in self.set_lines:
                m = re.match(r'^set security policies from-zone\s+(\S+)\s+to-zone\s+(\S+)\s+policy\s+(\S+)\s+(.*)', sl)
                if m:
                    fz, tz, pname, rest = m.group(1), m.group(2), m.group(3), m.group(4)
                    key = f"{fz}>{tz}>{pname}"
                    if key not in seen:
                        seen[key] = {"from_zone": fz, "to_zone": tz, "name": pname,
                                     "action": "", "applications": [], "src": [], "dst": []}
                    if rest.startswith("then "):
                        am = re.match(r'then\s+(\S+)', rest)
                        if am:
                            seen[key]["action"] = am.group(1)
                    elif rest.startswith("match "):
                        if "application " in rest:
                            app_m = re.search(r'application\s+(\S+)', rest)
                            if app_m:
                                seen[key]["applications"].append(app_m.group(1))
                        if "source-address " in rest:
                            sa_m = re.search(r'source-address\s+(\S+)', rest)
                            if sa_m:
                                seen[key]["src"].append(sa_m.group(1))
                        if "destination-address " in rest:
                            da_m = re.search(r'destination-address\s+(\S+)', rest)
                            if da_m:
                                seen[key]["dst"].append(da_m.group(1))
            self.security_policies = list(seen.values())

    def _parse_firewall_filters(self):
        if self.is_set_style:
            seen = {}
            for sl in self.set_lines:
                m = re.match(r'^set firewall family\s+(\S+)\s+filter\s+(\S+)\s+term\s+(\S+)\s+(.*)', sl)
                if m:
                    fam, fname, tname, rest = m.group(1), m.group(2), m.group(3), m.group(4)
                    key = f"{fam}/{fname}"
                    if key not in seen:
                        seen[key] = {"family": fam, "name": fname, "terms": []}
                    term_entry = None
                    for t in seen[key]["terms"]:
                        if t["name"] == tname:
                            term_entry = t
                            break
                    if not term_entry:
                        term_entry = {"name": tname, "from_": "", "then_": ""}
                        seen[key]["terms"].append(term_entry)
                    if rest.startswith("from "):
                        term_entry["from_"] += rest[5:] + "; "
                    elif rest.startswith("then "):
                        term_entry["then_"] += rest[5:] + "; "
            self.firewall_filters = list(seen.values())
        else:
            pass

    def _parse_snmp(self):
        if self.is_set_style:
            for sl in self.set_lines:
                m = re.match(r'^set snmp community\s+(\S+)', sl)
                if m:
                    cname = m.group(1)
                    auth = "read-only"
                    if "authorization read-write" in sl:
                        auth = "read-write"
                    existing = [c for c in self.snmp_communities if c["name"] == cname]
                    if not existing:
                        self.snmp_communities.append({"name": cname, "authorization": auth,
                                                      "clients": []})
                    elif "authorization read-write" in sl:
                        existing[0]["authorization"] = "read-write"
                    if "clients" in sl:
                        cm = re.search(r'clients\s+(\S+)', sl)
                        if cm:
                            existing2 = [c for c in self.snmp_communities if c["name"] == cname]
                            if existing2:
                                existing2[0]["clients"].append(cm.group(1))
                m2 = re.match(r'^set snmp v3 usm local-engine user\s+(\S+)', sl)
                if m2:
                    self.snmp_v3_users.append({"name": m2.group(1), "config": sl})
        else:
            for ln, text, m in self._all_hier(r'community\s+(\S+)'):
                cname = m.group(1)
                if not any(c["name"] == cname for c in self.snmp_communities):
                    self.snmp_communities.append({"name": cname, "authorization": "read-only",
                                                  "clients": []})

    def _parse_users(self):
        if self.is_set_style:
            seen = {}
            for sl in self.set_lines:
                m = re.match(r'^set system login user\s+(\S+)\s+(.*)', sl)
                if m:
                    uname, rest = m.group(1), m.group(2)
                    if uname not in seen:
                        seen[uname] = {"name": uname, "class": "", "auth": ""}
                    cm = re.match(r'class\s+(\S+)', rest)
                    if cm:
                        seen[uname]["class"] = cm.group(1)
                    if "authentication" in rest:
                        seen[uname]["auth"] = rest
            self.users = list(seen.values())
        else:
            for ln, text, m in self._all_hier(r'user\s+(\S+)\s*\{'):
                uname = m.group(1)
                if not any(u["name"] == uname for u in self.users):
                    self.users.append({"name": uname, "class": "", "auth": ""})

    def _parse_ntp(self):
        if self.is_set_style:
            for sl in self.set_lines:
                m = re.match(r'^set system ntp server\s+(\S+)', sl)
                if m:
                    self.ntp_servers.append({"server": m.group(1), "config": sl})
        else:
            for ln, text, m in self._all_hier(r'(?:ntp\s+)?server\s+(\d+\.\d+\.\d+\.\d+|\S+:\S+)'):
                srv = m.group(1)
                if not any(n["server"] == srv for n in self.ntp_servers):
                    self.ntp_servers.append({"server": srv, "config": text.strip()})

    def _parse_syslog(self):
        if self.is_set_style:
            for sl in self.set_lines:
                m = re.match(r'^set system syslog host\s+(\S+)', sl)
                if m:
                    h = m.group(1)
                    if h not in self.syslog_hosts:
                        self.syslog_hosts.append(h)
        else:
            for ln, text, m in self._all_hier(r'syslog\s+.*host\s+(\S+)'):
                h = m.group(1)
                if h not in self.syslog_hosts:
                    self.syslog_hosts.append(h)

    def _parse_routing(self):
        protos = set()
        if self.is_set_style:
            for sl in self.set_lines:
                m = re.match(r'^set protocols\s+(\S+)', sl)
                if m:
                    protos.add(m.group(1))
        else:
            for ln, text, m in self._all_hier(r'protocols\s+\{'):
                pass
            for ln, text, m in self._all_hier(r'^\s*(bgp|ospf|ospf3|isis|rip|ripng|pim|msdp|bfd|lldp|vrrp)\s'):
                protos.add(m.group(1))
        self.routing_protocols = sorted(protos)

    # ── CIS catalog loading ────────────────────────────────────────────────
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
                items = _parse_junos_audit(f.read().decode("utf-8", errors="replace"), level)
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
        solution = cat.get("solution") or "See the CIS Juniper OS Benchmark for remediation steps."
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

    # 1.x — Software / Device management
    def _cis_1_1(self):
        return {"status": "MANUAL", "evidence": "Verify JunOS software is current — requires external check"}

    def _cis_1_2(self):
        return {"status": "MANUAL", "evidence": "Verify device is not End of Life — requires external check"}

    # 2.x — Protect RE
    def _cis_2_1(self):
        ok = self._has_config(r'firewall\s+family\s+inet\s+filter.*protect')
        if not ok:
            ok = self._has_config(r'firewall.*filter.*RE')
        if not ok:
            ok = self._has_config(r'firewall.*filter.*protect')
        if ok:
            lo_ok = self._has_config(r'interfaces\s+lo0.*filter.*input')
            if lo_ok:
                return {"status": "PASS", "evidence": "Protect RE filter found and applied to lo0"}
            return {"status": "FAIL", "evidence": "Protect RE filter exists but not applied to lo0 input"}
        return {"status": "FAIL", "evidence": "No Protect RE firewall filter found"}

    def _cis_2_2(self):
        return {"status": "MANUAL", "evidence": "Verify Protect RE filter has explicit terms for all management services"}

    def _cis_2_3(self):
        return {"status": "MANUAL", "evidence": "Verify Protect RE filter includes rate-limiting for management services"}

    def _cis_2_4(self):
        return {"status": "MANUAL", "evidence": "Verify Protect RE filter has explicit terms for all protocols"}

    def _cis_2_5(self):
        has_deny = False
        if self.is_set_style:
            for sl in self.set_lines:
                if re.search(r'firewall.*filter.*term.*then\s+(discard|reject)', sl):
                    has_deny = True
                    break
        else:
            for ln, text in self.lines:
                if re.search(r'(discard|reject)', text):
                    has_deny = True
                    break
        if has_deny:
            return {"status": "PASS", "evidence": "Firewall filters contain deny terms"}
        return {"status": "FAIL", "evidence": "No explicit deny terms found in firewall filters"}

    def _cis_2_6(self):
        return self._cis_2_5()

    def _cis_2_7(self):
        return {"status": "MANUAL", "evidence": "Verify internal sources are blocked on external networks"}

    # 3.x — Interfaces
    def _cis_3_1_1(self):
        return {"status": "MANUAL", "evidence": "Verify Caller ID is set for dial-in interfaces (if applicable)"}

    def _cis_3_1_2(self):
        return {"status": "MANUAL", "evidence": "Verify access profile is set to use CHAP for dial-in (if applicable)"}

    def _cis_3_1_3(self):
        has_dialer = self._has_config(r'interfaces\s+dl\d')
        if not has_dialer:
            has_dialer = self._has_config(r'interfaces\s+at-')
        if has_dialer:
            return {"status": "FAIL", "evidence": "Dial-in interfaces detected"}
        return {"status": "PASS", "evidence": "No dial-in interfaces found"}

    def _cis_3_2_1(self):
        ok = self._has_config(r'protocols\s+vrrp.*authentication-key')
        if ok:
            return {"status": "PASS", "evidence": "VRRP authentication-key is configured"}
        has_vrrp = self._has_config(r'protocols\s+vrrp')
        if not has_vrrp:
            return {"status": "PASS", "evidence": "VRRP not in use"}
        return {"status": "FAIL", "evidence": "VRRP is configured but no authentication-key set"}

    def _cis_3_2_2(self):
        ok = self._has_config(r'protocols\s+vrrp.*authentication-type\s+md5')
        if ok:
            return {"status": "PASS", "evidence": "VRRP authentication-type set to MD5"}
        has_vrrp = self._has_config(r'protocols\s+vrrp')
        if not has_vrrp:
            return {"status": "PASS", "evidence": "VRRP not in use"}
        return {"status": "FAIL", "evidence": "VRRP authentication-type not set to MD5"}

    def _cis_3_3(self):
        items = []
        for intf in self.interfaces:
            if intf.get("disable") or not intf.get("ip_address"):
                continue
        return {"status": "MANUAL", "evidence": "Verify all unused interfaces are disabled"}

    def _cis_3_4(self):
        items = []
        for intf in self.interfaces:
            if intf.get("disable"):
                continue
            if not intf.get("description"):
                items.append((intf["name"], "No description set"))
        if items:
            return {"status": "FAIL", "items": items,
                    "evidence": f"{len(items)} interfaces without descriptions"}
        return {"status": "PASS", "evidence": "All active interfaces have descriptions"}

    def _cis_3_5(self):
        no_proxy = self._has_config(r'system\s+no-proxy-arp')
        if no_proxy:
            return {"status": "PASS", "evidence": "proxy-arp is disabled globally"}
        return {"status": "FAIL", "evidence": "proxy-arp is not disabled"}

    def _cis_3_6(self):
        ok = self._has_config(r'system\s+no-redirects')
        if ok:
            return {"status": "PASS", "evidence": "ICMP redirects disabled for IPv4"}
        return {"status": "FAIL", "evidence": "ICMP redirects not disabled for IPv4"}

    def _cis_3_7(self):
        ok = self._has_config(r'system\s+no-redirects-ipv6')
        if ok:
            return {"status": "PASS", "evidence": "ICMP redirects disabled for IPv6"}
        return {"status": "FAIL", "evidence": "ICMP redirects not disabled for IPv6"}

    def _cis_3_8(self):
        ok = self._has_config(r'interfaces\s+lo0.*address')
        if ok:
            return {"status": "PASS", "evidence": "Loopback interface address is set"}
        return {"status": "FAIL", "evidence": "No loopback interface address configured"}

    def _cis_3_9(self):
        if self.is_set_style:
            addrs = [sl for sl in self.set_lines if re.search(r'interfaces\s+lo0.*address\s+\d', sl)]
        else:
            addrs = [t for _, t, _ in self._all_hier(r'lo0.*address\s+\d')]
        if len(addrs) <= 1:
            return {"status": "PASS", "evidence": f"{len(addrs)} loopback address(es) configured"}
        return {"status": "FAIL", "evidence": f"{len(addrs)} loopback addresses configured — should be 1"}

    def _cis_3_10(self):
        ok = self._has_config(r'interfaces\s+lo0.*filter.*input')
        if ok:
            return {"status": "PASS", "evidence": "Inbound firewall filter set for loopback"}
        return {"status": "FAIL", "evidence": "No inbound firewall filter on loopback interface"}

    # 4.x — Routing protocols
    def _check_routing_auth(self, proto: str, auth_pattern: str, proto_check: str) -> dict:
        has_proto = self._has_config(rf'protocols\s+{proto_check}')
        if not has_proto:
            return {"status": "PASS", "evidence": f"{proto} not in use"}
        ok = self._has_config(auth_pattern)
        if ok:
            return {"status": "PASS", "evidence": f"{proto} authentication configured"}
        return {"status": "FAIL", "evidence": f"{proto} is configured but authentication is not set"}

    def _cis_4_1_1(self):
        return self._check_routing_auth("BGP", r'protocols\s+bgp.*authentication-key', r'protocols\s+bgp')

    def _cis_4_1_2(self):
        return self._check_routing_auth("BGP IPSEC", r'protocols\s+bgp.*ipsec-sa', r'protocols\s+bgp')

    def _cis_4_1_3(self):
        has_bgp = self._has_config(r'protocols\s+bgp')
        if not has_bgp:
            return {"status": "PASS", "evidence": "BGP not in use"}
        ok = self._has_config(r'protocols\s+bgp.*multihop')
        if ok:
            return {"status": "PASS", "evidence": "EBGP peers use GTSM (multihop/ttl-security)"}
        return {"status": "FAIL", "evidence": "EBGP peers not configured with GTSM"}

    def _cis_4_1_5(self):
        has_bgp = self._has_config(r'protocols\s+bgp')
        if not has_bgp:
            return {"status": "PASS", "evidence": "BGP not in use"}
        ok = self._has_config(r'protocols\s+bgp.*import')
        if ok:
            return {"status": "PASS", "evidence": "Ingress filtering set for EBGP peers"}
        return {"status": "FAIL", "evidence": "No ingress filtering for EBGP peers"}

    def _cis_4_1_6(self):
        return {"status": "MANUAL", "evidence": "Verify RPKI is set for EBGP origin validation"}

    def _cis_4_2_1(self):
        return self._check_routing_auth("IS-IS MD5", r'protocols\s+isis.*authentication-key', r'protocols\s+isis')

    def _cis_4_2_2(self):
        return self._check_routing_auth("IS-IS SHA1", r'protocols\s+isis.*authentication.*sha', r'protocols\s+isis')

    def _cis_4_2_3(self):
        has_isis = self._has_config(r'protocols\s+isis')
        if not has_isis:
            return {"status": "PASS", "evidence": "IS-IS not in use"}
        bad = self._has_config(r'protocols\s+isis.*no-authentication-check')
        if bad:
            return {"status": "FAIL", "evidence": "IS-IS authentication check is suppressed"}
        return {"status": "PASS", "evidence": "IS-IS authentication check is not suppressed"}

    def _cis_4_2_4(self):
        has_isis = self._has_config(r'protocols\s+isis')
        if not has_isis:
            return {"status": "PASS", "evidence": "IS-IS not in use"}
        bad = self._has_config(r'protocols\s+isis.*loose-authentication-check')
        if bad:
            return {"status": "FAIL", "evidence": "IS-IS loose authentication check is configured"}
        return {"status": "PASS", "evidence": "IS-IS loose authentication check is not configured"}

    def _cis_4_2_5(self):
        has_isis = self._has_config(r'protocols\s+isis')
        if not has_isis:
            return {"status": "PASS", "evidence": "IS-IS not in use"}
        bad = self._has_config(r'protocols\s+isis.*no-hello-authentication')
        if bad:
            return {"status": "FAIL", "evidence": "IS-IS Hello authentication is suppressed"}
        return {"status": "PASS", "evidence": "IS-IS Hello authentication is not suppressed"}

    def _cis_4_2_6(self):
        has_isis = self._has_config(r'protocols\s+isis')
        if not has_isis:
            return {"status": "PASS", "evidence": "IS-IS not in use"}
        bad = self._has_config(r'protocols\s+isis.*no-psnp-authentication')
        if bad:
            return {"status": "FAIL", "evidence": "IS-IS PSNP authentication is suppressed"}
        return {"status": "PASS", "evidence": "IS-IS PSNP authentication is not suppressed"}

    def _cis_4_2_7(self):
        has_isis = self._has_config(r'protocols\s+isis')
        if not has_isis:
            return {"status": "PASS", "evidence": "IS-IS not in use"}
        bad = self._has_config(r'protocols\s+isis.*no-csnp-authentication')
        if bad:
            return {"status": "FAIL", "evidence": "IS-IS CSNP authentication is suppressed"}
        return {"status": "PASS", "evidence": "IS-IS CSNP authentication is not suppressed"}

    def _cis_4_3_1(self):
        return self._check_routing_auth("OSPF MD5", r'protocols\s+ospf.*authentication.*md5', r'protocols\s+ospf')

    def _cis_4_3_2(self):
        return self._check_routing_auth("OSPF IPSEC", r'protocols\s+ospf.*ipsec-sa', r'protocols\s+ospf')

    def _cis_4_4_1(self):
        return self._check_routing_auth("OSPFv3", r'protocols\s+ospf3.*ipsec-sa', r'protocols\s+ospf3')

    def _cis_4_5_1(self):
        return self._check_routing_auth("RIP MD5", r'protocols\s+rip.*authentication.*md5', r'protocols\s+rip')

    def _cis_4_5_2(self):
        has_rip = self._has_config(r'protocols\s+rip')
        if not has_rip:
            return {"status": "PASS", "evidence": "RIP not in use"}
        ok = self._has_config(r'protocols\s+rip.*check-zero')
        if ok:
            return {"status": "PASS", "evidence": "RIP check-zero is configured"}
        return {"status": "FAIL", "evidence": "RIP check-zero not configured"}

    def _cis_4_6_1(self):
        return self._check_routing_auth("BFD", r'protocols\s+bfd.*authentication', r'protocols\s+bfd')

    def _cis_4_6_2(self):
        has_bfd = self._has_config(r'protocols\s+bfd')
        if not has_bfd:
            return {"status": "PASS", "evidence": "BFD not in use"}
        bad = self._has_config(r'protocols\s+bfd.*loose-check')
        if bad:
            return {"status": "FAIL", "evidence": "BFD authentication set to loose-check"}
        return {"status": "PASS", "evidence": "BFD authentication is not set to loose-check"}

    def _cis_4_7_1(self):
        return self._check_routing_auth("MSDP MD5", r'protocols\s+msdp.*authentication-key', r'protocols\s+msdp')

    def _cis_4_7_2(self):
        return self._check_routing_auth("MSDP AES-CMAC", r'protocols\s+msdp.*authentication.*aes', r'protocols\s+msdp')

    def _cis_4_8_1(self):
        return self._check_routing_auth("PIM MD5", r'protocols\s+pim.*authentication.*md5', r'protocols\s+pim')

    def _cis_4_9_1(self):
        return {"status": "MANUAL", "evidence": "Verify Secure Neighbor Discovery (SEND) is configured"}

    def _cis_4_10_1(self):
        bad = self._has_config(r'protocols\s+router-discovery')
        if bad:
            return {"status": "FAIL", "evidence": "ICMP Router Discovery is enabled"}
        return {"status": "PASS", "evidence": "ICMP Router Discovery is not enabled"}

    def _cis_4_11_1(self):
        return self._check_routing_auth("VRRP", r'protocols\s+vrrp.*authentication-key', r'protocols\s+vrrp')

    def _cis_4_12_1(self):
        ok = self._has_config(r'protocols\s+lldp')
        if ok:
            return {"status": "FAIL", "evidence": "LLDP is enabled — disable if not required"}
        return {"status": "PASS", "evidence": "LLDP is not configured"}

    def _cis_4_12_2(self):
        ok = self._has_config(r'protocols\s+lldp-med')
        if ok:
            return {"status": "FAIL", "evidence": "LLDP-MED is enabled — disable if not required"}
        return {"status": "PASS", "evidence": "LLDP-MED is not configured"}

    # 5.x — SNMP
    def _cis_5_1(self):
        items = []
        for comm in self.snmp_communities:
            if comm["name"].lower() in DEFAULT_COMMUNITIES:
                items.append((comm["name"], f"Default community string '{comm['name']}' in use"))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.snmp_communities:
            return {"status": "PASS", "evidence": "No SNMP communities configured"}
        return {"status": "PASS", "evidence": "No default community strings found"}

    def _cis_5_2(self):
        items = []
        for comm in self.snmp_communities:
            if comm["authorization"] == "read-write":
                items.append((comm["name"], f"Community '{comm['name']}' has read-write access"))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMP communities are read-only"}

    def _cis_5_3(self):
        items = []
        for comm in self.snmp_communities:
            if not comm.get("clients"):
                items.append((comm["name"], f"Community '{comm['name']}' has no client list"))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "All SNMP communities have client lists"}

    def _cis_5_4(self):
        ok = self._has_config(r'snmp.*client-list.*default-restrict')
        if ok:
            return {"status": "PASS", "evidence": "Default restrict set in SNMP client lists"}
        if not self.snmp_communities:
            return {"status": "PASS", "evidence": "No SNMP communities configured"}
        return {"status": "FAIL", "evidence": "Default restrict not set in SNMP client lists"}

    def _cis_5_5(self):
        items = []
        for comm in self.snmp_communities:
            if comm["authorization"] == "read-write":
                items.append((comm["name"], f"Community '{comm['name']}' has write access"))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "No SNMP write access configured"}

    def _cis_5_6(self):
        if not self.snmp_v3_users:
            return {"status": "PASS", "evidence": "No SNMPv3 users configured"}
        ok = self._has_config(r'snmp\s+v3.*privacy-aes128')
        if ok:
            return {"status": "PASS", "evidence": "SNMPv3 users configured with AES128"}
        return {"status": "FAIL", "evidence": "SNMPv3 users not configured with AES128 encryption"}

    def _cis_5_7(self):
        if not self.snmp_v3_users:
            return {"status": "PASS", "evidence": "No SNMPv3 users configured"}
        ok = self._has_config(r'snmp\s+v3.*authentication-sha')
        if ok:
            return {"status": "PASS", "evidence": "SNMPv3 users configured with SHA authentication"}
        return {"status": "FAIL", "evidence": "SNMPv3 users not using SHA authentication"}

    def _cis_5_8(self):
        ok = self._has_config(r'snmp\s+interface')
        if ok:
            return {"status": "PASS", "evidence": "SNMP interface restrictions configured"}
        if not self.snmp_communities and not self.snmp_v3_users:
            return {"status": "PASS", "evidence": "SNMP not configured"}
        return {"status": "FAIL", "evidence": "No SNMP interface restrictions set"}

    def _cis_5_9(self):
        return {"status": "MANUAL", "evidence": "Verify SNMP is restricted to OOB management only"}

    # 6.x — Services / AAA / logging / NTP
    def _cis_6_1_1(self):
        ok = self._has_config(r'system\s+accounting\s+destination')
        if ok:
            return {"status": "PASS", "evidence": "Accounting destination is configured"}
        return {"status": "FAIL", "evidence": "No accounting destination configured"}

    def _cis_6_1_2(self):
        ok = self._has_config(r'system\s+accounting\s+events\s+login')
        if ok:
            return {"status": "PASS", "evidence": "Accounting of logins is configured"}
        return {"status": "FAIL", "evidence": "No accounting of logins configured"}

    def _cis_6_1_3(self):
        ok = self._has_config(r'system\s+accounting\s+events\s+change-log')
        if ok:
            return {"status": "PASS", "evidence": "Accounting of configuration changes is configured"}
        return {"status": "FAIL", "evidence": "No accounting of configuration changes configured"}

    def _cis_6_1_4(self):
        ok = self._has_config(r'system\s+accounting\s+events\s+interactive-commands')
        if ok:
            return {"status": "PASS", "evidence": "Accounting of interactive commands is configured"}
        return {"status": "FAIL", "evidence": "No accounting of interactive commands configured"}

    def _cis_6_2_1(self):
        ok = self._has_config(r'system\s+archival\s+configuration')
        if ok:
            return {"status": "PASS", "evidence": "Archive on commit is configured"}
        return {"status": "FAIL", "evidence": "No archive on commit configured"}

    def _cis_6_2_2(self):
        ok = self._has_config(r'system\s+archival.*scp://')
        if ok:
            return {"status": "PASS", "evidence": "SCP archive site configured"}
        return {"status": "FAIL", "evidence": "No SCP archive site configured"}

    def _cis_6_2_3(self):
        bad = self._has_config(r'system\s+archival.*ftp://|system\s+archival.*http://')
        if bad:
            return {"status": "FAIL", "evidence": "Plain text (FTP/HTTP) archive sites found"}
        return {"status": "PASS", "evidence": "No plain text archive sites configured"}

    def _cis_6_3_1(self):
        ok = self._has_config(r'system\s+authentication-order.*radius|system\s+authentication-order.*tacplus')
        if ok:
            return {"status": "PASS", "evidence": "External AAA (RADIUS/TACACS+) is configured"}
        return {"status": "FAIL", "evidence": "No external AAA configured"}

    def _cis_6_3_2(self):
        ok = self._has_config(r'system\s+authentication-order.*password')
        if ok:
            order_lines = self._config_lines_matching(
                r'^set system authentication-order', r'authentication-order')
            last_is_local = False
            for ol in order_lines:
                if 'password' in ol:
                    parts = ol.split()
                    if parts and parts[-1] == 'password':
                        last_is_local = True
            if last_is_local:
                return {"status": "PASS", "evidence": "Local authentication is last in order (fallback only)"}
        return {"status": "MANUAL", "evidence": "Verify local accounts are only used during external AAA failure"}

    def _cis_6_4_1(self):
        ok = self._has_config(r'system\s+diag-port-authentication')
        if ok:
            return {"status": "PASS", "evidence": "Diagnostic port authentication configured"}
        return {"status": "FAIL", "evidence": "No diagnostic port authentication configured"}

    def _cis_6_4_2(self):
        return {"status": "MANUAL", "evidence": "Verify diagnostic port password is complex"}

    def _cis_6_5_1(self):
        ok = self._has_config(r'system\s+internet-options\s+icmpv4-rate-limit')
        if ok:
            return {"status": "PASS", "evidence": "ICMPv4 rate-limit is set"}
        return {"status": "FAIL", "evidence": "ICMPv4 rate-limit is not set"}

    def _cis_6_5_2(self):
        ok = self._has_config(r'system\s+internet-options\s+icmpv6-rate-limit')
        if ok:
            return {"status": "PASS", "evidence": "ICMPv6 rate-limit is set"}
        return {"status": "FAIL", "evidence": "ICMPv6 rate-limit is not set"}

    def _cis_6_5_3(self):
        ok = self._has_config(r'system\s+internet-options\s+no-source-quench')
        if ok:
            return {"status": "PASS", "evidence": "ICMP source-quench is disabled"}
        return {"status": "FAIL", "evidence": "ICMP source-quench is not disabled"}

    def _cis_6_5_4(self):
        ok = self._has_config(r'system\s+internet-options\s+tcp-drop-synfin-set')
        if ok:
            return {"status": "PASS", "evidence": "TCP SYN/FIN drop is set"}
        return {"status": "FAIL", "evidence": "TCP SYN/FIN drop is not set"}

    def _cis_6_5_5(self):
        ok = self._has_config(r'system\s+internet-options\s+no-tcp-reset')
        if ok:
            return {"status": "PASS", "evidence": "TCP RST is disabled"}
        return {"status": "FAIL", "evidence": "TCP RST is not disabled"}

    def _cis_6_6_1_1(self):
        ok = self._has_config(r'system\s+login\s+retry-options\s+tries-before-disconnect\s+[1-3]\b')
        if ok:
            return {"status": "PASS", "evidence": "Max failed login attempts <= 3"}
        return {"status": "FAIL", "evidence": "Max failed login attempts not set to <= 3"}

    def _cis_6_6_1_2(self):
        ok = self._has_config(r'system\s+login\s+retry-options\s+backoff-threshold\s+[12]\b')
        if ok:
            return {"status": "PASS", "evidence": "Login backoff threshold set to 2 or less"}
        return {"status": "FAIL", "evidence": "Login backoff threshold not set"}

    def _cis_6_6_1_3(self):
        ok = self._has_config(r'system\s+login\s+retry-options\s+backoff-factor\s+[5-9]\d*')
        if ok:
            return {"status": "PASS", "evidence": "Minimum backoff factor >= 5"}
        return {"status": "FAIL", "evidence": "Login backoff factor not set to >= 5"}

    def _cis_6_6_1_4(self):
        ok = self._has_config(r'system\s+login\s+retry-options\s+minimum-time\s+([2-9]\d|[1-9]\d{2,})')
        if ok:
            return {"status": "PASS", "evidence": "Minimum session time >= 20 seconds"}
        return {"status": "FAIL", "evidence": "Minimum session time not set to >= 20 seconds"}

    def _cis_6_6_1_5(self):
        ok = self._has_config(r'system\s+login\s+retry-options\s+lockout-period\s+(\d+)')
        if ok:
            if self.is_set_style:
                for sl in self.set_lines:
                    m = re.search(r'lockout-period\s+(\d+)', sl)
                    if m and int(m.group(1)) >= 30:
                        return {"status": "PASS", "evidence": f"Lockout period: {m.group(1)} minutes"}
            else:
                for ln, text, m in self._all_hier(r'lockout-period\s+(\d+)'):
                    if int(m.group(1)) >= 30:
                        return {"status": "PASS", "evidence": f"Lockout period: {m.group(1)} minutes"}
        return {"status": "FAIL", "evidence": "Lockout period not set to >= 30 minutes"}

    def _cis_6_6_2(self):
        items = []
        for u in self.users:
            if not u.get("class"):
                items.append((u["name"], f"User '{u['name']}' has no login class assigned"))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.users:
            return {"status": "PASS", "evidence": "No local users configured"}
        return {"status": "PASS", "evidence": "All users have login classes assigned"}

    def _cis_6_6_3(self):
        ok = self._has_config(r'system\s+login\s+class.*idle-timeout')
        if ok:
            return {"status": "PASS", "evidence": "Idle timeout set for login classes"}
        return {"status": "FAIL", "evidence": "No idle timeout set for login classes"}

    def _cis_6_6_4(self):
        ok = self._has_config(r'system\s+login\s+class.*permissions')
        if ok:
            return {"status": "PASS", "evidence": "Custom login classes have permissions defined"}
        return {"status": "MANUAL", "evidence": "Verify custom login classes have permissions defined"}

    def _cis_6_6_5(self):
        bad = self._has_config(r'system\s+login\s+class.*allow-commands.*start\s+shell')
        if bad:
            return {"status": "FAIL", "evidence": "Custom login class allows shell access"}
        return {"status": "PASS", "evidence": "No custom login classes allow shell access"}

    def _cis_6_6_6(self):
        items = []
        predefined = {"operator", "read-only", "unauthorized", "super-user"}
        for u in self.users:
            if u.get("class", "").lower() in predefined:
                items.append((u["name"], f"User '{u['name']}' uses predefined class '{u['class']}'"))
        if items:
            return {"status": "FAIL", "items": items}
        return {"status": "PASS", "evidence": "No users use predefined login classes"}

    def _cis_6_6_7(self):
        return {"status": "MANUAL", "evidence": "Verify remote login class for external AAA authorization"}

    def _cis_6_6_8(self):
        ok = self._has_config(r'system\s+login\s+message')
        if ok:
            return {"status": "PASS", "evidence": "Login message is set"}
        return {"status": "FAIL", "evidence": "No login message configured"}

    def _cis_6_6_9(self):
        ok = self._has_config(r'system\s+login\s+password\s+change-type\s+character-sets')
        if ok:
            return {"status": "PASS", "evidence": "Password requires multiple character sets"}
        return {"status": "FAIL", "evidence": "Password character set requirement not configured"}

    def _cis_6_6_10(self):
        ok = self._has_config(r'system\s+login\s+password\s+minimum-changes\s+[4-9]')
        if ok:
            return {"status": "PASS", "evidence": "Minimum password changes >= 4"}
        return {"status": "FAIL", "evidence": "Minimum password changes not set to >= 4"}

    def _cis_6_6_11(self):
        ok = self._has_config(r'system\s+login\s+password\s+minimum-length\s+(1[0-9]|[2-9]\d)')
        if ok:
            return {"status": "PASS", "evidence": "Minimum password length >= 10"}
        return {"status": "FAIL", "evidence": "Minimum password length not set to >= 10"}

    def _cis_6_6_12(self):
        ok = self._has_config(r'system\s+login\s+password\s+format\s+sha512')
        if ok:
            return {"status": "PASS", "evidence": "SHA512 used for password hashing"}
        return {"status": "FAIL", "evidence": "SHA512 not configured for password hashing"}

    def _cis_6_6_13(self):
        bad = self._has_config(r'system\s+login\s+user.*authentication\s+ssh-')
        if bad:
            return {"status": "FAIL", "evidence": "SSH key authentication set for user logins"}
        return {"status": "PASS", "evidence": "SSH key authentication not set for user logins"}

    def _cis_6_7_1(self):
        if self.ntp_servers:
            return {"status": "PASS", "evidence": f"{len(self.ntp_servers)} NTP server(s) configured"}
        return {"status": "FAIL", "evidence": "No NTP servers configured"}

    def _cis_6_7_2(self):
        if len(self.ntp_servers) >= 2:
            return {"status": "PASS", "evidence": f"{len(self.ntp_servers)} NTP servers configured"}
        return {"status": "FAIL", "evidence": f"Only {len(self.ntp_servers)} NTP server(s) — need at least 2"}

    def _cis_6_7_3(self):
        ok = self._has_config(r'system\s+ntp\s+boot-server')
        if ok:
            return {"status": "PASS", "evidence": "NTP boot-server is configured"}
        return {"status": "FAIL", "evidence": "NTP boot-server is not configured"}

    def _cis_6_7_4(self):
        bad = self._has_config(r'system\s+ntp.*version\s+[1-3]\b')
        if bad:
            return {"status": "FAIL", "evidence": "NTP version < 4 detected"}
        ok = self._has_config(r'system\s+ntp')
        if ok:
            return {"status": "PASS", "evidence": "NTP configured (defaults to v4)"}
        return {"status": "FAIL", "evidence": "NTP not configured"}

    def _cis_6_7_5(self):
        ok = self._has_config(r'system\s+ntp\s+authentication-key')
        if ok:
            return {"status": "PASS", "evidence": "NTP authentication keys configured"}
        if not self.ntp_servers:
            return {"status": "PASS", "evidence": "NTP not configured"}
        return {"status": "FAIL", "evidence": "No NTP authentication keys configured"}

    def _cis_6_7_6(self):
        return {"status": "MANUAL", "evidence": "Verify different authentication keys for each NTP server"}

    def _cis_6_7_7(self):
        return {"status": "MANUAL", "evidence": "Verify strong authentication methods for NTP"}

    def _cis_6_8_1(self):
        ok = self._has_config(r'system\s+radius-server|system\s+tacplus-server')
        if ok:
            return {"status": "PASS", "evidence": "External AAA server(s) configured"}
        return {"status": "FAIL", "evidence": "No external AAA servers configured"}

    def _cis_6_8_2(self):
        ok = self._has_config(r'system\s+(radius-server|tacplus-server)\s+\S+\s+secret')
        if ok:
            return {"status": "PASS", "evidence": "Shared secret set for AAA servers"}
        return {"status": "FAIL", "evidence": "No shared secret set for AAA servers"}

    def _cis_6_8_3(self):
        return {"status": "MANUAL", "evidence": "Verify different shared secrets for each AAA server"}

    def _cis_6_8_4(self):
        return {"status": "MANUAL", "evidence": "Verify MS-CHAPv2 is configured for RADIUS authentication"}

    def _cis_6_8_5(self):
        ok = self._has_config(r'system\s+(radius-server|tacplus-server)\s+\S+\s+source-address')
        if ok:
            return {"status": "PASS", "evidence": "Source-address set for AAA servers"}
        return {"status": "FAIL", "evidence": "No source-address set for AAA servers"}

    def _cis_6_9_1(self):
        ok = self._has_config(r'system\s+root-authentication\s+encrypted-password')
        if ok:
            return {"status": "PASS", "evidence": "Root password is configured"}
        return {"status": "FAIL", "evidence": "Root password not configured"}

    def _cis_6_9_2(self):
        return {"status": "MANUAL", "evidence": "Verify root password is unique and not reused"}

    def _cis_6_9_3(self):
        bad = self._has_config(r'system\s+root-authentication\s+ssh-')
        if bad:
            return {"status": "FAIL", "evidence": "SSH key authentication set for root login"}
        return {"status": "PASS", "evidence": "SSH key authentication not set for root login"}

    # 6.10.x — Services
    def _cis_6_10_1_1(self):
        ok = self._has_config(r'system\s+services\s+ssh')
        if ok:
            return {"status": "PASS", "evidence": "SSH service is configured"}
        return {"status": "FAIL", "evidence": "SSH service not configured"}

    def _cis_6_10_1_2(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+protocol-version\s+v2')
        if ok:
            return {"status": "PASS", "evidence": "SSH restricted to version 2"}
        ok2 = self._has_config(r'system\s+services\s+ssh')
        if ok2:
            return {"status": "VERIFY", "evidence": "SSH configured — verify only v2 is allowed (JunOS default)"}
        return {"status": "FAIL", "evidence": "SSH not configured"}

    def _cis_6_10_1_3(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+connection-limit')
        if ok:
            return {"status": "PASS", "evidence": "SSH connection limit is set"}
        return {"status": "FAIL", "evidence": "SSH connection limit not set"}

    def _cis_6_10_1_4(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+rate-limit')
        if ok:
            return {"status": "PASS", "evidence": "SSH rate limit is configured"}
        return {"status": "FAIL", "evidence": "SSH rate limit not configured"}

    def _cis_6_10_1_5(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+root-login\s+deny')
        if ok:
            return {"status": "PASS", "evidence": "Remote root login denied via SSH"}
        return {"status": "FAIL", "evidence": "Remote root login via SSH is not denied"}

    def _cis_6_10_1_6(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+ciphers')
        if ok:
            return {"status": "PASS", "evidence": "Strong ciphers configured for SSH"}
        return {"status": "FAIL", "evidence": "No strong ciphers explicitly configured for SSH"}

    def _cis_6_10_1_7(self):
        return {"status": "MANUAL", "evidence": "Verify only Suite B ciphers are set for SSH"}

    def _cis_6_10_1_8(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+macs')
        if ok:
            return {"status": "PASS", "evidence": "Strong MACs configured for SSH"}
        return {"status": "FAIL", "evidence": "No strong MACs explicitly configured for SSH"}

    def _cis_6_10_1_9(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+key-exchange')
        if ok:
            return {"status": "PASS", "evidence": "Strong key exchange methods configured for SSH"}
        return {"status": "FAIL", "evidence": "No strong key exchange methods configured for SSH"}

    def _cis_6_10_1_10(self):
        return {"status": "MANUAL", "evidence": "Verify only Suite B key exchange methods for SSH"}

    def _cis_6_10_1_11(self):
        ok = self._has_config(r'system\s+services\s+ssh\s+hostkey-algorithm')
        if ok:
            return {"status": "PASS", "evidence": "Strong key signing algorithms configured for SSH"}
        return {"status": "FAIL", "evidence": "No strong key signing algorithms configured for SSH"}

    def _cis_6_10_1_12(self):
        return {"status": "MANUAL", "evidence": "Verify only Suite B key signing algorithms for SSH"}

    def _cis_6_10_1_13(self):
        bad = self._has_config(r'system\s+services\s+ssh\s+authorized-keys-command')
        if bad:
            return {"status": "FAIL", "evidence": "SSH key authentication is enabled — disable if not required"}
        return {"status": "PASS", "evidence": "SSH key authentication not explicitly enabled"}

    def _cis_6_10_2_1(self):
        bad = self._has_config(r'system\s+services\s+web-management\s+http(?!\s*s)')
        if bad:
            return {"status": "FAIL", "evidence": "Web-management HTTP is enabled"}
        return {"status": "PASS", "evidence": "Web-management HTTP is not enabled"}

    def _cis_6_10_2_2(self):
        ok = self._has_config(r'system\s+services\s+web-management\s+https')
        if ok:
            return {"status": "PASS", "evidence": "Web-management HTTPS is configured"}
        return {"status": "FAIL", "evidence": "Web-management HTTPS not configured"}

    def _cis_6_10_2_3(self):
        ok = self._has_config(r'system\s+services\s+web-management\s+https\s+pki-local-certificate')
        if ok:
            return {"status": "PASS", "evidence": "HTTPS uses PKI certificate"}
        return {"status": "MANUAL", "evidence": "Verify HTTPS uses PKI certificate"}

    def _cis_6_10_2_4(self):
        ok = self._has_config(r'system\s+services\s+web-management\s+session-idle-timeout')
        if ok:
            return {"status": "PASS", "evidence": "Web-management idle timeout is set"}
        return {"status": "FAIL", "evidence": "Web-management idle timeout not set"}

    def _cis_6_10_2_5(self):
        ok = self._has_config(r'system\s+services\s+web-management\s+session-limit')
        if ok:
            return {"status": "PASS", "evidence": "Web-management session limit is set"}
        return {"status": "FAIL", "evidence": "Web-management session limit not set"}

    def _cis_6_10_2_6(self):
        ok = self._has_config(r'system\s+services\s+web-management\s+https\s+interface')
        if ok:
            return {"status": "PASS", "evidence": "Web-management interface restriction set"}
        return {"status": "FAIL", "evidence": "No web-management interface restriction"}

    def _cis_6_10_2_7(self):
        return {"status": "MANUAL", "evidence": "Verify web-management restricted to OOB management interface"}

    def _cis_6_10_3_1(self):
        bad = self._has_config(r'system\s+services\s+xnm-clear-text')
        if bad:
            return {"status": "FAIL", "evidence": "XNM-Clear-Text service is enabled"}
        return {"status": "PASS", "evidence": "XNM-Clear-Text service is not enabled"}

    def _cis_6_10_3_2(self):
        ok = self._has_config(r'system\s+services\s+xnm-ssl\s+connection-limit')
        if ok:
            return {"status": "PASS", "evidence": "XNM-SSL connection limit is set"}
        bad = self._has_config(r'system\s+services\s+xnm-ssl')
        if not bad:
            return {"status": "PASS", "evidence": "XNM-SSL not configured"}
        return {"status": "FAIL", "evidence": "XNM-SSL connection limit not set"}

    def _cis_6_10_3_3(self):
        ok = self._has_config(r'system\s+services\s+xnm-ssl\s+rate-limit')
        if ok:
            return {"status": "PASS", "evidence": "XNM-SSL rate limit is set"}
        bad = self._has_config(r'system\s+services\s+xnm-ssl')
        if not bad:
            return {"status": "PASS", "evidence": "XNM-SSL not configured"}
        return {"status": "FAIL", "evidence": "XNM-SSL rate limit not set"}

    def _cis_6_10_3_4(self):
        bad = self._has_config(r'system\s+services\s+xnm-ssl.*ssl3')
        if bad:
            return {"status": "FAIL", "evidence": "XNM-SSL SSLv3 support is enabled"}
        return {"status": "PASS", "evidence": "XNM-SSL SSLv3 support is not enabled"}

    def _cis_6_10_4_1(self):
        ok = self._has_config(r'system\s+services\s+netconf\s+.*rate-limit')
        if ok:
            return {"status": "PASS", "evidence": "NETCONF rate limit is set"}
        bad = self._has_config(r'system\s+services\s+netconf')
        if not bad:
            return {"status": "PASS", "evidence": "NETCONF not configured"}
        return {"status": "FAIL", "evidence": "NETCONF rate limit not set"}

    def _cis_6_10_4_2(self):
        ok = self._has_config(r'system\s+services\s+netconf\s+.*connection-limit')
        if ok:
            return {"status": "PASS", "evidence": "NETCONF connection limit is set"}
        bad = self._has_config(r'system\s+services\s+netconf')
        if not bad:
            return {"status": "PASS", "evidence": "NETCONF not configured"}
        return {"status": "FAIL", "evidence": "NETCONF connection limit not set"}

    def _cis_6_10_5_1(self):
        bad = self._has_config(r'system\s+services\s+rest\s+http(?!\s*s)')
        if bad:
            return {"status": "FAIL", "evidence": "REST API HTTP is enabled"}
        return {"status": "PASS", "evidence": "REST API HTTP is not enabled"}

    def _cis_6_10_5_2(self):
        ok = self._has_config(r'system\s+services\s+rest\s+https')
        if ok:
            return {"status": "PASS", "evidence": "REST API HTTPS is configured"}
        return {"status": "PASS", "evidence": "REST API not configured"}

    def _cis_6_10_5_3(self):
        return {"status": "MANUAL", "evidence": "Verify REST HTTPS uses PKI certificate"}

    def _cis_6_10_5_4(self):
        return {"status": "MANUAL", "evidence": "Verify REST HTTPS uses mutual authentication"}

    def _cis_6_10_5_5(self):
        ok = self._has_config(r'system\s+services\s+rest\s+https\s+.*cipher')
        if ok:
            return {"status": "PASS", "evidence": "REST HTTPS cipher list is set"}
        bad = self._has_config(r'system\s+services\s+rest')
        if not bad:
            return {"status": "PASS", "evidence": "REST API not configured"}
        return {"status": "FAIL", "evidence": "REST HTTPS cipher list not set"}

    def _cis_6_10_5_6(self):
        return {"status": "MANUAL", "evidence": "Verify REST HTTPS cipher list is Suite B only"}

    def _cis_6_10_5_7(self):
        bad = self._has_config(r'system\s+services\s+rest\s+.*enable-explorer')
        if bad:
            return {"status": "FAIL", "evidence": "REST API Explorer is enabled"}
        return {"status": "PASS", "evidence": "REST API Explorer is not enabled"}

    def _cis_6_10_5_8(self):
        ok = self._has_config(r'system\s+services\s+rest\s+.*allowed-sources')
        if ok:
            return {"status": "PASS", "evidence": "REST allowed sources are set"}
        bad = self._has_config(r'system\s+services\s+rest')
        if not bad:
            return {"status": "PASS", "evidence": "REST API not configured"}
        return {"status": "FAIL", "evidence": "REST allowed sources not set"}

    def _cis_6_10_5_9(self):
        ok = self._has_config(r'system\s+services\s+rest\s+.*connection-limit')
        if ok:
            return {"status": "PASS", "evidence": "REST connection limit is set"}
        bad = self._has_config(r'system\s+services\s+rest')
        if not bad:
            return {"status": "PASS", "evidence": "REST API not configured"}
        return {"status": "FAIL", "evidence": "REST connection limit not set"}

    def _cis_6_10_5_10(self):
        ok = self._has_config(r'system\s+services\s+rest\s+.*addresses')
        if ok:
            return {"status": "PASS", "evidence": "REST service address is set"}
        bad = self._has_config(r'system\s+services\s+rest')
        if not bad:
            return {"status": "PASS", "evidence": "REST API not configured"}
        return {"status": "FAIL", "evidence": "REST service address not set"}

    def _cis_6_10_5_11(self):
        return {"status": "MANUAL", "evidence": "Verify REST service address is OOB management only"}

    def _cis_6_10_6(self):
        bad = self._has_config(r'system\s+services\s+telnet')
        if bad:
            return {"status": "FAIL", "evidence": "Telnet service is enabled"}
        return {"status": "PASS", "evidence": "Telnet service is not enabled"}

    def _cis_6_10_7(self):
        bad = self._has_config(r'system\s+services\s+reverse-telnet')
        if bad:
            return {"status": "FAIL", "evidence": "Reverse Telnet service is enabled"}
        return {"status": "PASS", "evidence": "Reverse Telnet service is not enabled"}

    def _cis_6_10_8(self):
        bad = self._has_config(r'system\s+services\s+ftp')
        if bad:
            return {"status": "FAIL", "evidence": "FTP service is enabled"}
        return {"status": "PASS", "evidence": "FTP service is not enabled"}

    def _cis_6_10_9(self):
        bad = self._has_config(r'system\s+services\s+finger')
        if bad:
            return {"status": "FAIL", "evidence": "Finger service is enabled"}
        return {"status": "PASS", "evidence": "Finger service is not enabled"}

    def _cis_6_10_10(self):
        bad = self._has_config(r'system\s+services\s+dhcp')
        if bad:
            return {"status": "FAIL", "evidence": "DHCP service is enabled — disable if unused"}
        return {"status": "PASS", "evidence": "DHCP service is not enabled"}

    def _cis_6_11_1(self):
        ok = self._has_config(r'system\s+ports\s+auxiliary\s+disable')
        if ok:
            return {"status": "PASS", "evidence": "Auxiliary port is disabled"}
        return {"status": "FAIL", "evidence": "Auxiliary port is not disabled"}

    def _cis_6_11_2(self):
        ok = self._has_config(r'system\s+ports\s+auxiliary\s+insecure')
        if ok:
            return {"status": "PASS", "evidence": "Auxiliary port is set as insecure"}
        return {"status": "MANUAL", "evidence": "Verify auxiliary port is set as insecure if used"}

    def _cis_6_11_3(self):
        ok = self._has_config(r'system\s+ports\s+console\s+disable')
        if ok:
            return {"status": "PASS", "evidence": "Console port is disabled"}
        return {"status": "FAIL", "evidence": "Console port is not disabled"}

    def _cis_6_11_4(self):
        ok = self._has_config(r'system\s+ports\s+console\s+insecure')
        if ok:
            return {"status": "PASS", "evidence": "Console port is set as insecure"}
        return {"status": "MANUAL", "evidence": "Verify console port is set as insecure"}

    def _cis_6_11_5(self):
        ok = self._has_config(r'system\s+ports\s+console\s+log-out-on-disconnect')
        if ok:
            return {"status": "PASS", "evidence": "Console log-out-on-disconnect is set"}
        return {"status": "FAIL", "evidence": "Console log-out-on-disconnect is not set"}

    def _cis_6_12_1(self):
        if self.syslog_hosts:
            return {"status": "PASS", "evidence": f"{len(self.syslog_hosts)} external syslog host(s) configured"}
        return {"status": "FAIL", "evidence": "No external syslog hosts configured"}

    def _cis_6_12_2(self):
        if len(self.syslog_hosts) >= 2:
            return {"status": "PASS", "evidence": f"{len(self.syslog_hosts)} external syslog hosts configured"}
        return {"status": "FAIL", "evidence": f"Only {len(self.syslog_hosts)} syslog host(s) — need at least 2"}

    def _cis_6_12_3(self):
        ok = self._has_config(r'system\s+syslog.*firewall')
        if ok:
            return {"status": "PASS", "evidence": "Local logging set for firewall events"}
        return {"status": "FAIL", "evidence": "No local logging for firewall events"}

    def _cis_6_12_4(self):
        ok = self._has_config(r'system\s+syslog.*authorization')
        if ok:
            return {"status": "PASS", "evidence": "Local logging set for auth/authorization events"}
        return {"status": "FAIL", "evidence": "No local logging for auth/authorization events"}

    def _cis_6_12_5(self):
        ok = self._has_config(r'system\s+syslog.*interactive-commands')
        if ok:
            return {"status": "PASS", "evidence": "Local logging set for interactive commands"}
        return {"status": "FAIL", "evidence": "No local logging for interactive commands"}

    def _cis_6_12_6(self):
        ok = self._has_config(r'system\s+syslog\s+file\s+messages')
        if ok:
            return {"status": "PASS", "evidence": "Local logging to messages file is configured"}
        return {"status": "FAIL", "evidence": "No local logging to messages file"}

    def _cis_6_13(self):
        ok = self._has_config(r'system\s+autoinstallation\s+delete')
        if not ok:
            ok = self._has_config(r'system\s+no-autoinstallation')
        if ok:
            return {"status": "PASS", "evidence": "Autoinstallation is disabled"}
        return {"status": "FAIL", "evidence": "Autoinstallation is not disabled"}

    def _cis_6_14(self):
        ok = self._has_config(r'system\s+configuration\s+.*encrypt')
        if ok:
            return {"status": "PASS", "evidence": "Configuration file encryption is set"}
        return {"status": "FAIL", "evidence": "Configuration file encryption is not set"}

    def _cis_6_15(self):
        bad = self._has_config(r'system\s+no-multicast-echo')
        if bad:
            return {"status": "PASS", "evidence": "Multicast echo is disabled"}
        return {"status": "FAIL", "evidence": "Multicast echo is not disabled"}

    def _cis_6_16(self):
        ok = self._has_config(r'system\s+no-ping-record-route')
        if ok:
            return {"status": "PASS", "evidence": "Ping record route is disabled"}
        return {"status": "FAIL", "evidence": "Ping record route is not disabled"}

    def _cis_6_17(self):
        ok = self._has_config(r'system\s+no-ping-time-stamp')
        if ok:
            return {"status": "PASS", "evidence": "Ping timestamps are disabled"}
        return {"status": "FAIL", "evidence": "Ping timestamps are not disabled"}

    def _cis_6_18(self):
        ok = self._has_config(r'system\s+time-zone\s+UTC')
        if ok:
            return {"status": "PASS", "evidence": "Timezone set to UTC"}
        return {"status": "FAIL", "evidence": "Timezone not set to UTC"}

    def _cis_6_19(self):
        if not self.hostname:
            return {"status": "FAIL", "evidence": "No hostname configured"}
        bad_names = {"juniper", "srx", "ex", "mx", "qfx", "ptx", "acx", "nfx"}
        if self.hostname.lower() in bad_names:
            return {"status": "FAIL", "evidence": f"Hostname '{self.hostname}' matches device make/model"}
        return {"status": "PASS", "evidence": f"Hostname '{self.hostname}' does not match make/model"}

    def _cis_6_20(self):
        ok = self._has_config(r'system\s+default-address-selection')
        if ok:
            return {"status": "PASS", "evidence": "Default address selection is set"}
        return {"status": "FAIL", "evidence": "Default address selection is not set"}

    def _cis_6_21(self):
        ok = self._has_config(r'system\s+no-redirects')
        if ok:
            return {"status": "PASS", "evidence": "ICMP redirects disabled for IPv4"}
        return {"status": "FAIL", "evidence": "ICMP redirects not disabled for IPv4"}

    def _cis_6_22(self):
        ok = self._has_config(r'system\s+no-redirects-ipv6')
        if ok:
            return {"status": "PASS", "evidence": "ICMP redirects disabled for IPv6"}
        return {"status": "FAIL", "evidence": "ICMP redirects not disabled for IPv6"}

    def _cis_6_23(self):
        ok = self._has_config(r'system\s+pic-console-authentication')
        if ok:
            return {"status": "PASS", "evidence": "PIC-Console-Authentication password is set"}
        return {"status": "FAIL", "evidence": "PIC-Console-Authentication password not set"}

    # ── Native checks ──────────────────────────────────────────────────────
    def _check_native(self):
        if self._has_config(r'system\s+services\s+telnet'):
            self._issue("CRITICAL", "Telnet Enabled", "", "system services telnet",
                        "Telnet transmits credentials in clear text.",
                        "Disable telnet: delete system services telnet", vuln_id=40)
        if self._has_config(r'system\s+services\s+ftp'):
            self._issue("HIGH", "Insecure Service Enabled", "", "system services ftp",
                        "FTP transmits data in clear text.",
                        "Disable FTP: delete system services ftp", vuln_id=40)
        if self._has_config(r'system\s+services\s+finger'):
            self._issue("HIGH", "Insecure Service Enabled", "", "system services finger",
                        "Finger service leaks system information.",
                        "Disable finger: delete system services finger", vuln_id=40)
        for comm in self.snmp_communities:
            if comm["name"].lower() in DEFAULT_COMMUNITIES:
                self._issue("CRITICAL", "Default SNMP Community", "", f"snmp community {comm['name']}",
                            f"Default SNMP community string '{comm['name']}' in use.",
                            "Change to a complex, non-default community string.", vuln_id=2)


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

    def __init__(self, parser: JunOSParser, output_file: str):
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
        c.value = "Juniper JunOS \u2014 Configuration Security Report"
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
        kv("JunOS Version", p.version or "(unknown)")
        kv("Config Format", "set-style" if p.is_set_style else "hierarchical")
        kv("CIS Benchmark", p.cis_benchmark_name or "(audit files not loaded)")
        kv("Interfaces", len(p.interfaces))
        kv("Security Zones", len(p.security_zones))
        kv("Security Policies", len(p.security_policies))
        kv("Firewall Filters", len(p.firewall_filters))
        kv("Local Users", len(p.users))
        kv("NTP Servers", len(p.ntp_servers))
        kv("SNMP Communities", len(p.snmp_communities))
        kv("Syslog Hosts", len(p.syslog_hosts))
        kv("Routing Protocols", ", ".join(p.routing_protocols) or "none")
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
        self._title(ws, "CIS Juniper OS Benchmark v2.1.0",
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
        headers = ["Interface", "Description", "IP Address", "Status", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, intf in enumerate(self.p.interfaces, 1):
            row = idx + 1
            status = "disabled" if intf.get("disable") else "active"
            vals = [intf["name"], intf.get("description", ""), intf.get("ip_address", ""),
                    status, intf.get("line", "")]
            rb = self._row_fill(row, intf.get("disable"))
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(); c.alignment = _align()
                if rb:
                    c.fill = _fill(rb)
        self._set_widths(ws, [24, 30, 22, 10, 8])

    # ── Security Zones ──────────────────────────────────────────────────────
    def _sheet_zones(self):
        ws = self.wb.create_sheet("Security Zones")
        ws.sheet_view.showGridLines = False
        headers = ["Zone", "Interfaces", "Allowed Services"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, z in enumerate(self.p.security_zones, 1):
            row = idx + 1
            vals = [z["name"], ", ".join(z.get("interfaces", [])), ", ".join(z.get("services", []))]
            rb = self._row_fill(row)
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(); c.alignment = _align()
                if rb:
                    c.fill = _fill(rb)
        self._set_widths(ws, [20, 40, 50])

    # ── Security Policies ───────────────────────────────────────────────────
    def _sheet_policies(self):
        ws = self.wb.create_sheet("Security Policies")
        ws.sheet_view.showGridLines = False
        headers = ["From Zone", "To Zone", "Policy", "Action", "Src Address", "Dst Address", "Applications"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, pol in enumerate(self.p.security_policies, 1):
            row = idx + 1
            vals = [pol["from_zone"], pol["to_zone"], pol["name"], pol.get("action", ""),
                    ", ".join(pol.get("src", [])), ", ".join(pol.get("dst", [])),
                    ", ".join(pol.get("applications", []))]
            rb = self._row_fill(row)
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(); c.alignment = _align()
                if rb:
                    c.fill = _fill(rb)
        self._set_widths(ws, [14, 14, 20, 10, 24, 24, 30])

    # ── Firewall Filters ────────────────────────────────────────────────────
    def _sheet_filters(self):
        ws = self.wb.create_sheet("Firewall Filters")
        ws.sheet_view.showGridLines = False
        headers = ["Family", "Filter Name", "Term", "Match (from)", "Action (then)"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        idx = 0
        for filt in self.p.firewall_filters:
            for term in filt.get("terms", []):
                idx += 1
                row = idx + 1
                vals = [filt["family"], filt["name"], term["name"],
                        term.get("from_", ""), term.get("then_", "")]
                rb = self._row_fill(row)
                for col, val in enumerate(vals, 1):
                    c = ws.cell(row=row, column=col, value=val)
                    c.border = THIN; c.font = _font(); c.alignment = _align()
                    if rb:
                        c.fill = _fill(rb)
        self._set_widths(ws, [10, 24, 20, 40, 30])

    # ── Issues ──────────────────────────────────────────────────────────────
    def _sheet_issues(self):
        ws = self.wb.create_sheet("Security Issues")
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
        self._sheet_zones()
        self._sheet_policies()
        self._sheet_filters()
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


def _looks_like_junos_config(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(200_000)
    except OSError:
        return False
    has_set = bool(re.search(r'(?m)^set system\s+', sample))
    has_hier = bool(re.search(r'(?m)^system\s*\{', sample))
    has_version = bool(re.search(r'(?m)^(?:set )?version\s+\d+\.\d+', sample))
    has_junos = bool(re.search(r'(?mi)junos|juniper', sample))
    return has_set or has_hier or (has_version and has_junos)


def _run_one(config_file: str, output_path: str) -> JunOSParser | None:
    print(f"[*] Parsing: {config_file}")
    try:
        parser = JunOSParser(config_file)
        parser.parse()
    except SystemExit as exc:
        print(f"[!] Skipped {config_file}: {exc}")
        return None

    sev_counts: dict[str, int] = defaultdict(int)
    for iss in parser.issues:
        sev_counts[iss["severity"]] += 1

    fmt = "set-style" if parser.is_set_style else "hierarchical"
    print(f"[+] Loaded {len(parser.lines)} line(s) from {parser.source_label} "
          f"(JunOS {parser.version or '?'}, {fmt})")
    print(f"      Interfaces: {len(parser.interfaces)}   Zones: {len(parser.security_zones)}   "
          f"Policies: {len(parser.security_policies)}")
    print(f"      Users: {len(parser.users)}   NTP: {len(parser.ntp_servers)}   "
          f"Syslog: {len(parser.syslog_hosts)}")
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
            if _looks_like_junos_config(path):
                configs.append(path)
    if not configs:
        sys.exit(f"No Juniper JunOS configuration files found under {directory}")
    print(f"[*] Found {len(configs)} JunOS config file(s) under {directory}")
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
        description="Juniper JunOS Config Analyzer \u2014 CIS Benchmark, CIS Controls v8.1, "
                    "PCI DSS v4.0.1, SCF \u2014 outputs Excel report(s)")
    ap.add_argument("config", help="JunOS configuration file, or a directory (batch mode).")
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
