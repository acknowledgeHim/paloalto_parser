#!/usr/bin/env python3
"""
Unified Network Device Configuration Analyzer
==============================================
Auto-detects the device type from one or more configuration files (or a
zip / directory of configs) and routes each to the appropriate analyzer,
producing an Excel security-audit report per config.

Supported platforms:
  - Palo Alto PAN-OS        (XML running-config / Panorama export)
  - Fortinet FortiGate      (FortiOS show full-configuration)
  - Check Point Gaia        (clish save configuration)
  - Cisco IOS / IOS-XE      (show running-config)
  - Cisco ASA               (show running-config)
  - Cisco NX-OS             (show running-config)
  - Juniper JunOS           (show configuration / display set)
  - HPE Aruba CX            (show running-config)
  - F5 BIG-IP               (bigip.conf / tmsh list)

Usage:
  python analyze.py firewall.conf
  python analyze.py firewall.conf -o report.xlsx
  python analyze.py configs/                     # directory of configs
  python analyze.py configs.zip                  # zip archive
  python analyze.py configs.zip -o output_dir/   # output to specific dir
"""

import os
import re
import sys
import zipfile
import shutil
import argparse
import tempfile
from pathlib import Path

SKIP_EXT = {".xlsx", ".xls", ".pyc", ".zip", ".tar", ".gz", ".tgz",
             ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".exe", ".dll",
             ".so", ".bin", ".pcap", ".pcapng", ".bak", ".old"}


# ── Platform detection ───────────────────────────────────────────────────────

def _read_sample(path: str, size: int = 200_000) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read(size)
    except (OSError, UnicodeDecodeError):
        return ""


_ANSI_CSI_RE = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')


def detect_platform(path: str) -> str | None:
    """Return a platform tag or None if unrecognised.

    Order matters: more-specific signatures are tested first so that
    an ASA config (which also has 'interface' and 'hostname') isn't
    misidentified as IOS, and a NX-OS config isn't confused with IOS.
    """
    sample = _read_sample(path)
    if not sample.strip():
        return None

    # ── Palo Alto (XML) ──────────────────────────────────────────────────
    if re.search(r'<config\s|<devices>|<entry\s+name=', sample):
        return "paloalto"

    # ── FortiGate ────────────────────────────────────────────────────────
    if "#config-version=FG" in sample:
        return "fortigate"
    if (re.search(r'(?m)^\s*config system (global|interface)\s*$', sample)
            and re.search(r'(?m)^\s*(next|end)\s*$', sample)):
        return "fortigate"

    # ── Juniper JunOS (hierarchical or set format) ───────────────────────
    if re.search(r'(?m)^(system|security|interfaces|protocols|routing-options)\s*\{', sample):
        return "juniper"
    if re.search(r'(?m)^set\s+(system|security|interfaces|protocols)\s+', sample):
        junos_set_count = len(re.findall(
            r'(?m)^set\s+(system|security|interfaces|protocols|routing-options|firewall)\s+', sample))
        if junos_set_count >= 5:
            return "juniper"

    # ── F5 BIG-IP (tmsh / bigip.conf stanzas) ───────────────────────────
    if re.search(r'(?m)^(ltm|net|sys|gtm|apm|asm|afm)\s+(virtual|pool|node|self|global-settings|dns|route|vlan)\s+', sample):
        return "f5"

    # ── Check Point Gaia clish ───────────────────────────────────────────
    clean = _ANSI_CSI_RE.sub("", sample)
    if len(re.findall(r'(?m)^\s*(?:set|add|delete)\s+\S', clean)) >= 3:
        chkp_tokens = len(re.findall(
            r'(?m)^\s*(?:set|add)\s+(?:interface|hostname|static-route|'
            r'dns|ntp|snmp|syslog|inactivity-timeout|user|RulebaseAction)\b', clean))
        if chkp_tokens >= 2:
            return "checkpoint"

    # ── Cisco ASA (must check before IOS — ASA also has hostname/interface) ──
    if re.search(r'(?m)^ASA Version\s+\d+', sample):
        return "cisco_asa"
    if (re.search(r'(?m)^(names|ftp mode passive)\s*$', sample)
            and re.search(r'(?m)^interface\s+(Ethernet|GigabitEthernet|Management|Port-channel|Redundant)', sample)
            and re.search(r'(?m)^\s*nameif\s+\S+', sample)):
        return "cisco_asa"
    if re.search(r'(?m)^\s*security-level\s+\d+', sample) and re.search(r'(?m)^access-list\s+\S+\s+extended\s+', sample):
        return "cisco_asa"

    # ── Cisco NX-OS (must check before IOS — NX-OS also has 'version' and 'interface') ──
    if re.search(r'(?m)^!Command:\s+show running-config', sample):
        return "cisco_nxos"
    if re.search(r'(?m)^feature\s+\S+', sample):
        feat_count = len(re.findall(r'(?m)^feature\s+\S+', sample))
        if feat_count >= 2:
            return "cisco_nxos"
    if re.search(r'(?m)^boot nxos', sample):
        return "cisco_nxos"
    if re.search(r'(?m)^version\s+\d+\.\d+\(\d+\)', sample):
        return "cisco_nxos"

    # ── Aruba CX (must check before IOS — some overlap) ─────────────────
    if re.search(r'(?m)^(ntp enable|ssh server\s|https-server\s|user-group\s)', sample):
        aruba_hits = len(re.findall(
            r'(?m)^(ntp enable|ntp server|ssh server|https-server|'
            r'user-group|spanning-tree|interface\s+\d+/\d+/\d+|'
            r'password complexity|aaa authentication)', sample))
        if aruba_hits >= 3:
            return "aruba_cx"

    # ── Cisco IOS / IOS-XE (broadest match — last among Cisco platforms) ──
    has_version = bool(re.search(r'(?m)^version\s+\d+\.\d+', sample))
    has_hostname = bool(re.search(r'(?m)^hostname\s+\S+', sample))
    has_interface = bool(re.search(
        r'(?m)^interface\s+(GigabitEthernet|FastEthernet|Ethernet|Loopback|'
        r'Vlan|Serial|Tunnel|Port-channel|BDI|TenGigabitEthernet|TwentyFiveGigE)',
        sample))
    has_end = bool(re.search(r'(?m)^end\s*$', sample))
    if (has_version or has_hostname) and (has_interface or has_end):
        return "cisco_ios"

    return None


