"""Inventory exact interface declarations. This is not Android's checkvintf."""

import argparse
from collections import Counter
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def declarations(hal):
    versions = [v.text for v in hal.findall("version")]
    if not versions and hal.get("format") == "aidl":
        versions = ["1"]
    for fq in hal.findall("fqname"):
        name = fq.text
        if name.startswith("@"):
            version, name = name[1:].split("::")
            yield version, *name.split("/", 1)
        else:
            for version in versions:
                yield version, *name.split("/", 1)
    for interface in hal.findall("interface"):
        for version in versions:
            for entry in interface.findall("instance"):
                yield version, interface.findtext("name"), entry.text


def inventory(stock):
    result = set()
    count = 0
    for partition in ("vendor", "odm"):
        base = stock / partition / "etc/vintf"
        for path in [base / "manifest.xml", *sorted((base / "manifest").glob("*.xml"))]:
            manifest = ET.parse(path).getroot()
            if manifest.tag != "manifest" or manifest.get("type") != "device":
                raise ValueError(f"Unexpected manifest {path}")
            if partition == "vendor" and path == base / "manifest.xml" and manifest.get("target-level") != "7":
                raise ValueError("Expected the level 7 vendor manifest")
            count += 1
            for hal in manifest.findall("hal"):
                key = (hal.findtext("name"), hal.get("format", "hidl"))
                if hal.get("override") == "true":
                    if hal.findall("version") or hal.findall("fqname") or hal.findall("interface"):
                        raise ValueError("Only full removal overrides are handled")
                    result = {row for row in result if row[:2] != key}
                rows = set(declarations(hal))
                if not rows and hal.get("override") != "true":
                    raise ValueError(f"Unrecognized interface in {path}")
                result.update((*key, *row) for row in rows)
    if count != 39:
        raise ValueError(f"Expected 39 EEA manifest files, found {count}")
    return result


def in_range(version, spec):
    lower, _, upper = spec.partition("-")
    prefix, _, first = lower.rpartition(".")
    base, _, value = version.rpartition(".")
    return prefix == base and int(first) <= int(value) <= int(upper or first)


def compare(row, matrix):
    name, fmt, version, interface, instance = row
    if not name.startswith("android.hardware."):
        return "outside scope"
    for hal in matrix.findall("hal"):
        if hal.findtext("name") != name or hal.get("format", "hidl") != fmt:
            continue
        specs = [v.text for v in hal.findall("version")] or ["1"]
        if not any(in_range(version, spec) for spec in specs):
            continue
        for i in hal.findall("interface"):
            if i.findtext("name") != interface:
                continue
            if any(item.text == instance for item in i.findall("instance")):
                return "listed"
            if any(re.fullmatch(item.text, instance) for item in i.findall("regex-instance")):
                return "listed"
    return "review"


def framework_services(stock, source):
    """List the requested and advertised service versions without inferring compatibility."""
    required = ET.parse(stock / "vendor/etc/vintf/compatibility_matrix.xml")
    provided = {}
    for path in (
        "system/libhidl/vintfdata/manifest.xml",
        "system/hwservicemanager/hwservicemanager.xml",
        "system/libhidl/transport/allocator/1.0/default/android.hidl.allocator@1.0-service.xml",
    ):
        for hal in ET.parse(source / path).findall("hal"):
            if int(hal.get("max-level", "999999")) < 7 or int(hal.get("min-level", "0")) > 7:
                continue
            for version, interface, instance in declarations(hal):
                key = hal.findtext("name"), hal.get("format", "hidl"), interface, instance
                provided.setdefault(key, set()).add(version)
    for hal in required.findall("hal"):
        for version, interface, instance in declarations(hal):
            key = hal.findtext("name"), hal.get("format", "hidl"), interface, instance
            print("framework", *key, "requested", version, "declared",
                  ",".join(sorted(provided.get(key, []))) or "missing", sep="\t")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path, help="Root containing vendor/etc/vintf and odm/etc/vintf")
    parser.add_argument("source", type=Path, help="Private OS Repo checkout")
    args = parser.parse_args()
    path = "hardware/interfaces/compatibility_matrices/compatibility_matrix.7.xml"
    matrix = ET.parse(args.source / path).getroot()
    if matrix.get("type") != "framework" or matrix.get("level") != "7":
        raise ValueError("Use the level 7 framework matrix")
    counts = Counter()
    for row in sorted(inventory(args.stock)):
        status = compare(row, matrix)
        counts[status] += 1
        print(status, *row, sep="\t")
    print(dict(counts))
    framework_services(args.stock, args.source)
    print("Only declarations compared. Runtime services, kernel and full VINTF compatibility unknown.")


if __name__ == "__main__":
    main()
