#!/usr/bin/env python3
"""Build or inspect a development system image for the Redmi A5 EEA investigation."""

import argparse
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

from emulator import check_build_host, check_components, git


MANIFEST = Path(__file__).resolve().parent
DATA = MANIFEST / "serenity"
PROFILE = json.loads((DATA / "eea.json").read_text())
BUILD_REV = "34ce5fabd674dbc3d9523ce8cd506df76ee23750"
FILES = ("target/product/aosp_arm64.mk", "target/product/generic/Android.bp",
         "target/product/gsi/Android.bp", "target/board/generic_arm64/BoardConfig.mk")
EEA_MATRIX = "target/board/generic_arm64/private_os_eea.xml"
WEBVIEW = "product/app/TrichromeWebViewDualArch/TrichromeWebViewDualArch.apk"


def expected_device():
    return {
        "ro.product.vendor.model": PROFILE["model"],
        "ro.product.vendor.device": PROFILE["device"],
        "ro.product.vendor.name": PROFILE["product"],
        "ro.vendor.build.version.incremental": PROFILE["build"],
        "ro.vendor.build.version.sdk": str(PROFILE["vendor_sdk"]),
        "ro.product.first_api_level": str(PROFILE["first_api_level"]),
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


def size_status(size):
    stock = PROFILE["group_unisoc"]["images"]["system"]
    if size <= 0:
        raise ValueError("Empty image")
    if size > system_limit():
        raise ValueError(f"Image exceeds the theoretical group ceiling of {system_limit()} bytes")
    if size > stock:
        return (f"Image is too large for the current system partition by {size - stock} bytes. "
                "Reallocation has not been validated.")
    return f"Image is within the current system allocation of {stock} bytes."


def check_container(image):
    if not image.is_file():
        raise ValueError(f"Missing image {image}")
    size = image.stat().st_size
    status = size_status(size)
    with image.open("rb") as stream:
        if stream.read(4) in (b"PK\x03\x04", b"\x3a\xff\x26\xed"):
            raise ValueError("Archives and sparse images are unsupported. Use the raw ext4 build.")
        stream.seek(1080)
        if size < 2048 or size % 1024 or stream.read(2) != b"\x53\xef":
            raise ValueError("Expected a raw ext4 system image")
    return status


def check_runtime(data, elf_class):
    check_elf(io.BytesIO(data), len(data), elf_class)


def check_elf(stream, size, elf_class):
    """Check the shared-object header and segment bounds without loading the whole library."""
    wide = elf_class == 2
    header = struct.Struct("<16sHHIQQQIHHHHHH" if wide else "<16sHHIIIIIHHHHHH")
    program = struct.Struct("<IIQQQQQQ" if wide else "<IIIIIIII")
    raw = stream.read(header.size)
    if len(raw) != header.size:
        raise ValueError("Truncated ELF header")
    ident, kind, machine, version, _, offset, _, _, ehsize, phsize, count, *_ = header.unpack(raw)
    if (ident[:7] != b"\x7fELF" + bytes([elf_class, 1, 1]) or kind != 3 or version != 1
            or machine != (183 if wide else 40)):  # ET_DYN and EM_AARCH64 / EM_ARM
        raise ValueError("Expected a little-endian ARM shared library of the correct ABI")
    if (ehsize != header.size or phsize != program.size or not count
            or offset < header.size or offset + count * phsize > size):
        raise ValueError("Invalid ELF program header table")

    # Read forward so a stored ZIP member's CRC also covers any gap before the table.
    gap = offset - header.size
    while gap:
        chunk = stream.read(min(gap, 65536))
        if not chunk:
            raise ValueError("Truncated ELF program header table")
        gap -= len(chunk)
    executable = dynamic = False
    for _ in range(count):
        raw = stream.read(phsize)
        if len(raw) != phsize:
            raise ValueError("Truncated ELF program header")
        if wide:
            tag, flags, start, addr, _, length, memory, alignment = program.unpack(raw)
        else:
            tag, start, addr, _, length, memory, flags, alignment = program.unpack(raw)
        if length and start + length > size:
            raise ValueError("ELF segment extends beyond the file")
        if tag == 1:  # PT_LOAD
            if (alignment < PROFILE["page_size"] or alignment & (alignment - 1)
                    or (start - addr) % alignment):
                raise ValueError("ELF load segment has incompatible page alignment")
            if length > memory:
                raise ValueError("Invalid ELF load segment")
            if flags & 1 and length:
                executable = True
        if tag == 2 and length:  # PT_DYNAMIC
            dynamic = True
    if not executable or not dynamic:
        raise ValueError("ELF lacks executable code or a dynamic segment")


def check_webview(stream):
    """Check both native libraries in the pinned, preprocessed Vanadium APK."""
    try:
        with zipfile.ZipFile(stream) as apk:
            for abi, elf_class in (("armeabi-v7a", 1), ("arm64-v8a", 2)):
                path = f"lib/{abi}/libwebviewchromium.so"
                if apk.namelist().count(path) != 1:
                    raise ValueError(f"Expected exactly one WebView library at {path}")
                entry = apk.getinfo(path)
                if entry.compress_type != zipfile.ZIP_STORED or entry.flag_bits & 1:
                    raise ValueError(f"Expected a stored, unencrypted WebView library at {path}")
                # Read the local header. ZIP central-directory padding can differ.
                stream.seek(entry.header_offset)
                local = stream.read(30)
                if len(local) != 30 or not local.startswith(b"PK\x03\x04"):
                    raise ValueError(f"Invalid local APK header at {path}")
                data_offset = entry.header_offset + 30 + sum(struct.unpack_from("<HH", local, 26))
                if data_offset % PROFILE["page_size"]:
                    raise ValueError(f"WebView library lacks page alignment at {path}")
                with apk.open(entry) as library:
                    check_elf(library, entry.file_size, elf_class)
                    # Reading through EOF also checks the ZIP entry CRC.
                    while library.read(1024 * 1024):
                        pass
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid WebView APK or library checksum: {exc}") from exc


def check_files(read):
    if b"ro.product.system.brand=PrivateOS" not in read("/system/build.prop").splitlines():
        raise ValueError("Missing Private OS system identity")
    first_api = [p for p in read("/system/product/etc/build.prop").splitlines()
                 if p.startswith(b"ro.product.first_api_level=")]
    if first_api != [f"ro.product.first_api_level={PROFILE['first_api_level']}".encode()]:
        raise ValueError("EEA product launch level is missing, changed or duplicated")
    for folder, elf_class in (("lib", 1), ("lib64", 2)):
        check_runtime(read(f"/system/{folder}/libandroid_runtime.so"), elf_class)
    for name in (
        "system_ext/priv-app/SetupWizard2/SetupWizard2.apk",
        "system_ext/app/PrivateOSControls/PrivateOSControls.apk",
        "system_ext/etc/permissions/app.grapheneos.setupwizard.xml",
        "system_ext/etc/init/config/skip_mount.cfg",
        WEBVIEW,
        "product/app/TrichromeChrome/TrichromeChrome.apk",
        "product/app/Camera/Camera.apk",
        "product/app/Messaging/Messaging.apk",
        "product/etc/apns-conf.xml",
        "product/etc/vintf/compatibility_matrix.xml",
        "product/media/bootanimation.zip",
        f"etc/selinux/mapping/{PROFILE['sepolicy']}.cil",
        f"etc/vintf/compatibility_matrix.{PROFILE['fcm']}.xml",
    ):
        if not read("/system/" + name):
            raise ValueError("Missing system image file " + name)
    # This GSI places the VNDK APEX in the embedded system_ext tree.
    vndk = f"/apex/com.android.vndk.v{PROFILE['vndk']}"
    if not any(read(base + vndk + suffix) for base in ("/system/system_ext", "/system")
               for suffix in (".apex", ".capex", "/apex_manifest.pb")):
        raise ValueError("Missing the vendor's VNDK runtime")
    for name in ("SdkSetup", "Provision"):
        for partition in ("/system", "/system/system_ext", "/system/product"):
            for folder in ("app", "priv-app"):
                if read(f"{partition}/{folder}/{name}/{name}.apk"):
                    raise ValueError("Conflicting setup package " + name)


def inspect_image(image):
    status = check_container(image)
    print(f"Image size {image.stat().st_size} bytes. {status}", flush=True)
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
    # Keep the large APK off the Python heap. debugfs runs read-only.
    with tempfile.TemporaryFile() as apk:
        subprocess.run([tool, "-R", "cat /system/" + WEBVIEW, image.resolve()],
                       stdout=apk, stderr=subprocess.PIPE, check=True)
        check_webview(apk)
    print("Both ARM runtimes, WebView native libraries and required file checks passed.")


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
    matrix = project / EEA_MATRIX
    content = (DATA / "eea-matrix.xml").read_bytes()
    created = False
    changed = git(project, "apply", "--numstat", str(patch))
    if [line.split("\t")[-1] for line in changed.splitlines()] != list(FILES):
        raise ValueError("Unexpected ARM64 patch paths")
    git(project, "apply", "--check", str(patch))
    git(project, "apply", str(patch))
    try:
        with matrix.open("xb") as output:
            created = True
            output.write(content)
        yield
    finally:
        # Never reset the tree. Reverse just our changes or fail on conflicts.
        git(project, "apply", "--reverse", "--check", str(patch))
        git(project, "apply", "--reverse", str(patch))
        if created:
            if matrix.is_symlink() or matrix.read_bytes() != content:
                raise ValueError("Retained changed EEA compatibility file for review")
            matrix.unlink()


def review(root):
    project = root / "build/make"
    git(project, "diff", "--check")
    subprocess.run(["make", "-f", DATA / "review.mk", "check"], cwd=root, check=True)
    generic, gsi = [(project / f).read_text() for f in FILES[1:3]]
    shared, specific = gsi.split("// system.img for gsi_{arch}")
    modules = set(re.findall(r'"([\w.-]+)"', generic + shared + specific.split("// system.img for aosp_{arch}")[1]))
    required = {"SetupWizard2", "PrivateOSControls", "etc_permissions_app.grapheneos.setupwizard",
                "Camera", "Messaging", "TrichromeChrome", "TrichromeWebViewDualArch",
                "bootanimation_zip", "com.android.vndk.v33", "apns-full-conf.xml",
                "product_compatibility_matrix.xml"}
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
    for key in ("OFFICIAL_BUILD", "OUT_DIR_COMMON_BASE", "ALLOW_MISSING_DEPENDENCIES", "GSI_FILE_SYSTEM_TYPE"):
        env.pop(key, None)
    # Soong resolves host tool paths relative to the checkout.
    env["OUT_DIR"] = str(out.relative_to(root))
    subprocess.run(["bash", "-c", """
        source build/envsetup.sh || exit 1
        lunch aosp_arm64-cur-userdebug || exit 1
        test "$TARGET_PRODUCT" = aosp_arm64 || exit 1
        test "$TARGET_BUILD_VARIANT" = userdebug || exit 1
        m systemimage checkvintf apexd_host deapexer debugfs fsck.erofs avbtool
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
