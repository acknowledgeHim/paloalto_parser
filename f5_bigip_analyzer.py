#!/usr/bin/env python3
"""F5 BIG-IP Configuration Security Analyzer — CIS F5 Networks Benchmark v1.0.0."""

import argparse
import json
import os
import re
import sys
import tarfile
from collections import defaultdict
from datetime import datetime

try:
    from pci_dss_data import PCI_REQ as _PCI_REQ
except ImportError:
    _PCI_REQ: dict[str, dict[str, str]] = {}

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ═══════════════════════════════════════════════════════════════════════════════
# Constants — CIS F5 Networks Benchmark v1.0.0
# ═══════════════════════════════════════════════════════════════════════════════

CIS_BENCHMARK_NAME = "CIS F5 Networks Benchmark v1.0.0"

CIS_AUDIT_MEMBERS = {
    "L1": "portal_audits/F5/CIS_F5_Networks_Benchmark_v1.0.0_L1.audit",
    "L2": "portal_audits/F5/CIS_F5_Networks_Benchmark_v1.0.0_L2.audit",
}

CIS_CATALOG: dict[str, tuple[str, str]] = {
    "1.1.1": ("L1", "Ensure default password of root is not allowed"),
    "1.1.2": ("L1", "Ensure default password of admin is not used"),
    "1.1.3": ("L1", "Configure Secure Password Policy"),
    "2.1":   ("L2", "Ensure that Remote Radius is used for Authentication Only"),
    "2.2":   ("L2", "Ensure redundant remote authentication servers are configured"),
    "2.3":   ("L2", "Ensure that default role for new users is set to No Access"),
    "2.4":   ("L2", "Ensure External Users role is set to No Access"),
    "2.5":   ("L1", "Ensure External Users has access to needed Partitions only"),
    "2.6":   ("L1", "Ensure External Users Terminal Access is Disabled"),
    "3.1":   ("L1", "Ensure Idle timeout is less than or equal to 10 minutes for Configuration utility sessions"),
    "3.2":   ("L1", "Ensure access to Configuration utility by clients using TLS version 1.2 or later"),
    "3.3":   ("L1", "Ensure access to Configuration utility is restricted to needed IP addresses only"),
    "4.1":   ("L1", "Ensure Prelogin Login Banner is set"),
    "4.2":   ("L1", "Ensure Idle timeout is less than or equal to 10 minutes for SSH connections"),
    "4.3":   ("L1", "Ensure Idle timeout is less than or equal to 10 minutes for tmsh sessions"),
    "4.4":   ("L1", "Ensure Idle timeout is less than or equal to 10 minutes for serial console sessions"),
    "4.5":   ("L1", "Ensure minimum SSH Encryption algorithm is set to aes128-cbc"),
    "4.6":   ("L1", "Ensure to set SSH MAC algorithm to hmac-sha2-256"),
    "4.7":   ("L1", "Ensure to set Strong SSH KEY Exchange algorithm"),
    "4.8":   ("L1", "Ensure access SSH to CLI interface is restricted to needed IP addresses only"),
    "5.1":   ("L1", "Ensure redundant NTP servers are configured appropriately"),
    "5.2":   ("L1", "Ensure to exclude inode information from ETags HTTP Header"),
    "5.3":   ("L1", "Ensure port lockdown for self IP is set"),
    "5.4":   ("L1", "Ensure to disable unused services in BIG-IP configuration"),
    "6.1":   ("L1", "Ensure that SNMP access is allowed to trusted agents IPs only"),
    "6.2":   ("L1", "Ensure minimum SNMP version is set to V3 for agent access"),
    "6.3":   ("L1", "Ensure to lockdown access logs to authorized personnel only"),
    "6.4":   ("L1", "Ensure that audit logging for MCP is configured"),
    "6.5":   ("L1", "Ensure that Remote Syslog Servers are configured"),
}

NO_VULN = 0

SEVERITY_BY_CIS_ID: dict[str, str] = {
    "1.1.1": "CRITICAL", "1.1.2": "CRITICAL", "1.1.3": "HIGH",
    "2.1": "MEDIUM", "2.2": "MEDIUM", "2.3": "HIGH", "2.4": "HIGH",
    "2.5": "MEDIUM", "2.6": "MEDIUM",
    "3.1": "MEDIUM", "3.2": "HIGH", "3.3": "HIGH",
    "4.1": "LOW", "4.2": "MEDIUM", "4.3": "MEDIUM", "4.4": "MEDIUM",
    "4.5": "HIGH", "4.6": "HIGH", "4.7": "HIGH", "4.8": "HIGH",
    "5.1": "MEDIUM", "5.2": "LOW", "5.3": "HIGH", "5.4": "MEDIUM",
    "6.1": "HIGH", "6.2": "HIGH", "6.3": "LOW", "6.4": "MEDIUM",
    "6.5": "HIGH",
}

VULN_BY_CIS_ID: dict[str, int] = {
    "1.1.1": 2, "1.1.2": 2, "1.1.3": 28,
    "2.1": 39, "2.2": 39, "2.3": 39, "2.4": 39,
    "2.5": 39, "2.6": 40,
    "3.1": 23, "3.2": 33, "3.3": 52,
    "4.1": 48, "4.2": 23, "4.3": 23, "4.4": 23,
    "4.5": 33, "4.6": 33, "4.7": 33, "4.8": 52,
    "5.1": 56, "5.2": 40, "5.3": 52, "5.4": 40,
    "6.1": 53, "6.2": 53, "6.3": 32, "6.4": 32,
    "6.5": 24,
}

CIS_V8_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["5.2"], "1.1.2": ["5.2"], "1.1.3": ["5.2"],
    "2.1": ["5.6"], "2.2": ["5.6"], "2.3": ["4.1"], "2.4": ["4.1"],
    "2.5": ["4.1"], "2.6": ["4.1"],
    "3.1": ["4.1"], "3.2": ["4.2"], "3.3": ["4.2"],
    "4.1": ["4.1"], "4.2": ["4.1"], "4.3": ["4.1"], "4.4": ["4.1"],
    "4.5": ["4.1"], "4.6": ["4.1"], "4.7": ["4.2"], "4.8": ["4.2"],
    "5.1": ["8.4"], "5.2": ["4.2"], "5.3": ["12.3"], "5.4": ["12.2"],
    "6.1": ["12.2"], "6.2": ["12.2"], "6.3": ["8.1"], "6.4": ["8.1"],
    "6.5": ["8.9"],
}

PCI_BY_CIS_ID: dict[str, list[str]] = {
    "5.4": ["1.2.1", "1.4.1"], "6.1": ["1.2.1", "1.4.1"],
    "6.2": ["1.2.1", "1.4.1"],
}

SCF_BY_CIS_ID: dict[str, list[str]] = {
    "1.1.1": ["IAC-14.4"], "1.1.2": ["IAC-14.4"], "1.1.3": ["IAC-15.1"],
    "2.1": ["IAC-32"], "2.2": ["IAC-32"], "2.3": ["IAC-21"], "2.4": ["IAC-21"],
    "2.5": ["IAC-25"], "2.6": ["CFG-04.7"],
    "3.1": ["CFG-04.5"], "3.2": ["CRY-04"], "3.3": ["NET-09"],
    "4.1": ["SEA-28"], "4.2": ["CFG-04.5"], "4.3": ["CFG-04.5"], "4.4": ["CFG-04.5"],
    "4.5": ["CRY-04"], "4.6": ["CRY-04"], "4.7": ["CRY-04"], "4.8": ["NET-09"],
    "5.1": ["MON-11.1", "SEA-30"], "5.2": ["CFG-04.7"], "5.3": ["NET-09"],
    "5.4": ["CFG-03"],
    "6.1": ["CFG-04.7", "CRY-05"], "6.2": ["CFG-04.7", "CRY-05"],
    "6.3": ["MON-04"], "6.4": ["MON-04"], "6.5": ["MON-05"],
}

NATIVE_CHECKS: dict[str, tuple[int, list[str], list[str], list[str]]] = {
    "Weak SSL/TLS Profile":    (33, ["3.10"], ["4.2.1"], ["CRY-04", "CRY-05"]),
    "Virtual Server No Pool":  (5,  ["4.2"],  ["1.2.7"], ["NET-04.2"]),
    "Self IP Allow All":       (52, ["12.3"], ["1.4.2"], ["NET-09"]),
    "Default SNMP Community":  (53, ["12.6"], ["2.2.7"], ["CFG-04.7"]),
    "VLAN No Tag":             (45, ["12.4"], ["1.2.3"], ["AST-17"]),
    "Unencrypted Monitor":     (40, ["12.6"], ["2.2.7"], ["CRY-05"]),
}