# ── Analyzer dispatch ────────────────────────────────────────────────────────

PLATFORM_NAMES = {
    "paloalto":   "Palo Alto PAN-OS",
    "fortigate":  "Fortinet FortiGate",
    "checkpoint":  "Check Point Gaia",
    "cisco_ios":   "Cisco IOS / IOS-XE",
    "cisco_asa":   "Cisco ASA",
    "cisco_nxos":  "Cisco NX-OS",
    "juniper":     "Juniper JunOS",
    "aruba_cx":    "HPE Aruba CX",
    "f5":          "F5 BIG-IP",
}


def _import_analyzer(platform: str):
    """Lazy-import the platform analyzer module. Returns (module, run_func)
    where run_func(config_path, output_path) runs the analysis."""
    if platform == "paloalto":
        import pa_analyzer
        return pa_analyzer, _make_runner_pa(pa_analyzer)
    elif platform == "fortigate":
        import fortigate_analyzer
        return fortigate_analyzer, _make_runner_fortigate(fortigate_analyzer)
    elif platform == "checkpoint":
        import checkpoint_analyzer
        return checkpoint_analyzer, _make_runner_checkpoint(checkpoint_analyzer)
    elif platform == "cisco_ios":
        import cisco_ios_analyzer
        return cisco_ios_analyzer, _make_runner_ios(cisco_ios_analyzer)
    elif platform == "cisco_asa":
        import cisco_asa_analyzer
        return cisco_asa_analyzer, _make_runner_generic(cisco_asa_analyzer, "ASAParser")
    elif platform == "cisco_nxos":
        import cisco_nxos_analyzer
        return cisco_nxos_analyzer, _make_runner_generic(cisco_nxos_analyzer, "NXOSParser")
    elif platform == "juniper":
        import juniper_junos_analyzer
        return juniper_junos_analyzer, _make_runner_generic(juniper_junos_analyzer, "JunosParser")
    elif platform == "aruba_cx":
        import aruba_cx_analyzer
        return aruba_cx_analyzer, _make_runner_aruba(aruba_cx_analyzer)
    elif platform == "f5":
        import f5_bigip_analyzer
        return f5_bigip_analyzer, _make_runner_generic(f5_bigip_analyzer, "F5Parser")
    else:
        raise ValueError(f"Unknown platform: {platform}")


