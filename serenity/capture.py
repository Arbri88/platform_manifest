#!/usr/bin/env python3
"""Capture only stock compatibility metadata. Never write to a handset."""

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET


def require(ok, why):
    if not ok:
        raise ValueError(why)


def usb(*args):
    return subprocess.check_output(["adb", "-d", *args], timeout=40)


def read_props():
    names = (
        "ro.product.vendor.device ro.product.vendor.model ro.product.vendor.name "
        "ro.vendor.build.version.incremental ro.product.first_api_level "
        "ro.boot.product.hardware.sku ro.boot.product.vendor.sku "
        "ro.vendor.api_level ro.board.first_api_level ro.vndk.version"
    ).split()
    vals = {k: usb("exec-out", "getprop", k).decode().strip() for k in names}
    expected = [
        "serenity",
        "25028RN03Y",
        "serenity_eea",
        "A15.0.5.0.VGWEUXM",
        "35",
        "serenity_EEA",
        "",
        "33",
        "33",
        "33",
    ]
    require(
        list(vals.values()) == expected,
        "This firmware or its SKU differs from the reviewed device.",
    )
    return vals


def load_metadata():
    # Only firmware XML, no user data or application files.
    raw = usb(
        "exec-out",
        "cd / && tar -cf - system/etc/vintf system_ext/etc/vintf product/etc/vintf vendor/etc/vintf odm/etc/vintf apex/apex-info-list.xml",
    )
    result = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as files:
        for f in files:
            if f.isdir():
                continue
            p = PurePosixPath(f.name)
            require(
                f.isfile()
                and p.suffix == ".xml"
                and ".." not in p.parts
                and not p.is_absolute()
                and (
                    str(p) == "apex/apex-info-list.xml"
                    or p.parts[:3]
                    in [
                        (x, "etc", "vintf")
                        for x in ("vendor", "odm", "system", "product", "system_ext")
                    ]
                )
                and 0 < f.size < 2_000_000
                and str(p) not in result,
                "Unexpected file in VINTF capture",
            )
            contents = files.extractfile(f).read()
            ET.fromstring(contents)
            result[str(p)] = contents
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    props = read_props()
    xml = load_metadata()
    kconf = gzip.decompress(usb("exec-out", "cat", "/proc/config.gz"))
    krel = usb("exec-out", "uname", "-r").decode().strip()
    require(re.fullmatch(r"5\.15\.149-android13-8-[A-Za-z0-9.-]+", krel), "Kernel change")
    stock = {k: v for k, v in xml.items() if k.startswith(("vendor/", "odm/"))}
    from verify_vintf import check_baseline

    check_baseline(stock, kconf, krel)
    apex = ET.fromstring(xml["apex/apex-info-list.xml"]).findall("apex-info")
    active = [a for a in apex if a.get("isActive") == "true"]
    require(
        active
        and not any(
            a.get("preinstalledModulePath", "").startswith(("/vendor/", "/odm/")) for a in apex
        ),
        "Unexpected vendor/ODM APEX",
    )
    state = (
        usb(
            "exec-out",
            'for p in vendor/apex odm/apex; do if test -e "/$p"; then echo present; else echo absent; fi; done; for p in /apex/*/etc/vintf; do if test -d "$p"; then echo fragment; fi; done',
        )
        .decode()
        .splitlines()
    )
    require(
        state == ["absent", "absent"], "APEX contents changed, collect and verify the new inputs"
    )
    require(read_props() == props, "Device changed during capture")
    data = {("stock/" + p): v for p, v in xml.items()}
    data["kernel.config"] = kconf
    data["kernel.release"] = (krel + "\n").encode()
    data["properties.json"] = (json.dumps(props, sort_keys=True, indent=2) + "\n").encode()
    data["apex-coverage.json"] = (
        json.dumps(
            {"active": len(active), "vendor_or_odm_apex": False, "stock_vintf_apex_directories": 0}
        )
        + "\n"
    ).encode()
    data["SHA256SUMS"] = "".join(
        hashlib.sha256(data[k]).hexdigest() + "  " + k + "\n" for k in sorted(data)
    ).encode()
    old = os.umask(0o077)
    try:
        with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED) as out:
            for k, v in sorted(data.items()):
                out.writestr(k, v)
        with zipfile.ZipFile(args.output) as out:
            require(out.testzip() is None, "Corrupt evidence archive")
    finally:
        os.umask(old)
    print(
        f"Matched {len(stock)} vendor/ODM XML files, kernel release and configuration. Collected {len(xml)} XML files, {len(active)} active stock APEXes."
    )
    print("SHA256", hashlib.sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