WEAK_SSL_CIPHERS = {"rc4", "des", "3des", "null", "export", "anon", "md5", "sslv3"}

# ═══════════════════════════════════════════════════════════════════════════════
# Shared helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _find_audits_tar():
    for base in [os.path.dirname(os.path.abspath(__file__)), os.getcwd()]:
        p = os.path.join(base, "audits.tar.gz")
        if os.path.isfile(p):
            return p
    return None


def _parse_f5_audit(text: str, level: str) -> dict:
    items: dict[str, dict] = {}
    for m in re.finditer(
        r'description\s*:\s*"(\d+(?:\.\d+)+)\s+(.*?)"', text, re.DOTALL
    ):
        cis_id = m.group(1)
        title = re.sub(r"\s+", " ", m.group(2)).strip()
        block_start = max(0, m.start() - 300)
        block_end = min(len(text), m.end() + 8000)
        block = text[block_start:block_end]
        ref_m = re.search(r'reference\s*:\s*"(.*?)"', block, re.DOTALL)
        ref = ref_m.group(1) if ref_m else ""
        info_m = re.search(r'info\s*:\s*"(.*?)"', block, re.DOTALL)
        info = re.sub(r"\s+", " ", info_m.group(1)).strip() if info_m else ""
        sol_m = re.search(r'solution\s*:\s*"(.*?)"', block, re.DOTALL)
        solution = re.sub(r"\s+", " ", sol_m.group(1)).strip() if sol_m else ""
        if cis_id not in items:
            items[cis_id] = {
                "level": level, "title": title,
                "info": info, "solution": solution, "reference": ref,
            }
    return items


def _refs_from_reference(ref: str, tag: str) -> list[str]:
    return re.findall(rf"{re.escape(tag)}\|([^,\s]+)", ref)


def _id_key(cid: str) -> list[int]:
    return [int(p) for p in cid.split(".")]


def _find_vulns_file() -> dict[int, str]:
    for base in [os.path.dirname(os.path.abspath(__file__)), os.getcwd()]:
        p = os.path.join(base, "vulns.txt")
        if os.path.isfile(p):
            out: dict[int, str] = {}
            with open(p) as fh:
                for i, line in enumerate(fh, 1):
                    t = line.strip()
                    if t:
                        out[i] = t
            return out
    return {}


_VC_CACHE: dict | None = None

def _vuln_controls() -> dict:
    global _VC_CACHE
    if _VC_CACHE is not None:
        return _VC_CACHE
    for base in [os.path.dirname(os.path.abspath(__file__)), os.getcwd()]:
        p = os.path.join(base, "vuln_controls.json")
        if os.path.isfile(p):
            with open(p) as fh:
                raw = json.load(fh)
            _VC_CACHE = raw.get("vulns", {})
            _VC_CACHE = {int(k): v for k, v in _VC_CACHE.items()}
            return _VC_CACHE
    _VC_CACHE = {}
    return _VC_CACHE


def _cis_label(ids: list[str]) -> str:
    return ", ".join(sorted(set(ids), key=lambda x: [int(p) for p in x.split(".")]))


def _pci_label(ids: list[str]) -> str:
    return ", ".join(sorted(set(ids), key=lambda x: [int(p) for p in x.split(".")]))


def _scf_label(ids: list[str]) -> str:
    def _key(x: str):
        parts = re.split(r"[-.]", x)
        out = [parts[0]]
        for p in parts[1:]:
            try:
                out.append((0, int(p)))
            except ValueError:
                out.append((1, p))
        return out
    return ", ".join(sorted(set(ids), key=_key))


# ═══════════════════════════════════════════════════════════════════════════════
# F5 BIG-IP tmsh Configuration Parser
# ═══════════════════════════════════════════════════════════════════════════════

