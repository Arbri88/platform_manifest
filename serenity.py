#!/usr/bin/env python3
"""Build or inspect a development system image for the Redmi A5 EEA investigation."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

from emulator import check_build_host, check_components, git


MANIFEST = Path(__file__).resolve().parent
DATA = MANIFEST / "serenity"
PROFILE = json.loads((DATA / "eea.json").read_text())
BUILD_REV = "34ce5fabd674dbc3d9523ce8cd506df76ee23750"
FILES = ("target/product/aosp_arm64.mk", "target/product/generic/Android.bp",
         "target/product/gsi/Android.bp")


def expected_device():
    return {
        "ro.product.vendor.model": PROFILE["model"],
        "ro.product.vendor.device": PROFILE["device"],
        "ro.product.vendor.name": PROFILE["product"],
        "ro.vendor.build.version.incremental": PROFILE["build"],
        "ro.vendor.build.version.sdk": str(PROFILE["vendor_sdk"]),
        "ro.vndk.version": str(PROFILE["vndk"]),
        "ro.vendor.product.cpu.abilist": ",".join(PROFILE["abis"]),
        "ro.treble.enabled": "true",
        "PAGESIZE": str(PROFILE["page_size"]),
    }


def check_device(values):
    failed = [k for k, value in expected_device().items() if values.get(k) != value]
    if failed:
        raise ValueError("Device differs from the reviewed EEA profile at " + ", ".join(failed))


def inspect_usb():
    # -d deliberately refuses emulators, wireless devices and ambiguous USB connections.
    def shell(*args):
        return subprocess.check_output(["adb", "-d", "shell", *args], text=True, timeout=10).strip()

    values = {p: shell("getprop", p) for p in expected_device() if p != "PAGESIZE"}
    values["PAGESIZE"] = shell("getconf", "PAGESIZE")
    check_device(values)
    print("USB device matches the reviewed EEA profile.")
    for prop in ("ro.boot.flash.locked", "ro.boot.verifiedbootstate"):
        print(prop, shell("getprop", prop) or "unknown")


def system_limit():
    group = PROFILE["group_unisoc"]
    return group["size"] - sum(n for k, n in group["images"].items() if k != "system")


def check_container(image):
    if not image.is_file() or image.stat().st_size > system_limit():
        raise ValueError(f"Missing file or size exceeds the {system_limit()} byte group ceiling")
    with image.open("rb") as stream:
        if stream.read(4) in (b"PK\x03\x04", b"\x3a\xff\x26\xed"):
            raise ValueError("Archives and sparse images are unsupported. Use the raw ext4 build.")
        stream.seek(1080)
        if stream.read(2) != b"\x53\xef":
            raise ValueError("Expected a raw ext4 system image")


def check_runtime(data, elf_class):
    machine = {1: 40, 2: 183}[elf_class]  # EM_ARM / EM_AARCH64
    if (data[:6] != b"\x7fELF" + bytes([elf_class, 1])
            or int.from_bytes(data[18:20], "little") != machine):
        raise ValueError("Missing or incorrect ARM runtime")


def check_files(read):
    if b"ro.product.system.brand=PrivateOS" not in read("/system/build.prop").splitlines():
        raise ValueError("Missing Private OS system identity")
    for folder, elf_class in (("lib", 1), ("lib64", 2)):
        check_runtime(read(f"/system/{folder}/libandroid_runtime.so"), elf_class)
    for name in (
        "system_ext/priv-app/SetupWizard2/SetupWizard2.apk",
        "system_ext/app/PrivateOSControls/PrivateOSControls.apk",
        "system_ext/etc/permissions/app.grapheneos.setupwizard.xml",
        "system_ext/etc/init/config/skip_mount.cfg",
        "product/app/TrichromeWebViewDualArch/TrichromeWebViewDualArch.apk",
        "product/app/TrichromeChrome/TrichromeChrome.apk",
        "product/app/Camera/Camera.apk",
        "product/app/Messaging/Messaging.apk",
        "product/media/bootanimation.zip",
        f"etc/selinux/mapping/{PROFILE['sepolicy']}.cil",
        f"etc/vintf/compatibility_matrix.{PROFILE['fcm']}.xml",
    ):
        if not read("/system/" + name):
            raise ValueError("Missing system image file " + name)
    vndk = f"/system/apex/com.android.vndk.v{PROFILE['vndk']}"
    if not any(read(vndk + suffix) for suffix in (".apex", ".capex", "/apex_manifest.pb")):
        raise ValueError("Missing the vendor's VNDK runtime")
    for name in ("SdkSetup", "Provision"):
        for partition in ("/system", "/system/system_ext", "/system/product"):
            for folder in ("app", "priv-app"):
                if read(f"{partition}/{folder}/{name}/{name}.apk"):
                    raise ValueError("Conflicting setup package " + name)


def inspect_image(image):
    check_container(image)
    tool = shutil.which("debugfs")
    if not tool:
        raise ValueError("Install e2fsprogs on the build host to inspect the ext4 image")

    def read(path):
        content = path.endswith(("/build.prop", "/libandroid_runtime.so"))
        cmd = ("cat " if content else "stat ") + path
        result = subprocess.run([tool, "-R", cmd, image.resolve()], capture_output=True, check=True)
        if b"File not found" in result.stderr:
            return b""
        if content:
            return result.stdout
        if not re.search(rb"Type:\s+regular\b", result.stdout):
            raise ValueError("Could not inspect " + path)
        return re.search(rb"\bSize:\s+[1-9]\d*\b", result.stdout)

    check_files(read)
    print(f"ARM header and file presence checks passed. Size {image.stat().st_size} bytes.")
    if image.stat().st_size > PROFILE["group_unisoc"]["images"]["system"]:
        print("Larger than stock system. No change in partition allocation has been validated.")


def check_source(root):
    project = root / "build/make"
    pin = ET.parse(MANIFEST / "default.xml").find("./project[@path='build/make']")
    if pin is None or pin.get("revision") != BUILD_REV or git(project, "rev-parse", "HEAD") != BUILD_REV:
        raise ValueError("Review the ARM64 changes for this build/make revision first")
    if git(project, "status", "--porcelain"):
        raise ValueError("Use a clean build/make checkout")
    check_components(root, MANIFEST)


@contextmanager
def patched(project):
    patch = DATA / "arm64.patch"
    changed = git(project, "apply", "--numstat", str(patch))
    if [line.split("\t")[-1] for line in changed.splitlines()] != list(FILES):
        raise ValueError("Unexpected ARM64 patch paths")
    git(project, "apply", "--check", str(patch))
    git(project, "apply", str(patch))
    try:
        yield
    finally:
        # Never reset the tree. Reverse just our changes or fail on conflicts.
        git(project, "apply", "--reverse", "--check", str(patch))
        git(project, "apply", "--reverse", str(patch))


def review(root):
    project = root / "build/make"
    git(project, "diff", "--check")
    subprocess.run(["make", "-f", DATA / "review.mk", "check"], cwd=root, check=True)
    generic, gsi = [(project / f).read_text() for f in FILES[1:]]
    shared, specific = gsi.split("// system.img for gsi_{arch}")
    modules = set(re.findall(r'"([\w.-]+)"', generic + shared + specific.split("// system.img for aosp_{arch}")[1]))
    required = {"SetupWizard2", "PrivateOSControls", "etc_permissions_app.grapheneos.setupwizard",
                "Camera", "Messaging", "TrichromeChrome", "TrichromeWebViewDualArch",
                "bootanimation_zip", "com.android.vndk.v33"}
    packages = subprocess.check_output(
        ["make", "-s", "--no-print-directory", "-f", DATA / "review.mk", "packages"],
        cwd=root, text=True)
    required.update(packages.split())
    stale = {"Provision", "SdkSetup", "Camera2", "messaging", "Browser2", "QuickSearchBox",
             "TrichromeWebView"}
    if required - modules or stale & modules:
        raise ValueError(f"Missing {sorted(required - modules)}, stale {sorted(stale & modules)}")
    print("ARM64 module list passed. Full Soong dependency resolution requires a build.", flush=True)


def build(root):
    out = root / "out/serenity"
    env = os.environ.copy()
    for key in ("OFFICIAL_BUILD", "OUT_DIR_COMMON_BASE", "ALLOW_MISSING_DEPENDENCIES"):
        env.pop(key, None)
    env["OUT_DIR"] = str(out)
    subprocess.run(["bash", "-c", """
        source build/envsetup.sh || exit 1
        lunch aosp_arm64-cur-userdebug || exit 1
        test "$TARGET_PRODUCT" = aosp_arm64 || exit 1
        test "$TARGET_BUILD_VARIANT" = userdebug || exit 1
        m systemimage checkvintf
    """], cwd=root, env=env, check=True)
    inspect_image(out / "target/product/generic_arm64/system.img")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--usb", action="store_true", help="Read selected properties over USB")
    group.add_argument("--image", type=Path, help="Inspect a local raw system.img")
    group.add_argument("--source", action="store_true", help="Test a temporary build/make overlay")
    group.add_argument("--build", action="store_true", help="Build only the development system image")
    args = parser.parse_args()
    if args.usb:
        inspect_usb()
    elif args.image:
        inspect_image(args.image)
    else:
        root = Path.cwd()
        check_source(root)
        if args.build:
            errors = check_build_host(root)
            if not shutil.which("debugfs"):
                errors.append("The image checks require debugfs from e2fsprogs.")
            if errors:
                raise ValueError("\n".join(errors))
        with patched(root / "build/make"):
            review(root)
            if args.build:
                build(root)
    print("Development checks only. No installation or boot approval.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
