#!/usr/bin/env python3
"""Inspect an unmounted ARM development image built on this host. Use an unprivileged account."""

import json
import os
import re
import subprocess
import sys
import tempfile
from argparse import ArgumentParser
from pathlib import Path

from verify_vintf import digest, require

PUBLIC_KEY_SHA = "6f897d4a56162fa622458514d206894b0a577961a99d87e45398cbd19b290d67"
WEBVIEW_SHA = "ecf29f225d900bb931baa3e9fc969e6d41c6f1f295590405c7b7dd8f0e598638"


def identify(image):
    size = image.stat().st_size
    require(size >= 4096 and size % 4096 == 0, "Not an aligned raw image")
    with image.open("rb") as f:
        prefix = f.read(4096)
        require(prefix[:4] not in (b"\x3a\xff\x26\xed", b"PK\x03\x04"), "Sparse image or ZIP")
        ext = prefix[1080:1082] == b"\x53\xef"
        erofs = prefix[1024:1028] == b"\xe2\xe1\xf5\xe0"
        require(ext != erofs, "Unknown or ambiguous filesystem")
        f.seek(-64, 2)
        require(f.read(4) == b"AVBf", "Expected Android Verified Boot footer")
    return "ext4" if ext else "erofs"


def fit(size, stock, bound):
    if size <= 0:
        raise ValueError("Empty image")
    if size > bound:
        return "exceeds-group"
    if size > stock:
        return "exceeds-partition"
    return "within-stock-allocation"


def extract(image, fs, host, output, log):
    require(not any(output.iterdir()), "Use an empty output directory")
    if fs == "ext4":
        args = [host / "bin/debugfs", "-R", "rdump /system " + str(output), image]
    elif fs == "erofs":
        args = [
            host / "bin/fsck.erofs",
            "--extract=" + str(output),
            "--no-preserve",
            "--no-xattrs",
            image,
        ]
    else:
        raise ValueError("Unsupported filesystem")
    with log.open("wb") as out:
        subprocess.run(args, check=True, stdout=out, stderr=subprocess.STDOUT)
    s = output / "system"
    require(
        s.is_dir() and not s.is_symlink() and (s / "build.prop").is_file(), "Extraction incomplete"
    )
    return s


def avb_check(image, host, out):
    avb = host / "bin/avbtool"
    metadata = subprocess.check_output([avb, "info_image", "--image", image], text=True)
    (out / "verified-boot-info.txt").write_text(metadata)
    require(
        re.search(r"^Algorithm:\s+SHA256_RSA4096$", metadata, re.M)
        and re.search(r"^Flags:\s+0$", metadata, re.M)
        and metadata.count("Hashtree descriptor:") == 1
        and re.search(r"Partition Name:\s+system\b", metadata)
        and re.search(r"Hash Algorithm:\s+sha256\b", metadata),
        "Expected a development signature and system integrity tree",
    )
    public = host.parents[3] / "external/avb/test/data/testkey_rsa4096_pub.pem"
    require(digest(public) == PUBLIC_KEY_SHA, "Unexpected development key")
    with (out / "verified-boot-test.txt").open("wb") as log:
        subprocess.run(
            [avb, "verify_image", "--key", public, "--image", image],
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )


def file_checks(s, serenity):
    def read(key):
        require(key.startswith("/system/"), "Unexpected file path")
        path = s / key[len("/system/") :]
        if not path.is_file():
            return b""
        require(path.resolve().is_relative_to(s), "File outside extracted tree")
        if key.endswith(("/build.prop", "/libandroid_runtime.so")):
            return path.read_bytes()
        return b"present" if path.stat().st_size else b""

    serenity.check_files(read)
    apk = s / serenity.WEBVIEW
    require(digest(apk) == WEBVIEW_SHA, "WebView differs from the reviewed dual-ABI package")
    with apk.open("rb") as data:
        serenity.check_webview(data)


def main():
    ap = ArgumentParser(description=__doc__)
    for name in ("host", "manifest", "image", "results", "inputs"):
        ap.add_argument("--" + name, type=Path, required=True)
    a = ap.parse_args()
    require(os.getuid() != 0, "Run as an unprivileged build user")
    host, image, out = a.host.resolve(), a.image.resolve(), a.results.resolve()
    require(not re.search(r"[^A-Za-z0-9_./-]", str(out)), "Use a simple directory name")
    sys.path.insert(0, str(a.manifest.resolve()))
    import serenity

    out.mkdir(mode=0o700, exist_ok=False)
    fs = identify(image)
    size = image.stat().st_size
    stock = serenity.PROFILE["group_unisoc"]["images"]["system"]
    cap = serenity.system_limit()
    report = dict(
        sha256=digest(image),
        filesystem=fs,
        size=size,
        stock=stock,
        maximum=cap,
        fit=fit(size, stock, cap),
        stock_bytes_remaining=stock - size,
        group_bytes_remaining=cap - size,
        test_key_integrity=False,
        required_files=False,
        compatibility="untested",
        phone_boot_tested=False,
        oem_trust_established=False,
    )

    def save():
        (out / "image.json").write_text(json.dumps(report, indent=2) + "\n")

    save()
    print("Measured", size, "bytes,", fs, report["fit"], flush=True)
    try:
        avb_check(image, host, out)
        report["test_key_integrity"] = True
    except (ValueError, subprocess.SubprocessError, OSError) as e:
        report["avb_error"] = str(e)
        save()
        raise SystemExit("Development signature verification failed") from e
    save()
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        s = extract(image, fs, host, Path(tmp).resolve(), out / "extract.log")
        try:
            file_checks(s, serenity)
            report["required_files"] = True
        except (ValueError, OSError) as e:
            report["file_error"] = str(e)
        save()
        cmd = [
            sys.executable,
            "-B",
            Path(__file__).with_name("verify_vintf.py"),
            "--host",
            host,
            "--inputs",
            a.inputs,
            "--results",
            out / "vintf",
            "--system",
            s,
        ]
        with (out / "framework.log").open("wb") as log:
            checked = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
        v = out / "vintf/result.json"
        if v.is_file():
            report["compatibility"] = json.loads(v.read_text())["status"]
        if checked.returncode and report["compatibility"] == "compatible":
            report["compatibility"] = "inconclusive"
        save()
    require(digest(image) == report["sha256"], "Image changed during inspection")
    print(json.dumps(report, indent=2))
    if not (
        report["test_key_integrity"]
        and report["required_files"]
        and report["compatibility"] == "compatible"
        and report["fit"] == "within-stock-allocation"
    ):
        raise SystemExit("One or more checks did not pass. See image.json.")
    print("Offline checks passed. No installation or device boot authorization.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