class F5Parser:
    def __init__(self, config_path: str):
        self.config_path = config_path
        self.source_label = os.path.basename(config_path)
        with open(config_path, "r", encoding="utf-8", errors="replace") as fh:
            self.raw = fh.read()
        self.lines = self.raw.splitlines()

        self.hostname = ""
        self.version = ""
        self.platform = "BIG-IP"
        self.cis_benchmark_name = CIS_BENCHMARK_NAME
        self.cis_l1_audit_used = ""
        self.cis_l2_audit_used = ""
        self.audits_tar_path = ""

        # Parsed data
        self.sys_global: dict[str, str] = {}
        self.sys_httpd: dict[str, str] = {}
        self.sys_sshd: dict[str, str] = {}
        self.sys_ntp: dict[str, list[str]] = {"servers": []}
        self.sys_snmp: dict = {"communities": {}, "allowed_addresses": [], "traps": []}
        self.sys_syslog: dict = {"remote_servers": []}
        self.sys_db: dict[str, str] = {}
        self.auth_password_policy: dict[str, str] = {}
        self.auth_remote_user: dict[str, str] = {}
        self.auth_remote_role: list[dict] = []
        self.auth_source: dict[str, str] = {}
        self.auth_ldap: dict[str, str] = {}
        self.auth_radius: dict[str, str] = {}
        self.auth_radius_servers: list[dict] = []
        self.auth_tacacs: dict[str, str] = {}
        self.virtual_servers: list[dict] = []
        self.pools: list[dict] = []
        self.ssl_profiles: list[dict] = []
        self.http_profiles: list[dict] = []
        self.self_ips: list[dict] = []
        self.vlans: list[dict] = []
        self.routes: list[dict] = []
        self.monitors: list[dict] = []
        self.irules: list[dict] = []
        self.users: list[dict] = []
        self.dns_servers: list[str] = []
        self.system: dict[str, tuple[str, str]] = {}

        self.catalog: dict[str, dict] = {}
        self.cis_results: dict[str, dict] = {}
        self.issues: list[dict] = []
        self._seen: set[tuple] = set()

    def parse(self):
        self._parse_config()
        self._load_catalog()
        self._run_cis_checks()
        self._check_native()
        self._build_system()

    def _parse_config(self):
        raw = self.raw
        self._parse_stanzas(raw)

    def _find_stanza(self, raw: str, pattern: str) -> str:
        m = re.search(pattern, raw)
        if not m:
            return ""
        start = m.start()
        brace = raw.find("{", start)
        if brace < 0:
            return ""
        depth = 0
        for i in range(brace, len(raw)):
            if raw[i] == "{":
                depth += 1
            elif raw[i] == "}":
                depth -= 1
                if depth == 0:
                    return raw[start:i + 1]
        return ""

    def _find_all_stanzas(self, raw: str, pattern: str) -> list[tuple[str, str, str]]:
        results = []
        for m in re.finditer(pattern, raw):
            name = m.group(1) if m.lastindex else ""
            start = m.start()
            brace = raw.find("{", start)
            if brace < 0:
                continue
            depth = 0
            end = brace
            for i in range(brace, len(raw)):
                if raw[i] == "{":
                    depth += 1
                elif raw[i] == "}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
            body = raw[brace + 1:end - 1]
            results.append((name.strip(), body, raw[start:end]))
        return results

    def _line_of(self, text: str) -> int:
        idx = self.raw.find(text)
        if idx < 0:
            return 0
        return self.raw[:idx].count("\n") + 1

    def _parse_stanzas(self, raw: str):
        # sys global-settings
        gs = self._find_stanza(raw, r'sys global-settings\s*\{')
        if gs:
            m = re.search(r'hostname\s+(\S+)', gs)
            if m:
                self.hostname = m.group(1)
                self.sys_global["hostname"] = m.group(1)
            m = re.search(r'gui-setup\s+(\S+)', gs)
            if m:
                self.sys_global["gui-setup"] = m.group(1)
            m = re.search(r'console-inactivity-timeout\s+(\d+)', gs)
            if m:
                self.sys_global["console-inactivity-timeout"] = m.group(1)

        # sys httpd
        httpd = self._find_stanza(raw, r'sys httpd\s*\{')
        if httpd:
            for key in ["auth-pam-idle-timeout", "ssl-protocol", "ssl-ciphersuite",
                         "max-clients", "redirect-http-to-https"]:
                m = re.search(rf'{key}\s+(\S+)', httpd)
                if m:
                    self.sys_httpd[key] = m.group(1)
            # allow list
            allow_m = re.search(r'allow\s*\{([^}]*)\}', httpd, re.DOTALL)
            if allow_m:
                self.sys_httpd["allow"] = [x.strip() for x in allow_m.group(1).split() if x.strip()]

        # sys sshd
        sshd = self._find_stanza(raw, r'sys sshd\s*\{')
        if sshd:
            for key in ["banner", "banner-text", "inactivity-timeout", "login-grace-time"]:
                m = re.search(rf'{key}\s+(\S+)', sshd)
                if m:
                    self.sys_sshd[key] = m.group(1)
            allow_m = re.search(r'allow\s*\{([^}]*)\}', sshd, re.DOTALL)
            if allow_m:
                self.sys_sshd["allow"] = [x.strip() for x in allow_m.group(1).split() if x.strip()]
            include_m = re.search(r'include\s+"(.*?)"', sshd, re.DOTALL)
            if include_m:
                self.sys_sshd["include"] = include_m.group(1)
            for key in ["ciphers", "macs", "kex"]:
                m_key = re.search(rf'{key}\s+"([^"]*)"', sshd)
                if m_key:
                    self.sys_sshd[key] = m_key.group(1)
                else:
                    m_key = re.search(rf'{key}\s+(\S+)', sshd)
                    if m_key:
                        self.sys_sshd[key] = m_key.group(1)

        # sys ntp
        ntp = self._find_stanza(raw, r'sys ntp\s*\{')
        if ntp:
            servers_m = re.search(r'servers\s*\{([^}]*)\}', ntp, re.DOTALL)
            if servers_m:
                self.sys_ntp["servers"] = [s.strip() for s in servers_m.group(1).split() if s.strip()]
            tz_m = re.search(r'timezone\s+(\S+)', ntp)
            if tz_m:
                self.sys_ntp["timezone"] = tz_m.group(1)

        # sys snmp
        snmp = self._find_stanza(raw, r'sys snmp\s*\{')
        if snmp:
            for name, body, _ in self._find_all_stanzas(snmp, r'(\S+)\s*\{'):
                if "community-name" in body:
                    cn_m = re.search(r'community-name\s+(\S+)', body)
                    if cn_m:
                        self.sys_snmp["communities"][name] = cn_m.group(1)
            addr_m = re.search(r'allowed-addresses\s*\{([^}]*)\}', snmp, re.DOTALL)
            if addr_m:
                self.sys_snmp["allowed_addresses"] = [
                    a.strip() for a in addr_m.group(1).split() if a.strip()
                ]
            trap_matches = re.findall(r'traps\s*\{([^}]*)\}', snmp, re.DOTALL)
            for tm in trap_matches:
                self.sys_snmp["traps"].extend([t.strip() for t in tm.split() if t.strip()])
            agent_m = re.search(r'agent-trap\s+(\S+)', snmp)
            if agent_m:
                self.sys_snmp["agent-trap"] = agent_m.group(1)
            # snmpv3 users
            if re.search(r'users\s*\{', snmp):
                users_block = self._find_stanza(snmp, r'users\s*\{')
                for name, body, _ in self._find_all_stanzas(users_block, r'(\S+)\s*\{'):
                    self.sys_snmp.setdefault("v3_users", []).append(name)

        # sys syslog
        syslog = self._find_stanza(raw, r'sys syslog\s*\{')
        if syslog:
            for name, body, _ in self._find_all_stanzas(syslog, r'(/\S+)\s*\{'):
                host_m = re.search(r'host\s+(\S+)', body)
                if host_m:
                    self.sys_syslog["remote_servers"].append({
                        "name": name, "host": host_m.group(1),
                    })

        # sys db
        for m in re.finditer(r'sys db\s+(\S+)\s*\{[^}]*value\s+"?([^"\n}]+)"?', raw):
            self.sys_db[m.group(1)] = m.group(2).strip()

        # auth password-policy
        pp = self._find_stanza(raw, r'auth password-policy\s*\{')
        if pp:
            for key in ["policy-enforcement", "minimum-length", "required-uppercase",
                         "required-lowercase", "required-numeric", "required-special",
                         "password-memory", "max-duration", "min-duration",
                         "max-login-failures", "lockout-duration", "expiration-warning"]:
                m = re.search(rf'{key}\s+(\S+)', pp)
                if m:
                    self.auth_password_policy[key] = m.group(1)

        # auth remote-user
        ru = self._find_stanza(raw, r'auth remote-user\s*\{')
        if ru:
            for key in ["default-role", "default-partition", "remote-console-access"]:
                m = re.search(rf'{key}\s+(\S+)', ru)
                if m:
                    self.auth_remote_user[key] = m.group(1)

        # auth source
        asrc = self._find_stanza(raw, r'auth source\s*\{')
        if asrc:
            for key in ["type", "fallback"]:
                m = re.search(rf'{key}\s+(\S+)', asrc)
                if m:
                    self.auth_source[key] = m.group(1)

        # auth radius-server
        for name, body, _ in self._find_all_stanzas(raw, r'auth radius-server\s+(/\S+)\s*\{'):
            srv = {"name": name}
            for key in ["server", "port", "secret"]:
                m = re.search(rf'{key}\s+(\S+)', body)
                if m:
                    srv[key] = m.group(1)
            self.auth_radius_servers.append(srv)

        # ltm virtual
        for name, body, full in self._find_all_stanzas(raw, r'ltm virtual\s+(/\S+)\s*\{'):
            vs = {"name": name, "line": self._line_of(full[:80])}
            for key in ["destination", "ip-protocol", "mask", "pool",
                         "source-address-translation"]:
                m = re.search(rf'{key}\s+(\S+)', body)
                if m:
                    vs[key] = m.group(1)
            # profiles
            profs = []
            prof_block = self._find_stanza(body, r'profiles\s*\{')
            if prof_block:
                for pname, pbody, _ in self._find_all_stanzas(prof_block, r'(/\S+)\s*\{'):
                    ctx_m = re.search(r'context\s+(\S+)', pbody)
                    profs.append({"name": pname, "context": ctx_m.group(1) if ctx_m else ""})
            vs["profiles"] = profs
            # persistence
            pers_m = re.search(r'persist\s*\{([^}]*)\}', body, re.DOTALL)
            vs["persist"] = pers_m.group(1).strip() if pers_m else ""
            # rules
            rules_m = re.search(r'rules\s*\{([^}]*)\}', body, re.DOTALL)
            vs["rules"] = [r.strip() for r in rules_m.group(1).split() if r.strip()] if rules_m else []
            self.virtual_servers.append(vs)

        # ltm pool
        for name, body, full in self._find_all_stanzas(raw, r'ltm pool\s+(/\S+)\s*\{'):
            pool = {"name": name, "line": self._line_of(full[:80]), "members": []}
            mon_m = re.search(r'monitor\s+(\S+)', body)
            pool["monitor"] = mon_m.group(1) if mon_m else ""
            lb_m = re.search(r'load-balancing-mode\s+(\S+)', body)
            pool["lb_mode"] = lb_m.group(1) if lb_m else "round-robin"
            members_block = self._find_stanza(body, r'members\s*\{')
            if members_block:
                for mname, mbody, _ in self._find_all_stanzas(members_block, r'(/\S+)\s*\{'):
                    addr_m = re.search(r'address\s+(\S+)', mbody)
                    pool["members"].append({
                        "name": mname,
                        "address": addr_m.group(1) if addr_m else "",
                    })
            self.pools.append(pool)

        # ltm profile client-ssl
        for name, body, full in self._find_all_stanzas(raw, r'ltm profile client-ssl\s+(/\S+)\s*\{'):
            prof = {"name": name, "line": self._line_of(full[:80]), "type": "client-ssl"}
            for key in ["cert", "key", "ciphers", "chain", "options",
                         "secure-renegotiation", "renegotiation"]:
                m = re.search(rf'{key}\s+(\S+)', body)
                if m:
                    prof[key] = m.group(1)
            opts_m = re.search(r'options\s*\{([^}]*)\}', body, re.DOTALL)
            if opts_m:
                prof["options"] = [o.strip() for o in opts_m.group(1).split() if o.strip()]
            self.ssl_profiles.append(prof)

        # ltm profile server-ssl
        for name, body, full in self._find_all_stanzas(raw, r'ltm profile server-ssl\s+(/\S+)\s*\{'):
            prof = {"name": name, "line": self._line_of(full[:80]), "type": "server-ssl"}
            for key in ["ciphers", "options", "secure-renegotiation"]:
                m = re.search(rf'{key}\s+(\S+)', body)
                if m:
                    prof[key] = m.group(1)
            self.ssl_profiles.append(prof)

        # net self
        for name, body, full in self._find_all_stanzas(raw, r'net self\s+(/\S+)\s*\{'):
            si = {"name": name, "line": self._line_of(full[:80])}
            for key in ["address", "allow-service", "traffic-group", "vlan"]:
                m = re.search(rf'{key}\s+(\S+)', body)
                if m:
                    si[key] = m.group(1)
            self.self_ips.append(si)

        # net vlan
        for name, body, full in self._find_all_stanzas(raw, r'net vlan\s+(/\S+)\s*\{'):
            vlan = {"name": name, "line": self._line_of(full[:80])}
            tag_m = re.search(r'tag\s+(\d+)', body)
            vlan["tag"] = tag_m.group(1) if tag_m else ""
            intfs = []
            intf_block = self._find_stanza(body, r'interfaces\s*\{')
            if intf_block:
                for iname, ibody, _ in self._find_all_stanzas(intf_block, r'(\S+)\s*\{'):
                    intfs.append(iname)
            vlan["interfaces"] = intfs
            self.vlans.append(vlan)

        # ltm monitor
        for m in re.finditer(r'ltm monitor\s+(\S+)\s+(/\S+)\s*\{', raw):
            mon_type = m.group(1)
            mon_name = m.group(2)
            self.monitors.append({
                "name": mon_name, "type": mon_type,
                "line": self._line_of(m.group(0)),
            })

        # auth user
        for name, body, full in self._find_all_stanzas(raw, r'auth user\s+(\S+)\s*\{'):
            user = {"name": name, "line": self._line_of(full[:80])}
            for key in ["role", "partition-access", "shell"]:
                mk = re.search(rf'{key}\s+(\S+)', body)
                if mk:
                    user[key] = mk.group(1)
            self.users.append(user)

        # sys dns
        dns = self._find_stanza(raw, r'sys dns\s*\{')
        if dns:
            ns_m = re.search(r'name-servers\s*\{([^}]*)\}', dns, re.DOTALL)
            if ns_m:
                self.dns_servers = [s.strip() for s in ns_m.group(1).split() if s.strip()]

        # version detection
        ver_m = re.search(r'#TMSH-VERSION:\s*(\S+)', self.raw)
        if ver_m:
            self.version = ver_m.group(1)

    def _build_system(self):
        s = self.system
        s["Hostname"] = (self.hostname or "(not set)", "")
        s["TMSH Version"] = (self.version or "(unknown)", "")
        s["Platform"] = (self.platform, "")
        s["CIS Benchmark"] = (self.cis_benchmark_name or "(audit files not loaded)", "")
        s["Virtual Servers"] = (str(len(self.virtual_servers)), "")
        s["Pools"] = (str(len(self.pools)), "")
        s["SSL Profiles"] = (str(len(self.ssl_profiles)), "")
        s["Self IPs"] = (str(len(self.self_ips)), "")
        s["VLANs"] = (str(len(self.vlans)), "")
        s["NTP Servers"] = (str(len(self.sys_ntp.get("servers", []))), "")
        s["DNS Servers"] = (str(len(self.dns_servers)), "")
        s["SNMP Communities"] = (str(len(self.sys_snmp.get("communities", {}))), "")
        s["Syslog Hosts"] = (str(len(self.sys_syslog.get("remote_servers", []))), "")
        s["Local Users"] = (str(len(self.users)), "")
        s["Monitors"] = (str(len(self.monitors)), "")

    # ═══════════════════════════════════════════════════════════════════════════
    # CIS catalog from audit files
    # ═══════════════════════════════════════════════════════════════════════════

    def _load_catalog(self):
        tar_path = _find_audits_tar()
        if not tar_path:
            print("[!] audits.tar.gz not found — using built-in CIS titles only.")
            return
        self.audits_tar_path = tar_path
        with tarfile.open(tar_path, "r:*") as tf:
            for level, member in CIS_AUDIT_MEMBERS.items():
                try:
                    f = tf.extractfile(member)
                except KeyError:
                    f = None
                if f is None:
                    print(f"[!] {member} not found inside {tar_path}")
                    continue
                items = _parse_f5_audit(f.read().decode("utf-8", errors="replace"), level)
                for cid, it in items.items():
                    self.catalog.setdefault(cid, it)
                if level == "L1":
                    self.cis_l1_audit_used = os.path.basename(member)
                else:
                    self.cis_l2_audit_used = os.path.basename(member)

    # ═══════════════════════════════════════════════════════════════════════════
    # CIS Benchmark checks
    # ═══════════════════════════════════════════════════════════════════════════

    def _run_cis_checks(self):
        for cid in sorted(CIS_CATALOG, key=_id_key):
            fn = getattr(self, "_cis_" + cid.replace(".", "_"), None)
            if fn is None:
                continue
            try:
                res = fn()
            except Exception as exc:
                res = {"status": "MANUAL", "evidence": f"Check error: {exc}"}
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
        solution = cat.get("solution") or "See the CIS F5 Networks Benchmark for remediation steps."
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
        self.cis_results[cid] = {
            "level": lvl, "title": title, "status": status, "severity": sev if status == "FAIL" else "",
            "evidence": res.get("evidence", "") or ("; ".join(f"{o}: {e}" for o, e, _l, _v in items[:15])
                                                     + (f" … (+{len(items) - 15} more)" if len(items) > 15 else "")),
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

    # ── helpers ──────────────────────────────────────────────────────────────
    def _has(self, pattern: str) -> tuple[bool, int, re.Match | None]:
        for i, line in enumerate(self.lines, 1):
            m = re.search(pattern, line)
            if m:
                return True, i, m
        return False, 0, None

    def _all(self, pattern: str) -> list[tuple[int, str, re.Match]]:
        out = []
        for i, line in enumerate(self.lines, 1):
            m = re.search(pattern, line)
            if m:
                out.append((i, line, m))
        return out

    # ═══════════════════════════════════════════════════════════════════════════
    # Individual CIS checks
    # ═══════════════════════════════════════════════════════════════════════════

    # 1.1.x — Passwords
    def _cis_1_1_1(self):
        return {"status": "MANUAL",
                "evidence": "Cannot verify root password from config — manual review required"}

    def _cis_1_1_2(self):
        return {"status": "MANUAL",
                "evidence": "Cannot verify admin password from config — manual review required"}

    def _cis_1_1_3(self):
        pp = self.auth_password_policy
        if pp.get("policy-enforcement") != "enabled":
            return {"status": "FAIL", "evidence": "Password policy enforcement is not enabled"}
        issues = []
        ml = int(pp.get("minimum-length", "0") or "0")
        if ml < 12:
            issues.append(f"minimum-length={ml} (should be >=12)")
        ru = int(pp.get("required-uppercase", "0") or "0")
        if ru < 1:
            issues.append("required-uppercase < 1")
        rl = int(pp.get("required-lowercase", "0") or "0")
        if rl < 1:
            issues.append("required-lowercase < 1")
        rn = int(pp.get("required-numeric", "0") or "0")
        if rn < 1:
            issues.append("required-numeric < 1")
        rs = int(pp.get("required-special", "0") or "0")
        if rs < 1:
            issues.append("required-special < 1")
        pm = int(pp.get("password-memory", "0") or "0")
        if pm < 24:
            issues.append(f"password-memory={pm} (should be >=24)")
        mlf = int(pp.get("max-login-failures", "0") or "0")
        if mlf == 0 or mlf > 3:
            issues.append(f"max-login-failures={mlf} (should be <=3)")
        if issues:
            return {"status": "FAIL", "evidence": "; ".join(issues)}
        return {"status": "PASS", "evidence": "Password policy meets CIS requirements"}

    # 2.x — Authentication
    def _cis_2_1(self):
        auth_type = self.auth_source.get("type", "")
        if "radius" in auth_type.lower():
            return {"status": "PASS", "evidence": f"Remote auth type: {auth_type}"}
        return {"status": "MANUAL", "evidence": f"Auth source type: {auth_type or '(not set)'} — verify RADIUS is used"}

    def _cis_2_2(self):
        if len(self.auth_radius_servers) >= 2:
            return {"status": "PASS",
                    "evidence": f"{len(self.auth_radius_servers)} RADIUS servers configured"}
        return {"status": "FAIL",
                "evidence": f"Only {len(self.auth_radius_servers)} remote auth server(s) — need at least 2"}

    def _cis_2_3(self):
        role = self.auth_remote_user.get("default-role", "")
        if role.lower() in ("no-access", "none", ""):
            return {"status": "PASS", "evidence": f"Default role for new users: {role or 'no-access'}"}
        return {"status": "FAIL", "evidence": f"Default role: {role} (should be 'no-access')"}

    def _cis_2_4(self):
        role = self.auth_remote_user.get("default-role", "")
        if role.lower() in ("no-access", "none", ""):
            return {"status": "PASS", "evidence": f"External users role: {role or 'no-access'}"}
        return {"status": "FAIL", "evidence": f"External users role: {role} (should be 'no-access')"}

    def _cis_2_5(self):
        part = self.auth_remote_user.get("default-partition", "")
        if part and part.lower() != "all":
            return {"status": "PASS", "evidence": f"External users partition: {part}"}
        if not part:
            return {"status": "MANUAL", "evidence": "default-partition not found — verify manually"}
        return {"status": "FAIL", "evidence": f"External users partition: {part} (should not be 'All')"}

    def _cis_2_6(self):
        rca = self.auth_remote_user.get("remote-console-access", "")
        if rca.lower() == "disabled":
            return {"status": "PASS", "evidence": "Remote console access: disabled"}
        return {"status": "FAIL", "evidence": f"Remote console access: {rca or '(not set)'} (should be 'disabled')"}

    # 3.x — Configuration Utility
    def _cis_3_1(self):
        timeout = self.sys_httpd.get("auth-pam-idle-timeout", "")
        if timeout:
            try:
                val = int(timeout)
                if val <= 600:
                    return {"status": "PASS", "evidence": f"HTTP idle timeout: {val}s"}
                return {"status": "FAIL", "evidence": f"HTTP idle timeout: {val}s (should be <=600)"}
            except ValueError:
                pass
        return {"status": "FAIL", "evidence": "auth-pam-idle-timeout not configured"}

    def _cis_3_2(self):
        proto = self.sys_httpd.get("ssl-protocol", "")
        if proto and re.search(r"TLSv1\.[23]", proto):
            if "SSLv" not in proto and "TLSv1.0" not in proto and "TLSv1.1" not in proto:
                return {"status": "PASS", "evidence": f"SSL protocol: {proto}"}
            return {"status": "FAIL", "evidence": f"SSL protocol allows weak versions: {proto}"}
        if not proto:
            return {"status": "FAIL", "evidence": "ssl-protocol not configured on sys httpd"}
        return {"status": "FAIL", "evidence": f"SSL protocol: {proto} (should be TLSv1.2+)"}

    def _cis_3_3(self):
        allow = self.sys_httpd.get("allow", [])
        if isinstance(allow, str):
            allow = [allow]
        if not allow:
            return {"status": "FAIL", "evidence": "No HTTP access restrictions configured"}
        if "All" in allow or "ALL" in allow or "all" in allow:
            return {"status": "FAIL", "evidence": "HTTP allows ALL addresses"}
        return {"status": "PASS", "evidence": f"HTTP restricted to: {', '.join(allow[:5])}"}

    # 4.x — SSH / CLI
    def _cis_4_1(self):
        banner = self.sys_sshd.get("banner", "")
        if banner.lower() == "enabled":
            return {"status": "PASS", "evidence": "SSH banner: enabled"}
        return {"status": "FAIL", "evidence": f"SSH banner: {banner or 'disabled'}"}

    def _cis_4_2(self):
        timeout = self.sys_sshd.get("inactivity-timeout", "")
        if timeout:
            try:
                val = int(timeout)
                if val <= 600:
                    return {"status": "PASS", "evidence": f"SSH inactivity timeout: {val}s"}
                return {"status": "FAIL", "evidence": f"SSH inactivity timeout: {val}s (should be <=600)"}
            except ValueError:
                pass
        return {"status": "FAIL", "evidence": "SSH inactivity-timeout not configured"}

    def _cis_4_3(self):
        idle = self.sys_global.get("console-inactivity-timeout", "")
        tmsh_idle = self.sys_db.get("systemauth.idletimeout", "")
        val = tmsh_idle or idle
        if val:
            try:
                v = int(val)
                if v <= 600:
                    return {"status": "PASS", "evidence": f"tmsh idle timeout: {v}s"}
                return {"status": "FAIL", "evidence": f"tmsh idle timeout: {v}s (should be <=600)"}
            except ValueError:
                pass
        return {"status": "MANUAL", "evidence": "tmsh idle timeout not found in config"}

    def _cis_4_4(self):
        timeout = self.sys_global.get("console-inactivity-timeout", "")
        if timeout:
            try:
                val = int(timeout)
                if val <= 600:
                    return {"status": "PASS", "evidence": f"Console inactivity timeout: {val}s"}
                return {"status": "FAIL", "evidence": f"Console inactivity timeout: {val}s (should be <=600)"}
            except ValueError:
                pass
        return {"status": "MANUAL", "evidence": "console-inactivity-timeout not found in config"}

    def _cis_4_5(self):
        include = self.sys_sshd.get("include", "")
        ciphers = self.sys_sshd.get("ciphers", "")
        cipher_str = ciphers or include
        weak = {"3des-cbc", "blowfish-cbc", "cast128-cbc", "arcfour", "arcfour128", "arcfour256"}
        if cipher_str:
            found_weak = [c for c in cipher_str.split(",") if c.strip().lower() in weak]
            if found_weak:
                return {"status": "FAIL", "evidence": f"Weak SSH ciphers: {', '.join(found_weak)}"}
            return {"status": "PASS", "evidence": f"SSH ciphers: {cipher_str[:80]}"}
        return {"status": "MANUAL", "evidence": "SSH cipher configuration not found — using defaults"}

    def _cis_4_6(self):
        macs = self.sys_sshd.get("macs", "")
        include = self.sys_sshd.get("include", "")
        mac_str = macs or include
        weak = {"hmac-md5", "hmac-sha1", "hmac-md5-96", "hmac-sha1-96"}
        if mac_str:
            found_weak = [m for m in mac_str.split(",") if m.strip().lower() in weak]
            if found_weak:
                return {"status": "FAIL", "evidence": f"Weak SSH MACs: {', '.join(found_weak)}"}
            return {"status": "PASS", "evidence": f"SSH MACs: {mac_str[:80]}"}
        return {"status": "MANUAL", "evidence": "SSH MAC configuration not found — using defaults"}

    def _cis_4_7(self):
        kex = self.sys_sshd.get("kex", "")
        include = self.sys_sshd.get("include", "")
        kex_str = kex or include
        weak = {"diffie-hellman-group1-sha1", "diffie-hellman-group-exchange-sha1"}
        if kex_str:
            found_weak = [k for k in kex_str.split(",") if k.strip().lower() in weak]
            if found_weak:
                return {"status": "FAIL", "evidence": f"Weak SSH KEX: {', '.join(found_weak)}"}
            return {"status": "PASS", "evidence": f"SSH KEX: {kex_str[:80]}"}
        return {"status": "MANUAL", "evidence": "SSH KEX configuration not found — using defaults"}

    def _cis_4_8(self):
        allow = self.sys_sshd.get("allow", [])
        if isinstance(allow, str):
            allow = [allow]
        if not allow:
            return {"status": "FAIL", "evidence": "No SSH access restrictions configured"}
        if "All" in allow or "ALL" in allow or "all" in allow:
            return {"status": "FAIL", "evidence": "SSH allows ALL addresses"}
        return {"status": "PASS", "evidence": f"SSH restricted to: {', '.join(allow[:5])}"}

    # 5.x — Services/NTP
    def _cis_5_1(self):
        servers = self.sys_ntp.get("servers", [])
        if len(servers) >= 2:
            return {"status": "PASS", "evidence": f"{len(servers)} NTP servers: {', '.join(servers[:5])}"}
        if len(servers) == 1:
            return {"status": "FAIL", "evidence": f"Only 1 NTP server: {servers[0]} — need at least 2"}
        return {"status": "FAIL", "evidence": "No NTP servers configured"}

    def _cis_5_2(self):
        etag = self.sys_httpd.get("include", "")
        ok, _, _ = self._has(r'FileETag\s+MTime\s+Size')
        if ok or "FileETag" in etag:
            return {"status": "PASS", "evidence": "FileETag configured to exclude inode"}
        return {"status": "MANUAL", "evidence": "FileETag not found — verify inode exclusion manually"}

    def _cis_5_3(self):
        items = []
        for si in self.self_ips:
            allow = si.get("allow-service", "")
            if allow.lower() in ("all", "default"):
                items.append((si["name"], f"allow-service: {allow}", si["line"]))
        if items:
            return {"status": "FAIL", "items": items}
        if not self.self_ips:
            return {"status": "NA", "evidence": "No self IPs configured"}
        return {"status": "PASS", "evidence": "All self IPs have restricted port lockdown"}

    def _cis_5_4(self):
        return {"status": "MANUAL",
                "evidence": "Review enabled services — disable any not required for operations"}

    # 6.x — Monitoring/SNMP
    def _cis_6_1(self):
        addrs = self.sys_snmp.get("allowed_addresses", [])
        if not addrs:
            return {"status": "FAIL", "evidence": "No SNMP allowed-addresses restrictions configured"}
        if "ALL" in addrs or "all" in addrs or "0.0.0.0/0" in addrs:
            return {"status": "FAIL", "evidence": "SNMP allowed-addresses includes ALL"}
        return {"status": "PASS", "evidence": f"SNMP restricted to: {', '.join(addrs[:5])}"}

    def _cis_6_2(self):
        v3_users = self.sys_snmp.get("v3_users", [])
        communities = self.sys_snmp.get("communities", {})
        if v3_users and not communities:
            return {"status": "PASS", "evidence": f"SNMPv3 configured with {len(v3_users)} user(s), no v1/v2 communities"}
        if communities:
            return {"status": "FAIL",
                    "evidence": f"SNMP v1/v2 communities exist: {', '.join(list(communities.values())[:5])}"}
        if not v3_users:
            return {"status": "FAIL", "evidence": "No SNMP v3 users configured"}
        return {"status": "PASS", "evidence": "SNMPv3 configured"}

    def _cis_6_3(self):
        return {"status": "MANUAL",
                "evidence": "Verify log file permissions restrict access to authorized personnel only"}

    def _cis_6_4(self):
        mcp_val = self.sys_db.get("config.auditing", "")
        if mcp_val.lower() == "enable" or mcp_val.lower() == "enabled":
            return {"status": "PASS", "evidence": f"config.auditing: {mcp_val}"}
        ok, ln, _ = self._has(r'config\.auditing.*enable')
        if ok:
            return {"status": "PASS", "evidence": "Audit logging for MCP is enabled", "line": ln}
        return {"status": "MANUAL", "evidence": "config.auditing not found — verify MCP audit logging manually"}

    def _cis_6_5(self):
        servers = self.sys_syslog.get("remote_servers", [])
        if servers:
            hosts = [s.get("host", "") for s in servers]
            return {"status": "PASS", "evidence": f"Syslog servers: {', '.join(hosts[:5])}"}
        return {"status": "FAIL", "evidence": "No remote syslog servers configured"}

    # ═══════════════════════════════════════════════════════════════════════════
    # Native (non-CIS) checks
    # ═══════════════════════════════════════════════════════════════════════════
    def _check_native(self):
        self._check_ssl_profiles()
        self._check_virtual_servers()
        self._check_self_ips()
        self._check_snmp_communities()
        self._check_vlans()
        self._check_monitors()

    def _check_ssl_profiles(self):
        for prof in self.ssl_profiles:
            ciphers = prof.get("ciphers", "")
            if ciphers:
                for weak in WEAK_SSL_CIPHERS:
                    if weak in ciphers.lower():
                        self._issue("HIGH", "Weak SSL/TLS Profile", "",
                                    f"SSL profile {prof['name']}",
                                    f"SSL profile '{prof['name']}' includes weak cipher: {weak}.",
                                    "Remove weak ciphers. Use HIGH:!aNULL:!MD5:!3DES:!RC4.",
                                    line=prof["line"])
                        break
            opts = prof.get("options", [])
            if isinstance(opts, list):
                has_tls10 = not any("no-tlsv1.0" in o or "no-tlsv1 " in o or o == "no-tlsv1" for o in opts)
                has_tls11 = not any("no-tlsv1.1" in o for o in opts)
                if has_tls10 or has_tls11:
                    pass  # covered by cipher check

    def _check_virtual_servers(self):
        for vs in self.virtual_servers:
            pool = vs.get("pool", "")
            if not pool:
                self._issue("LOW", "Virtual Server No Pool", "",
                            f"VS {vs['name']}",
                            f"Virtual server '{vs['name']}' has no pool assigned.",
                            "Assign a pool or remove unused virtual server.",
                            line=vs["line"])

    def _check_self_ips(self):
        for si in self.self_ips:
            allow = si.get("allow-service", "")
            if allow.lower() == "all":
                self._issue("HIGH", "Self IP Allow All", "",
                            f"Self IP {si['name']}",
                            f"Self IP '{si['name']}' has allow-service set to 'all'.",
                            "Restrict to 'none' or specific services.",
                            line=si["line"])

    def _check_snmp_communities(self):
        for name, comm in self.sys_snmp.get("communities", {}).items():
            if comm.lower() in ("public", "private", "community"):
                self._issue("CRITICAL", "Default SNMP Community", "",
                            f"SNMP community {name}",
                            f"Default SNMP community string '{comm}' is configured.",
                            "Remove default communities and use SNMPv3.",
                            vuln_id=53)

    def _check_vlans(self):
        for vlan in self.vlans:
            if not vlan.get("tag"):
                self._issue("LOW", "VLAN No Tag", "",
                            f"VLAN {vlan['name']}",
                            f"VLAN '{vlan['name']}' has no tag configured.",
                            "Assign a VLAN tag.",
                            line=vlan["line"])

    def _check_monitors(self):
        for mon in self.monitors:
            if mon["type"].lower() in ("http", "tcp", "udp") and "https" not in mon["type"].lower():
                self._issue("LOW", "Unencrypted Monitor", "",
                            f"Monitor {mon['name']}",
                            f"Monitor '{mon['name']}' uses unencrypted {mon['type']}.",
                            "Use HTTPS monitors where possible.",
                            line=mon["line"])


# ═══════════════════════════════════════════════════════════════════════════════
# Excel Reporter
# ═══════════════════════════════════════════════════════════════════════════════

C = {
    "hdr_bg": "1B3A5C", "hdr_fg": "FFFFFF",
    "alt_row": "EDF2F9", "disabled": "999999",
    "allow": "006100", "allow_l": "C6EFCE",
    "deny": "9C0006", "deny_l": "FFC7CE",
    "info": "595959", "info_l": "F2F2F2",
}

THIN = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)

