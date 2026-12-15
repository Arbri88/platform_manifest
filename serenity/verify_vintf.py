#!/usr/bin/env python3
"""Compare stock or candidate VINTF declarations on the x86-64 Linux builder."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from argparse import ArgumentParser
from pathlib import Path
from xml.etree import ElementTree as ET


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as inp:
        h = hashlib.sha256()
        for block in iter(lambda: inp.read(4 * 1024 * 1024), b""):
            h.update(block)
        return h.hexdigest()


def apex_count(directory):
    apexes = ET.parse(directory / "apex-info-list.xml").getroot()
    require(apexes.tag == "apex-info-list", "Expected APEX activation metadata")
    names = [
        n.get("moduleName") for n in apexes.findall("apex-info") if n.get("isActive") == "true"
    ]
    require(
        names and all(names) and len(set(names)) == len(names), "Missing or duplicate active APEXes"
    )
    return len(names)


def check_baseline(files, config, release):
    """Require exact firmware names, contents and kernel from the reviewed EEA build."""
    records = "".join(
        hashlib.sha256(blob).hexdigest() + "  " + key + "\n" for key, blob in sorted(files.items())
    )
    require(
        len(files) == 40
        and hashlib.sha256(records.encode()).hexdigest()
        == "9303f60eabf8f7f2e7278dbca533a3164a7d801ed644a81b1ff0580975a59f79",
        "Unexpected vendor or ODM XML",
    )
    require(
        hashlib.sha256(config).hexdigest()
        == "9497dad263211b7f1aef46953f067cb786603436eab74cc6c77302e0b07e8afc",
        "Unexpected kernel configuration",
    )
    require(
        release == "5.15.149-android13-8-00008-gbe074b05e5af-ab12096863",
        "Unexpected kernel release",
    )


def inputs(root):
    listed = set()
    for line in (root / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split("  ", 1)
        path = root / name
        require(
            not path.is_symlink()
            and path.is_file()
            and path.resolve().is_relative_to(root.resolve())
            and path not in listed
            and digest(path) == checksum,
            "Input mismatch at " + name,
        )
        listed.add(path)
    actual = {p for p in root.rglob("*") if p.is_file() and p != root / "SHA256SUMS"}
    require(actual == listed, "Untracked VINTF input")
    stock = root / "stock"
    files = {
        str(p.relative_to(stock)): p.read_bytes()
        for part in ("vendor", "odm")
        for p in (stock / part / "etc/vintf").rglob("*.xml")
    }
    check_baseline(
        files, (root / "kernel.config").read_bytes(), (root / "kernel.release").read_text().strip()
    )
    require(
        ET.parse(stock / "vendor/etc/vintf/manifest.xml").getroot().get("target-level") == "7",
        "Unexpected vendor compatibility level",
    )
    props = json.loads((root / "properties.json").read_text())
    for k, v in {
        "ro.product.vendor.model": "25028RN03Y",
        "ro.vendor.build.version.incremental": "A15.0.5.0.VGWEUXM",
        "ro.product.first_api_level": "35",
        "ro.boot.product.hardware.sku": "serenity_EEA",
        "ro.boot.product.vendor.sku": "",
        "ro.vendor.api_level": "33",
        "ro.vndk.version": "33",
    }.items():
        require(props.get(k) == v, "Wrong or missing property " + k)
    release = (root / "kernel.release").read_text().strip()
    require(re.fullmatch(r"5\.15\.149-android13-8-[A-Za-z0-9.-]+", release), "Unreviewed kernel")
    require(
        "CONFIG_ARM64=y" in (root / "kernel.config").read_text().splitlines(),
        "Missing ARM64 kernel config",
    )
    coverage = json.loads((root / "apex-coverage.json").read_text())
    require(
        coverage["stock_vintf_apex_directories"] == 0
        and coverage["vendor_or_odm_apex"] is False
        and coverage["active"] > 0,
        "Check stock APEX metadata",
    )
    require(apex_count(stock / "apex") == coverage["active"], "Stock APEX inventory mismatch")
    return props, release


def paths(root, system=None):
    stock = root / "stock"
    dirs = {k: stock / k for k in ("vendor", "odm", "system", "system_ext", "product")}
    if system is not None:
        dirs.update(system=system, system_ext=system / "system_ext", product=system / "product")
    for k, path in dirs.items():
        require(path.is_dir() and not path.is_symlink(), "Invalid directory for " + k)
        if k in ("vendor", "odm", "system"):
            require((path / "etc/vintf/manifest.xml").is_file(), "Missing manifest for " + k)
    return dirs


def arguments(host, root, mapping, props, release):
    cmd = [str(host / "bin/checkvintf"), "--check-compat"]
    for k, v in mapping.items():
        cmd += ["--dirmap", "/" + k + ":" + str(v)]
    for k in (
        "ro.product.first_api_level",
        "ro.boot.product.hardware.sku",
        "ro.boot.product.vendor.sku",
    ):
        cmd += ["--property", k + "=" + props[k]]
    return cmd + ["--kernel", release + ":" + str(root / "kernel.config")]


def activate(host, mapping, apex):
    payloads = [
        p
        for base in mapping.values()
        for p in (base / "apex").glob("*")
        if p.suffix in (".apex", ".capex") and p.is_file()
    ]
    require(payloads, "No APEX payloads in extracted image")
    cmd = [str(host / "bin/apexd_host"), "--tool_path", str(host), "--apex_path", str(apex)]
    for k, v in mapping.items():
        cmd += ["--" + k + "_path", str(v)]
    subprocess.run(cmd, check=True)
    used = apex_count(apex)
    return len(payloads), used


def verdict(exit_code, stdout):
    lines = stdout.strip().splitlines()
    last = lines[-1].strip() if lines else ""
    if exit_code == 0 and last == "COMPATIBLE":
        return "compatible"
    if exit_code != 0 and last == "INCOMPATIBLE":
        return "incompatible"
    return "inconclusive"


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", required=True, type=Path, help="Extracted stock-vintf.zip")
    ap.add_argument("--host", type=Path, help="ANDROID_HOST_OUT directory")
    ap.add_argument("--results", type=Path, help="New results directory")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--stock", action="store_true")
    group.add_argument("--system", type=Path, help="Actual extracted GSI system directory")
    args = ap.parse_args()
    root = args.inputs.resolve()
    props, release = inputs(root)
    system = args.system.resolve() if args.system else None
    table = paths(root, system)
    if args.preflight:
        print("Stock VINTF inputs, kernel, SKUs and inventory verified. No framework test yet.")
        return
    if not args.host or not args.results:
        ap.error("Both --host and --results required for a comparison")
    host = args.host.resolve()
    out = args.results.resolve()
    out.mkdir(mode=0o700, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="active-apex-", dir=out) as tmp:
        if system is not None:
            apex = Path(tmp)
            payloads, active = activate(host, table, apex)
        else:
            apex = root / "stock/apex"
            active = apex_count(apex)
            payloads = None
        table["apex"] = apex
        (out / "apex-info-list.xml").write_bytes((apex / "apex-info-list.xml").read_bytes())
        cmd = arguments(host, root, table, props, release)
        result = subprocess.run(cmd, capture_output=True, text=True)
        (out / "stdout.log").write_text(result.stdout)
        (out / "stderr.log").write_text(result.stderr)
        state = verdict(result.returncode, result.stdout)
        record = dict(
            test="candidate" if system else "stock",
            status=state,
            exit_code=result.returncode,
            apex_payloads=payloads,
            active_apex=active,
            command=cmd,
            input_list_sha256=digest(root / "SHA256SUMS"),
            tool_sha256=digest(host / "bin/checkvintf"),
        )
        (out / "result.json").write_text(json.dumps(record, indent=2) + "\n")
        print(record["test"], state, "checkvintf exit", result.returncode, "active APEXes", active)
        if state != "compatible":
            print(result.stderr[-2800:])
            print(result.stdout[-600:])
            raise SystemExit(result.returncode or 1)
        print(
            "This result covers XML and kernel compatibility only. Boot and hardware are untested."
        )


if __name__ == "__main__":
    os.umask(0o077)
    main()
