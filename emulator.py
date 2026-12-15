#!/usr/bin/env python3
"""Check the Private OS component checkout and optionally build the SDK emulator image."""

import argparse
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import xml.etree.ElementTree as ET


def git(project, *args):
    return subprocess.check_output(["git", "-C", project, *args], text=True).strip()


def check_components(root, manifest):
    projects = ET.parse(manifest / "private-os.xml").findall("extend-project")
    paths = {"branding", "packages/apps/SetupWizard2"}
    if len(projects) != 2 or {p.attrib["path"] for p in projects} != paths:
        raise SystemExit("Expected exactly the branding and setup overrides.")
    for project in projects:
        relative = project.attrib["path"]
        repo = root / relative
        if not (repo / ".git").exists():
            raise SystemExit(f"Missing checkout for {relative}")
        if git(repo, "rev-parse", "HEAD") != project.attrib["revision"]:
            raise SystemExit(f"Unexpected commit for {relative}")
        if git(repo, "status", "--porcelain"):
            raise SystemExit(f"Local changes in {relative}. Review them before building.")
        print(f"Verified {relative} at {project.attrib['revision'][:12]}", flush=True)


def host_memory_gib():
    if platform.system() == "Linux":
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) / (1024 ** 2)
    if platform.system() == "Darwin":
        return int(subprocess.check_output(["sysctl", "-n", "hw.memsize"])) / (1024 ** 3)
    return None


def check_build_host(root):
    errors = []
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        errors.append("Use x86-64 Linux for the system build.")
    ram = host_memory_gib()
    # Linux reports usable memory after some hardware reservations.
    if ram is None or math.ceil(ram) < 32:
        errors.append("The build requires a host with at least 32 GiB of RAM.")
    synced = all((root / name).is_file() for name in (
        "build/envsetup.sh", "build/soong/soong_ui.bash", "frameworks/base/Android.bp"))
    if not synced:
        errors.append("The complete platform source tree is missing.")
    free = shutil.disk_usage(root).free / (1024 ** 3)
    required = 100 if synced else 190
    if free < required:
        errors.append(f"{free:.1f} GiB free. Budget at least {required} GiB for this stage.")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--components", action="store_true", help="Check only the two project pins")
    modes.add_argument("--build", action="store_true", help="Run the emulator build after checks")
    args = parser.parse_args()
    root = Path.cwd()
    manifest = root / ".repo" / "manifests"
    if not (manifest / "private-os.xml").is_file():
        raise SystemExit("Run from the root of an initialized Private OS Repo checkout.")
    check_components(root, manifest)
    if args.components:
        return
    errors = check_build_host(root)
    if errors:
        raise SystemExit("\n".join(errors))
    print("Basic host and source checks passed. Dependencies and boot are still untested.", flush=True)
    if args.build:
        env = os.environ.copy()
        env.pop("OFFICIAL_BUILD", None)
        subprocess.run(["bash", "-c", """
            source build/envsetup.sh || exit 1
            lunch sdk_phone64_x86_64-cur-userdebug || exit 1
            test "$TARGET_PRODUCT" = sdk_phone64_x86_64 || exit 1
            m droid emu_img_zip || exit 1
            test -n "$ANDROID_PRODUCT_OUT" || exit 1
            test -s "$ANDROID_PRODUCT_OUT/system.img" || exit 1
            test -s "$ANDROID_PRODUCT_OUT/sdk-repo-linux-system-images.zip" || exit 1
            ext="$ANDROID_PRODUCT_OUT/system_ext"
            test -d "$ext" || ext="$ANDROID_PRODUCT_OUT/system/system_ext"
            test -s "$ext/priv-app/SetupWizard2/SetupWizard2.apk" ||
                { echo "Setup wizard missing from staged system files" >&2; exit 1; }
            test ! -e "$ext/priv-app/SdkSetup/SdkSetup.apk" ||
                { echo "SdkSetup would skip the first-run wizard" >&2; exit 1; }
            test -s "$ext/app/PrivateOSControls/PrivateOSControls.apk" ||
                { echo "Privacy controls missing from staged system files" >&2; exit 1; }
        """], env=env, check=True)


if __name__ == "__main__":
    main()