def _fill(c): return PatternFill(start_color=c, end_color=c, fill_type="solid")
def _font(**kw): return Font(name="Calibri", size=kw.pop("size", 10), **kw)
def _align(h="left", wrap=True): return Alignment(horizontal=h, vertical="center", wrap_text=wrap)


class ExcelReporter:
    STATUS_COLORS = {
        "PASS": ("006100", "C6EFCE"), "FAIL": ("9C0006", "FFC7CE"),
        "MANUAL": ("9C6500", "FFEB9C"), "NA": ("595959", "F2F2F2"),
        "VERIFY": ("17375E", "D6E4F0"),
    }
    SEV_COLORS = {
        "CRITICAL": ("FFFFFF", "7B2D26"), "HIGH": ("9C0006", "FFC7CE"),
        "MEDIUM": ("9C6500", "FFEB9C"), "LOW": ("17375E", "D6E4F0"),
        "INFO": ("595959", "F2F2F2"),
    }
    SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}

    def __init__(self, parser: F5Parser, output_path: str):
        self.p = parser
        self.output_path = output_path
        self.wb = openpyxl.Workbook()
        self.wb.remove(self.wb.active)
        self._vulns = _find_vulns_file()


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
        self._sheet_summary()
        self._sheet_system()
        self._sheet_cis_status()
        self._sheet_virtual_servers()
        self._sheet_pools()
        self._sheet_ssl_profiles()
        self._sheet_self_ips()
        self._sheet_vlans()
        self._sheet_issues()
        self._sheet_export()
        self._sheet_cis_controls_mapping()
        self._sheet_pci_dss_mapping()
        self._sheet_scf_mapping()
        self._sheet_pci_detail()
        self.wb.save(self.output_path)
        print(f"[+] Report saved: {self.output_path}")
        print(f"    CIS checks: {len(self.p.cis_results)} | Issues: {len(self.p.issues)}")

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

    # ── Summary ──────────────────────────────────────────────────────────────
    def _sheet_summary(self):
        ws = self.wb.create_sheet("Summary", 0)
        ws.sheet_view.showGridLines = False
        ws.merge_cells("A1:F1")
        c = ws["A1"]
        c.value = "F5 BIG-IP — Configuration Security Report"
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
        kv("TMSH Version", p.version or "(unknown)")
        kv("Platform", p.platform)
        kv("CIS Benchmark", p.cis_benchmark_name)
        kv("Virtual Servers", len(p.virtual_servers))
        kv("Pools", len(p.pools))
        kv("SSL Profiles", len(p.ssl_profiles))
        kv("Self IPs", len(p.self_ips))
        kv("VLANs", len(p.vlans))
        kv("NTP Servers", len(p.sys_ntp.get("servers", [])))
        kv("DNS Servers", len(p.dns_servers))
        kv("SNMP Communities", len(p.sys_snmp.get("communities", {})))
        kv("Syslog Hosts", len(p.sys_syslog.get("remote_servers", [])))
        kv("Local Users", len(p.users))
        row += 1

        section_header("CIS BENCHMARK RESULTS")
        self._hdr(ws, ["Status", "L1", "L2", "Total"], row=row)
        row += 1
        status_label = {"PASS": "PASS", "FAIL": "FAIL", "MANUAL": "MANUAL", "NA": "N/A"}
        for st in ("PASS", "FAIL", "MANUAL", "NA"):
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
        scored = [r for r in p.cis_results.values() if r["status"] in ("PASS", "FAIL")]
        passed = sum(1 for r in scored if r["status"] == "PASS")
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

    # ── System Configuration ──────────────────────────────────────────────────
    def _sheet_system(self):
        ws = self.wb.create_sheet("System Configuration")
        ws.sheet_view.showGridLines = False
        self._hdr(ws, ["Setting", "Value"])
        ws.freeze_panes = "A2"
        row = 2
        for label, (value, ln) in self.p.system.items():
            bg = self._row_fill(row)
            for col, val in enumerate([label, value], 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font(bold=(col == 1))
                c.alignment = _align("center" if col == 2 else "left")
                if bg:
                    c.fill = _fill(bg)
            row += 1
        self._set_widths(ws, [30, 60])

    # ── CIS Benchmark Status ──────────────────────────────────────────────────
    def _sheet_cis_status(self):
        ws = self.wb.create_sheet("CIS Benchmark")
        ws.sheet_view.showGridLines = False
        headers = ["CIS ID", "Level", "Recommendation", "Status", "Severity", "Evidence",
                   "Objects Failing", "Vuln", "CIS v8", "PCI DSS", "SCF"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
        status_label = {"PASS": "PASS", "FAIL": "FAIL", "MANUAL": "MANUAL", "NA": "N/A"}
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
            vals = [cid, r["level"], r["title"], status_label.get(r["status"], r["status"]),
                    r["severity"], r["evidence"], r["count"] or "",
                    vuln_txt, _cis_label(cis_ids), _pci_label(pci_ids), _scf_label(scf_ids)]
            bg = self._row_fill(r_i)
            for c_i, v in enumerate(vals, 1):
                c = ws.cell(row=r_i, column=c_i, value=v)
                c.border = THIN
                c.alignment = _align("center" if c_i in (1, 2, 4, 5, 7) else "left")
                c.font = _font(bold=c_i == 1)
                if c_i == 4:
                    fg, sbg = self.STATUS_COLORS.get(r["status"], ("595959", "F2F2F2"))
                    c.fill = _fill(sbg); c.font = _font(bold=True, color=fg)
                elif c_i == 5 and r["severity"]:
                    fg, sbg = self.SEV_COLORS.get(r["severity"], ("595959", "F2F2F2"))
                    c.fill = _fill(sbg); c.font = _font(bold=True, color=fg)
                elif bg:
                    c.fill = _fill(bg)
            ws.row_dimensions[r_i].height = 45
        self._set_widths(ws, [12, 7, 55, 13, 11, 70, 9, 34, 16, 18, 18])

    # ── Virtual Servers ──────────────────────────────────────────────────────
    def _sheet_virtual_servers(self):
        ws = self.wb.create_sheet("Virtual Servers")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Destination", "Protocol", "Pool", "Profiles", "Persistence",
                   "iRules", "SNAT", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for i, vs in enumerate(self.p.virtual_servers, 1):
            row = i + 1
            bg = self._row_fill(row)
            profs = ", ".join(p["name"] for p in vs.get("profiles", []))
            rules = ", ".join(vs.get("rules", []))
            vals = [vs["name"], vs.get("destination", ""), vs.get("ip-protocol", ""),
                    vs.get("pool", ""), profs, vs.get("persist", ""),
                    rules, vs.get("source-address-translation", ""), vs.get("line", "")]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col == 9 else "left")
                if bg:
                    c.fill = _fill(bg)
        self._set_widths(ws, [30, 30, 10, 30, 40, 20, 30, 15, 7])

    # ── Pools ────────────────────────────────────────────────────────────────
    def _sheet_pools(self):
        ws = self.wb.create_sheet("Pools")
        ws.sheet_view.showGridLines = False
        headers = ["Pool Name", "Monitor", "LB Mode", "Members", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for i, pool in enumerate(self.p.pools, 1):
            row = i + 1
            bg = self._row_fill(row)
            members = ", ".join(m["name"] for m in pool.get("members", []))
            vals = [pool["name"], pool.get("monitor", ""), pool.get("lb_mode", ""),
                    members, pool.get("line", "")]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col == 5 else "left")
                if bg:
                    c.fill = _fill(bg)
        self._set_widths(ws, [30, 20, 20, 60, 7])

    # ── SSL Profiles ─────────────────────────────────────────────────────────
    def _sheet_ssl_profiles(self):
        ws = self.wb.create_sheet("SSL Profiles")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Type", "Cert", "Key", "Ciphers", "Options", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for i, prof in enumerate(self.p.ssl_profiles, 1):
            row = i + 1
            bg = self._row_fill(row)
            opts = prof.get("options", "")
            if isinstance(opts, list):
                opts = ", ".join(opts)
            vals = [prof["name"], prof.get("type", ""), prof.get("cert", ""),
                    prof.get("key", ""), prof.get("ciphers", ""), opts, prof.get("line", "")]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col == 7 else "left")
                if bg:
                    c.fill = _fill(bg)
        self._set_widths(ws, [30, 12, 30, 30, 50, 40, 7])

    # ── Self IPs ─────────────────────────────────────────────────────────────
    def _sheet_self_ips(self):
        ws = self.wb.create_sheet("Self IPs")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Address", "Allow Service", "Traffic Group", "VLAN", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for i, si in enumerate(self.p.self_ips, 1):
            row = i + 1
            bg = self._row_fill(row)
            vals = [si["name"], si.get("address", ""), si.get("allow-service", ""),
                    si.get("traffic-group", ""), si.get("vlan", ""), si.get("line", "")]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (3, 6) else "left")
                if bg:
                    c.fill = _fill(bg)
        self._set_widths(ws, [30, 25, 15, 30, 30, 7])

    # ── VLANs ────────────────────────────────────────────────────────────────
    def _sheet_vlans(self):
        ws = self.wb.create_sheet("VLANs")
        ws.sheet_view.showGridLines = False
        headers = ["Name", "Tag", "Interfaces", "Line"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for i, vlan in enumerate(self.p.vlans, 1):
            row = i + 1
            bg = self._row_fill(row)
            vals = [vlan["name"], vlan.get("tag", ""),
                    ", ".join(vlan.get("interfaces", [])), vlan.get("line", "")]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (2, 4) else "left")
                if bg:
                    c.fill = _fill(bg)
        self._set_widths(ws, [30, 10, 30, 7])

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
                else:
                    c.font = _font()
                    c.alignment = _align()
                    if row_bg:
                        c.fill = _fill(row_bg)
            ws.row_dimensions[row].height = 48
        self._set_widths(ws, [5, 10, 11, 13, 30, 24, 30, 10,
                              16, 14, 16, 16, 50, 50, 40, 20, 24, 30, 20])

    # ── Export ───────────────────────────────────────────────────────────────
    def _sheet_export(self):
        ws = self.wb.create_sheet("Export")
        ws.sheet_view.showGridLines = False
        headers = ["#", "Severity", "Category", "Object", "CIS Benchmark",
                   "CIS v8", "PCI DSS", "SCF", "Description", "Recommendation", "Vuln"]
        self._hdr(ws, headers)
        ws.freeze_panes = "A2"
        for idx, iss in enumerate(self._sorted_issues(), 1):
            row = idx + 1
            vuln = self._vulns.get(iss.get("vuln_id", 0) or 0, "") if iss.get("vuln_id") else ""
            vals = [idx, iss["severity"], iss["category"], iss["rule_name"],
                    iss.get("cis_benchmark", ""), iss.get("cis_controls", ""),
                    iss.get("pci_dss", ""), iss.get("scf", ""),
                    iss["description"], iss["recommendation"], vuln]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row=row, column=col, value=val)
                c.border = THIN; c.font = _font()
                c.alignment = _align("center" if col in (1, 2) else "left")
        self._set_widths(ws, [5, 11, 24, 30, 14, 16, 16, 16, 50, 50, 30])

    # ── CIS Controls Mapping ─────────────────────────────────────────────────
    def _sheet_cis_controls_mapping(self):
        ws = self.wb.create_sheet("CIS Controls Mapping")
        ws.sheet_view.showGridLines = False
        ws.merge_cells("A1:F1")
        t = ws["A1"]
        t.value = "CIS Controls v8 — Issue Mapping"
        t.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
        t.fill = _fill("17375E")
        t.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 36

        from collections import defaultdict as _dd
        issues_for_ctrl: dict[str, list[dict]] = _dd(list)
        for iss in self.p.issues:
            for cid in iss.get("cis_ids", []):
                issues_for_ctrl[cid].append(iss)

        row = 3
        self._hdr(ws, ["CIS Control", "Severity", "Category", "Object", "Description"], row=row)
        row += 1
        for ctrl in sorted(issues_for_ctrl, key=lambda x: [int(p) for p in x.split(".")]):
            first = True
            for iss in issues_for_ctrl[ctrl]:
                bg = self._row_fill(row)
                vals = [ctrl if first else "", iss["severity"], iss["category"],
                        iss["rule_name"], iss["description"]]
                for col, val in enumerate(vals, 1):
                    c = ws.cell(row=row, column=col, value=val)
                    c.border = THIN; c.font = _font(bold=col == 1)
                    c.alignment = _align("center" if col in (1, 2) else "left")
                    if bg:
                        c.fill = _fill(bg)
                first = False
                row += 1
        self._set_widths(ws, [14, 11, 24, 30, 60])

    # ── PCI DSS Mapping ──────────────────────────────────────────────────────
    def _sheet_pci_dss_mapping(self):
        ws = self.wb.create_sheet("PCI DSS Mapping")
        ws.sheet_view.showGridLines = False
        ws.merge_cells("A1:F1")
        t = ws["A1"]
        t.value = "PCI DSS v4.0 — Issue Mapping"
        t.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
        t.fill = _fill("7B2D8B")
        t.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 36

        from collections import defaultdict as _dd
        issues_for_pci: dict[str, list[dict]] = _dd(list)
        for iss in self.p.issues:
            for pid in iss.get("pci_ids", []):
                issues_for_pci[pid].append(iss)

        row = 3
        self._hdr(ws, ["PCI DSS Req", "Severity", "Category", "Object", "Description"], row=row)
        row += 1
        for req in sorted(issues_for_pci, key=lambda x: [int(p) for p in x.split(".")]):
            first = True
            for iss in issues_for_pci[req]:
                bg = self._row_fill(row)
                vals = [req if first else "", iss["severity"], iss["category"],
                        iss["rule_name"], iss["description"]]
                for col, val in enumerate(vals, 1):
                    c = ws.cell(row=row, column=col, value=val)
                    c.border = THIN; c.font = _font(bold=col == 1)
                    c.alignment = _align("center" if col in (1, 2) else "left")
                    if bg:
                        c.fill = _fill(bg)
                first = False
                row += 1
        self._set_widths(ws, [14, 11, 24, 30, 60])

    # ── SCF Mapping ──────────────────────────────────────────────────────────
    def _sheet_scf_mapping(self):
        ws = self.wb.create_sheet("SCF Mapping")
        ws.sheet_view.showGridLines = False
        ws.merge_cells("A1:F1")
        t = ws["A1"]
        t.value = "SCF 2026.3 — Issue Mapping"
        t.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
        t.fill = _fill("1A5C3A")
        t.alignment = _align("center", wrap=False)
        ws.row_dimensions[1].height = 36

        from collections import defaultdict as _dd
        issues_for_scf: dict[str, list[dict]] = _dd(list)
        for iss in self.p.issues:
            for sid in iss.get("scf_ids", []):
                issues_for_scf[sid].append(iss)

        def _scf_sort_key(x: str):
            parts = re.split(r"[-.]", x)
            out = [parts[0]]
            for p in parts[1:]:
                try:
                    out.append((0, int(p)))
                except ValueError:
                    out.append((1, p))
            return out

        row = 3
        self._hdr(ws, ["SCF Control", "Severity", "Category", "Object", "Description"], row=row)
        row += 1
        for ctrl in sorted(issues_for_scf, key=_scf_sort_key):
            first = True
            for iss in issues_for_scf[ctrl]:
                bg = self._row_fill(row)
                vals = [ctrl if first else "", iss["severity"], iss["category"],
                        iss["rule_name"], iss["description"]]
                for col, val in enumerate(vals, 1):
                    c = ws.cell(row=row, column=col, value=val)
                    c.border = THIN; c.font = _font(bold=col == 1)
                    c.alignment = _align("center" if col in (1, 2) else "left")
                    if bg:
                        c.fill = _fill(bg)
                first = False
                row += 1
        self._set_widths(ws, [14, 11, 24, 30, 60])


