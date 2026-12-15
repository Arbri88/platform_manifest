#!/usr/bin/env python3
"""Build a compressed ARM64 development image in a dedicated checkout."""

import os
import subprocess
import sys
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path

from verify_vintf import digest, require

HERE = Path(__file__).resolve().parent
OVERLAY = HERE / "erofs.patch"


@contextmanager
def compressed(s, root):
    project = root / "build/make"
    require(
        digest(OVERLAY) == "e111f5c5845fdd017dfda764e55583b64a724f3577bc941a497b7dfa8352e8ce",
        "Review the compression overlay",
    )
    paths = s.git(project, "apply", "--numstat", str(OVERLAY))
    require(
        [line.split("\t")[-1] for line in paths.splitlines()]
        == ["target/board/BoardConfigGsiCommon.mk", "target/product/gsi/Android.bp"],
        "Unexpected changes",
    )
    targets = [project / line.split("\t")[-1] for line in paths.splitlines()]
    initial = [digest(p) for p in targets]
    s.git(project, "apply", "--check", str(OVERLAY))
    s.git(project, "apply", str(OVERLAY))
    try:
        s.git(project, "diff", "--check")
        mk = (s.DATA / "review.mk").read_text()
        require(mk.count("aosp_system_image ext4") == 1, "Unexpected Make review")
        mk = mk.replace("aosp_system_image ext4", "aosp_system_image erofs")
        subprocess.run(["make", "-f", "-", "check"], text=True, input=mk, cwd=root, check=True)
        require('type: "erofs"' in targets[1].read_text(), "Wrong Soong image format")
        require(
            "use_avb: true," in (project / "target/product/generic/Android.bp").read_text(),
            "Verified Boot settings changed",
        )
        yield
    finally:
        s.git(project, "apply", "--reverse", "--check", str(OVERLAY))
        s.git(project, "apply", "--reverse", str(OVERLAY))
        require(initial == [digest(p) for p in targets], "Compression overlay not cleanly reversed")


def compile_candidate(root, image, result, inputs):
    env = os.environ.copy()
    for name in (
        "OFFICIAL_BUILD",
        "OUT_DIR_COMMON_BASE",
        "ALLOW_MISSING_DEPENDENCIES",
        "GSI_FILE_SYSTEM_TYPE",
    ):
        env.pop(name, None)
    env["OUT_DIR"] = "out/serenity"
    birth = root / env["OUT_DIR"] / "build_date.txt"
    if birth.is_file() and birth.read_text().strip().isdigit():
        env["BUILD_DATETIME"] = birth.read_text().strip()
    subprocess.run(
        [
            "bash",
            "-c",
            """
        source build/envsetup.sh || exit 1
        lunch aosp_arm64-cur-userdebug || exit 1
        test "$TARGET_PRODUCT" = aosp_arm64 || exit 1
        test "$TARGET_BUILD_VARIANT" = userdebug || exit 1
        m systemimage checkvintf apexd_host deapexer debugfs fsck.erofs avbtool
    """,
        ],
        cwd=root,
        env=env,
        check=True,
    )
    from inspect_arm import identify

    require(identify(image) == "erofs", "Compressed image was not generated")
    checked = subprocess.run(
        [
            sys.executable,
            "-B",
            HERE / "inspect_arm.py",
            "--image",
            image,
            "--host",
            root / env["OUT_DIR"] / "host/linux-x86",
            "--manifest",
            root / ".repo/manifests",
            "--inputs",
            inputs,
            "--results",
            result,
        ],
        check=False,
    )
    if checked.returncode:
        raise SystemExit(checked.returncode)


def check_previous(image, previous, stock_size):
    if not image.exists():
        require(previous is None and not image.is_symlink(), "Expected an empty image path")
        return
    require(
        previous and previous.is_file() and not image.is_symlink(),
        "Back up the measured ext4 image and use --previous, or use a clean checkout",
    )
    require(
        not image.samefile(previous) and digest(image) == digest(previous),
        "Keep a separate, verified backup of the first build",
    )
    from inspect_arm import identify

    require(identify(image) == "ext4", "Use a new output tree for another compressed image")
    require(image.stat().st_size > stock_size, "The ext4 file is already small enough")


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("source", type=Path, help="Root of the dedicated ARM checkout")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--source-only", action="store_true")
    g.add_argument("--build", action="store_true")
    ap.add_argument("--inputs", type=Path)
    ap.add_argument("--results", type=Path)
    ap.add_argument("--previous", type=Path, help="Backup of the measured raw ext4 system.img")
    args = ap.parse_args()
    root = args.source.resolve()
    sys.path.insert(0, str(root / ".repo/manifests"))
    import serenity as s

    s.check_source(root)
    image = root / "out/serenity/target/product/generic_arm64/system.img"
    if args.build:
        if not (args.inputs and args.results):
            ap.error("Set --inputs and --results to build")
        from verify_vintf import inputs

        inputs(args.inputs)
        require(
            os.getuid() != 0 and not args.results.exists(), "Use a new private result directory"
        )
        check_previous(image, args.previous, s.PROFILE["group_unisoc"]["images"]["system"])
        if not image.exists():
            errors = s.check_build_host(root)
            require(not errors, "\n".join(errors))
    project = root / "build/make"
    with s.patched(project):
        s.review(root)
        with compressed(s, root):
            if args.build:
                compile_candidate(root, image, args.results, args.inputs)
    require(not s.git(project, "status", "--porcelain"), "Build definitions changed")
    if not args.build:
        print("Compressed configuration and rollback checks passed. No image built.")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
