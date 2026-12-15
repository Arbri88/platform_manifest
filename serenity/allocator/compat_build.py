#!/usr/bin/env python3
"""Build only a standalone allocation test with the compatibility patch in a scratch directory."""

import json
import os
import re
import subprocess
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def build(s, runtime, out, gib):
    lab = Path(__file__).resolve().parent
    h = s / "external/hardened_malloc"
    b = s / "bionic/libc"
    compiler = s / "prebuilts/clang/host/linux-x86/clang-r614150"
    cc = compiler / "bin/clang"
    require(os.getuid() != 0 and not out.exists(), "New unprivileged output required")
    require(
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=h, text=True).strip()
        == "d84693b1e0cf48f1308d672da9824205a967d97b"
        and not subprocess.check_output(["git", "status", "--porcelain"], cwd=h),
        "Review allocator changes",
    )
    bp = h / "Android.bp"
    require(
        digest(bp) == "851eeffb98fe04a1c29e2464d53bf0b253beac720af0ab4618f9d8dc83b126b8",
        "Review upstream flags",
    )
    require(
        digest(h / "h_malloc.c")
        == "d976227290896e8a2580107058d236a9efaf2013eb67645d9550b17341b4ec6d",
        "Review implementation",
    )
    top = bp.read_text().split("]", 1)[0]
    flags = re.findall(r'^\s*"(-D[^"]+)"', top, re.M)
    standard = "-DCONFIG_CLASS_REGION_SIZE=34359738368"
    require(
        standard in flags
        and "-DH_MALLOC_PREFIX" in flags
        and "-DN_ARENA=1" in flags
        and "-DZERO_ON_FREE=true" in flags
        and "-DSLAB_CANARY=true" in flags
        and "-DCONFIG_EXTENDED_SIZE_CLASSES=true" in flags,
        "Unrecognized build flags",
    )
    flags[flags.index(standard)] = "-DCONFIG_CLASS_REGION_SIZE=" + str(gib * 2**30)
    sources = ["chacha.c", "h_malloc.c", "memory.c", "pages.c", "random.c", "util.c"]
    libs = s / "out/serenity/soong/.intermediates/bionic/libc"
    require(
        all((runtime / n).is_file() for n in ("libc.so", "libm.so", "libdl.so")),
        "Extract the reviewed ARM64 Bionic runtime first",
    )
    crtbegin = libs / "crtbegin_dynamic/android_arm64_armv8-a/crtbegin_dynamic.o"
    crtend = libs / "crtend_android/android_arm64_armv8-a/crtend_android.o"
    async_lib = libs / "async_safe/libasync_safe/android_arm64_armv8-a_static/libasync_safe.a"
    builtins = compiler / "lib/clang/23/lib/linux/libclang_rt.builtins-aarch64-android.a"
    includes = [
        b / "include",
        b / "kernel/uapi/asm-arm64",
        b / "kernel/uapi",
        b / "kernel/android/uapi",
        b / "async_safe/include",
        b / "platform",
        b / "private",
        b,
        h / "include",
        s / "system/logging/liblog/include",
    ]
    out.mkdir(mode=0o700)
    patch = lab / "legacy-advice.patch"
    require(
        digest(h / "memory.c") == "b799cc8c010cf4d8a81f2b6dc29351a05351d7f083a904b81f32d41fe5e47046"
        and digest(patch) == "835b8b3b5efe27ee3429d9bc36e564df879eb2718cfaf7db7fc130caf25de93b",
        "Review memory compatibility changes",
    )
    copy = out / "memory.c"
    copy.write_bytes((h / "memory.c").read_bytes())
    subprocess.run(["git", "apply", "--check", patch], cwd=out, check=True)
    subprocess.run(["git", "apply", patch], cwd=out, check=True)
    require("madvise(ptr, size, MADV_DONTNEED) == 0" in copy.read_text(), "Patch did not apply")
    native = ["--target=aarch64-linux-android35", "-march=armv8-a", "-mno-outline-atomics"]
    args = [
        cc,
        *native,
        "-fPIE",
        "-ffunction-sections",
        "-fdata-sections",
        "-fvisibility=hidden",
        "-fstack-protector-strong",
        "-D_GNU_SOURCE",
        "-std=c23",
        "-O3",
        "-Werror",
        "-nostdlibinc",
        *flags,
    ]
    for path in includes:
        args += ["-isystem", path]
    obj = []
    args += ["-I", h]
    for src in [copy if x == "memory.c" else h / x for x in sources] + [lab / "compat_check.c"]:
        product = out / (src.stem + ".o")
        subprocess.run([*args, "-c", src, "-o", product], check=True, cwd=out)
        obj.append(product)
    binary = out / "allocator_check"
    subprocess.run(
        [
            cc,
            *native,
            "-nostdlib",
            "-fuse-ld=lld",
            "-pie",
            "-Wl,--gc-sections,-z,relro,-z,now",
            "-Wl,--dynamic-linker,/system/bin/linker64",
            crtbegin,
            *obj,
            async_lib,
            builtins,
            "-L",
            runtime,
            "-lc",
            "-lm",
            "-ldl",
            crtend,
            "-o",
            binary,
        ],
        check=True,
        cwd=out,
    )
    elf = subprocess.check_output(["readelf", "-W", "-l", "-d", "-s", binary], text=True)
    require(
        "Requesting program interpreter: /system/bin/linker64" in elf
        and all(
            re.search(r"\b" + f + r"$", elf, re.M)
            for f in ("h_malloc", "h_calloc", "h_free", "h_realloc")
        ),
        "Confirm standalone implementation",
    )
    (out / "probe.json").write_text(
        json.dumps(
            dict(
                standalone=True,
                system_image_changed=False,
                flags=flags,
                program_sha256=digest(binary),
                source_sha256=digest(lab / "compat_check.c"),
                memory_original=digest(h / "memory.c"),
                memory_test=digest(copy),
                patch_sha256=digest(patch),
                allocator_sha256=digest(h / "h_malloc.c"),
                class_region_gib=gib,
            ),
            indent=2,
        )
        + "\n"
    )
    print(gib, "GiB region. Program", digest(binary), binary.stat().st_size)


if __name__ == "__main__":
    os.umask(0o077)
    a = ArgumentParser(description=__doc__)
    a.add_argument("source", type=Path)
    a.add_argument(
        "runtime", type=Path, help="Extracted com.android.runtime/lib64/bionic directory"
    )
    a.add_argument("output", type=Path)
    a.add_argument("gib", type=int, choices=(1, 2))
    p = a.parse_args()
    build(p.source.resolve(), p.runtime.resolve(), p.output.resolve(), p.gib)