# ═══════════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════════

def _looks_like_f5_config(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(200_000)
    except OSError:
        return False
    return bool(re.search(r'(?m)^(ltm|net|sys|gtm|apm|asm|afm)\s+(virtual|pool|node|self|global-settings|dns|route|vlan|httpd|sshd|ntp|snmp|syslog)\s+', sample))


def _run_one(config_file: str, output_path: str):
    print(f"[*] Parsing: {config_file}")
    try:
        parser = F5Parser(config_file)
        parser.parse()
    except SystemExit as exc:
        print(f"[!] Skipped {config_file}: {exc}")
        return None
    sev_counts: dict[str, int] = defaultdict(int)
    for iss in parser.issues:
        sev_counts[iss["severity"]] += 1
    print(f"[+] Loaded {len(parser.lines)} line(s) from {parser.source_label}")
    print(f"      Virtual Servers: {len(parser.virtual_servers)}   Pools: {len(parser.pools)}")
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
    _SKIP_EXT = {".xlsx", ".xls", ".pyc", ".zip", ".tar", ".gz", ".py", ".json", ".csv", ".pdf"}
    walk = os.walk(directory) if recursive else [(directory, [], sorted(os.listdir(directory)))]
    configs = []
    for root, _dirs, files in walk:
        for fname in sorted(files):
            path = os.path.join(root, fname)
            if fname.startswith(".") or not os.path.isfile(path):
                continue
            if os.path.splitext(fname)[1].lower() in _SKIP_EXT:
                continue
            if _looks_like_f5_config(path):
                configs.append(path)
    if not configs:
        sys.exit(f"No F5 BIG-IP configuration files found under {directory}")
    print(f"[*] Found {len(configs)} F5 BIG-IP config file(s) under {directory}")
    for cfg in configs:
        out_dir = output_dir or os.path.dirname(cfg) or "."
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(os.path.basename(cfg))[0]
        _run_one(cfg, os.path.join(out_dir, f"{stem}_analysis.xlsx"))
        print()


def main():
    ap = argparse.ArgumentParser(
        description="F5 BIG-IP Config Analyzer — CIS Benchmark, CIS Controls v8.1, "
                    "PCI DSS v4.0.1, SCF — outputs Excel report(s)",
    )
    ap.add_argument("config",
                     help="F5 BIG-IP config file (bigip.conf / tmsh list), or a directory (batch mode).")
    ap.add_argument("-o", "--output", default=None,
                     help="Output Excel file (default: <config-stem>_analysis.xlsx).")
    ap.add_argument("--output-dir", default=None,
                     help="Batch mode: directory for the *_analysis.xlsx reports.")
    ap.add_argument("--recursive", action="store_true",
                     help="Batch mode: also scan subdirectories.")
    args = ap.parse_args()
    if os.path.isdir(args.config):
        _run_batch(args.config, args.output_dir, args.recursive)
        return
    output_path = args.output or f"{os.path.splitext(os.path.basename(args.config))[0]}_analysis.xlsx"
    if _run_one(args.config, output_path) is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