def _make_runner_pa(mod):
    def run(config_path, output_path):
        p = mod.PANOSParser(config_path)
        p.parse()
        r = mod.ExcelReporter(p, output_path)
        r.save()
        return True
    return run


def _make_runner_fortigate(mod):
    def run(config_path, output_path):
        p = mod.FortigateParser(config_path)
        p.parse()
        r = mod.ExcelReporter(p, output_path)
        r.save()
        return True
    return run


def _make_runner_checkpoint(mod):
    def run(config_path, output_path):
        p = mod.GaiaParser(config_path)
        p.parse()
        r = mod.ExcelReporter(p, output_path)
        r.save()
        return True
    return run


def _make_runner_ios(mod):
    def run(config_path, output_path):
        p = mod.IOSParser(config_path)
        p.parse()
        r = mod.ExcelReporter(p, output_path)
        r.save()
        return True
    return run


def _make_runner_aruba(mod):
    def run(config_path, output_path):
        p = mod.AosCxParser(config_path)
        p.parse()
        r = mod.ExcelReporter(p, output_path)
        r.save()
        return True
    return run


def _make_runner_generic(mod, parser_class_name):
    """Generic runner that works for any analyzer following the standard pattern:
    Parser(config_path) → parse() → ExcelReporter(parser, output) → save()"""
    def run(config_path, output_path):
        parser_cls = getattr(mod, parser_class_name, None)
        if parser_cls is None:
            for name in dir(mod):
                obj = getattr(mod, name)
                if isinstance(obj, type) and name.endswith("Parser"):
                    parser_cls = obj
                    break
        if parser_cls is None:
            print(f"  [!] Could not find parser class in {mod.__name__}")
            return False
        reporter_cls = getattr(mod, "ExcelReporter", None)
        if reporter_cls is None:
            print(f"  [!] Could not find ExcelReporter class in {mod.__name__}")
            return False
        p = parser_cls(config_path)
        p.parse()
        r = reporter_cls(p, output_path)
        r.save()
        return True
    return run


# ── File collection ──────────────────────────────────────────────────────────

def _collect_files_from_dir(dir_path: str) -> list[str]:
    files = []
    for root, _dirs, fnames in os.walk(dir_path):
        for fn in sorted(fnames):
            ext = os.path.splitext(fn)[1].lower()
            if ext in SKIP_EXT:
                continue
            full = os.path.join(root, fn)
            if os.path.isfile(full) and os.path.getsize(full) > 0:
                files.append(full)
    return files


def _collect_files_from_zip(zip_path: str, tmp_dir: str) -> list[str]:
    files = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            ext = os.path.splitext(info.filename)[1].lower()
            if ext in SKIP_EXT:
                continue
            if info.file_size == 0:
                continue
            extracted = zf.extract(info, tmp_dir)
            files.append(extracted)
    return files


# ── Output path helpers ──────────────────────────────────────────────────────

def _output_path_for(config_path: str, output_dir: str | None,
                     explicit_output: str | None, multi: bool) -> str:
    if explicit_output and not multi:
        return explicit_output
    stem = Path(config_path).stem
    suffix = "_analysis.xlsx"
    out = f"{stem}{suffix}"
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        out = os.path.join(output_dir, out)
    return out


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description="Unified Network Device Configuration Analyzer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Supported platforms (auto-detected):
  Palo Alto PAN-OS, Fortinet FortiGate, Check Point Gaia,
  Cisco IOS/IOS-XE, Cisco ASA, Cisco NX-OS, Juniper JunOS,
  HPE Aruba CX, F5 BIG-IP

Examples:
  python analyze.py firewall-config.xml
  python analyze.py show-run.txt -o audit-report.xlsx
  python analyze.py /path/to/configs/           # directory of configs
  python analyze.py all-configs.zip             # zip archive
  python analyze.py all-configs.zip -o reports/ # output to directory
""",
    )
    ap.add_argument("input",
                    help="Config file, directory of configs, or .zip archive")
    ap.add_argument("-o", "--output", default=None,
                    help="Output .xlsx file (single config) or output directory "
                         "(multi-config / zip / directory input)")
    ap.add_argument("-q", "--quiet", action="store_true",
                    help="Suppress per-finding output")
    args = ap.parse_args()

    input_path = args.input

    # Determine what we're dealing with
    configs: list[str] = []
    tmp_dir: str | None = None
    is_multi = False

    if zipfile.is_zipfile(input_path) and not os.path.isdir(input_path):
        tmp_dir = tempfile.mkdtemp(prefix="analyze_")
        configs = _collect_files_from_zip(input_path, tmp_dir)
        is_multi = True
        print(f"[*] Extracted {len(configs)} file(s) from {input_path}")
    elif os.path.isdir(input_path):
        configs = _collect_files_from_dir(input_path)
        is_multi = True
        print(f"[*] Found {len(configs)} file(s) in {input_path}/")
    elif os.path.isfile(input_path):
        configs = [input_path]
    else:
        print(f"ERROR: {input_path} not found.")
        sys.exit(1)

    if not configs:
        print("No configuration files found.")
        sys.exit(1)

    # Determine output directory for multi-file mode
    output_dir = None
    if is_multi and args.output:
        output_dir = args.output
    elif is_multi:
        output_dir = os.path.splitext(input_path)[0] + "_reports"

    # Process each config
    results = {"success": [], "skipped": [], "failed": []}
    platform_cache: dict[str, tuple] = {}

    for cfg in configs:
        platform = detect_platform(cfg)
        if platform is None:
            basename = os.path.basename(cfg)
            print(f"[?] Skipping {basename} — unrecognised device type")
            results["skipped"].append(cfg)
            continue

        pname = PLATFORM_NAMES.get(platform, platform)
        basename = os.path.basename(cfg)
        out_path = _output_path_for(cfg, output_dir, args.output, is_multi)

        print(f"\n{'='*70}")
        print(f"[*] {basename}")
        print(f"    Platform : {pname}")
        print(f"    Output   : {out_path}")
        print(f"{'='*70}")

        try:
            if platform not in platform_cache:
                mod, runner = _import_analyzer(platform)
                platform_cache[platform] = (mod, runner)
            else:
                mod, runner = platform_cache[platform]

            runner(cfg, out_path)
            print(f"[+] Saved: {out_path}")
            results["success"].append((cfg, pname, out_path))
        except ImportError as exc:
            print(f"  [!] Analyzer not available for {pname}: {exc}")
            print(f"      Install the missing module or check that the "
                  f"analyzer file is in the same directory.")
            results["failed"].append((cfg, pname, str(exc)))
        except Exception as exc:
            print(f"  [!] Analysis failed for {basename}: {exc}")
            results["failed"].append((cfg, pname, str(exc)))

    # Cleanup temp dir
    if tmp_dir and os.path.isdir(tmp_dir):
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Analysed  : {len(results['success'])}")
    if results["skipped"]:
        print(f"  Skipped   : {len(results['skipped'])} (unrecognised format)")
    if results["failed"]:
        print(f"  Failed    : {len(results['failed'])}")

    if results["success"]:
        print(f"\nReports generated:")
        for cfg, pname, out in results["success"]:
            print(f"  [{pname:24s}] {out}")

    if results["failed"]:
        print(f"\nFailed:")
        for cfg, pname, err in results["failed"]:
            print(f"  [{pname:24s}] {os.path.basename(cfg)}: {err}")

    sys.exit(1 if results["failed"] and not results["success"] else 0)


if __name__ == "__main__":
    main()
