import importlib.util
import io
import os
import struct
import xml.etree.ElementTree as ET
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import serenity


def arm_library(bits):
    """Small ELF test input with one file-backed executable PT_LOAD and a dynamic segment."""
    wide = bits == 2
    header = struct.Struct("<16sHHIQQQIHHHHHH" if wide else "<16sHHIIIIIHHHHHH")
    segment = struct.Struct("<IIQQQQQQ" if wide else "<IIIIIIII")
    ident = b"\x7fELF" + bytes([bits, 1, 1])
    offset = header.size + 2 * segment.size
    size = offset + 16
    elf = header.pack(ident, 3, 183 if wide else 40, 1, 0, header.size, 0, 0,
                      header.size, segment.size, 2, 0, 0, 0)
    if wide:
        elf += segment.pack(1, 5, 0, 0, 0, size, size, 4096)
        elf += segment.pack(2, 4, offset, offset, offset, 16, 16, 8)
    else:
        elf += segment.pack(1, 0, 0, 0, size, size, 5, 4096)
        elf += segment.pack(2, offset, offset, offset, 16, 16, 4, 8)
    return elf + bytes(16)


def webview_apk(libs, *, aligned=True):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as apk:
        apk.writestr("AndroidManifest.xml", b"fixture")
        for abi, data in libs.items():
            entry = zipfile.ZipInfo(f"lib/{abi}/libwebviewchromium.so")
            if aligned:
                # Android can load a stored library straight from a page-aligned ZIP entry.
                extra = -(stream.tell() + 30 + len(entry.filename) + 4) % 4096
                entry.extra = struct.pack("<HH", 0xCAFE, extra) + bytes(extra)
            apk.writestr(entry, data)
    stream.seek(0)
    return stream


class RedmiChecks(unittest.TestCase):
    def test_build_output_relative_and_host_tools(self):
        root = Path("/checkout")
        with patch.dict(os.environ, {"OUT_DIR": "/tmp/previous", "OUT_DIR_COMMON_BASE": "/tmp/common",
                                     "OFFICIAL_BUILD": "true", "ALLOW_MISSING_DEPENDENCIES": "true",
                                     "GSI_FILE_SYSTEM_TYPE": "erofs"}), \
             patch("serenity.subprocess.run") as run, patch("serenity.inspect_image") as inspect:
            serenity.build(root)
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["cwd"], root)
        env = run.call_args.kwargs["env"]
        self.assertEqual(env["OUT_DIR"], "out/serenity")
        for key in ("OUT_DIR_COMMON_BASE", "OFFICIAL_BUILD", "ALLOW_MISSING_DEPENDENCIES", "GSI_FILE_SYSTEM_TYPE"):
            self.assertNotIn(key, env)
        command = run.call_args.args[0][-1]
        targets = next(line.strip().split()[1:] for line in command.splitlines() if line.strip().startswith("m "))
        self.assertTrue({"systemimage", "checkvintf", "apexd_host", "deapexer",
                         "debugfs", "fsck.erofs", "avbtool"}.issubset(targets))
        inspect.assert_called_once_with(root / "out/serenity/target/product/generic_arm64/system.img")

    def test_stock_layout(self):
        self.assertEqual(serenity.system_limit(), 2650992640)
        self.assertEqual(serenity.system_limit() - serenity.PROFILE["group_unisoc"]["images"]["system"],
                         1283751936)

    def test_wrong_phone_or_software(self):
        values = serenity.expected_device()
        serenity.check_device(values)
        for name in values:
            with self.subTest(name=name), self.assertRaises(ValueError):
                serenity.check_device({**values, name: "different"})

    def test_size_boundaries(self):
        stock = serenity.PROFILE["group_unisoc"]["images"]["system"]
        limit = serenity.system_limit()
        self.assertIn("within the current", serenity.size_status(stock))
        for size in (stock + 1, limit):
            self.assertIn("too large for the current", serenity.size_status(size))
        with self.assertRaisesRegex(ValueError, "exceeds"):
            serenity.size_status(limit + 1)

    def test_wrong_or_sparse_image(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "system.img"
            for header in (b"PK\x03\x04", b"\x3a\xff\x26\xed", b""):
                with self.subTest(header=header), self.assertRaises(ValueError):
                    path.write_bytes(header + bytes(4096))
                    serenity.check_container(path)
            with path.open("wb") as stream:
                stream.seek(1080)
                stream.write(b"\x53\xef")
                stream.truncate(serenity.system_limit() + 4096)
            with self.assertRaisesRegex(ValueError, "exceeds"):
                serenity.check_container(path)

    def test_arm_elf(self):
        for bits in (1, 2):
            elf = arm_library(bits)
            serenity.check_runtime(elf, bits)
            header = 52 if bits == 1 else 64
            for length in (19, 20, header - 1, header + 7, len(elf) - 1):
                with self.subTest(bits=bits, length=length), self.assertRaises(ValueError):
                    serenity.check_runtime(elf[:length], bits)
            # Wrong class, byte order, versions, ET_REL, x86, program table bounds,
            # header sizes, count, missing PT_LOAD, or non-executable segment.
            for index, value in ((4, 3 - bits), (5, 2), (6, 0), (16, 1), (18, 62), (20, 0),
                                 (28 if bits == 1 else 32, 255), (header - 12, 0),
                                 (header - 10, 1), (header - 8, 0), (header, 0),
                                 (header + (24 if bits == 1 else 4), 4)):
                with self.subTest(bits=bits, index=index), self.assertRaises(ValueError):
                    broken = bytearray(elf)
                    broken[index] = value
                    serenity.check_runtime(broken, bits)

    def test_arm_load_segments_must_match_the_phones_pages(self):
        for bits, header, fmt, va, align in ((1, 52, "<I", 8, 28), (2, 64, "<Q", 16, 48)):
            for offset, value in ((va, 1), (align, 0), (align, 1024), (align, 6144)):
                with self.subTest(bits=bits, offset=offset, value=value):
                    elf = bytearray(arm_library(bits))
                    struct.pack_into(fmt, elf, header + offset, value)
                    with self.assertRaisesRegex(ValueError, "alignment"):
                        serenity.check_runtime(elf, bits)
            elf = bytearray(arm_library(bits))
            struct.pack_into(fmt, elf, header + align, 16384)
            serenity.check_runtime(elf, bits)

    def test_webview_has_two_different_arm_libraries(self):
        libs = {"armeabi-v7a": arm_library(1), "arm64-v8a": arm_library(2)}
        serenity.check_webview(webview_apk(libs))
        with self.assertRaisesRegex(ValueError, "alignment"):
            serenity.check_webview(webview_apk(libs, aligned=False))
        for abi in libs:
            with self.subTest(missing=abi), self.assertRaises(ValueError):
                serenity.check_webview(webview_apk({a: data for a, data in libs.items() if a != abi}))
            with self.subTest(swapped=abi), self.assertRaises(ValueError):
                other = next(data for a, data in libs.items() if a != abi)
                serenity.check_webview(webview_apk({**libs, abi: other}))
        with self.assertRaises(ValueError):
            serenity.check_webview(io.BytesIO(b"corrupt ZIP"))
        damaged = bytearray(webview_apk(libs).getvalue())
        damaged[damaged.index(libs["arm64-v8a"]) + len(libs["arm64-v8a"]) - 1] ^= 1
        with self.assertRaises(ValueError):
            serenity.check_webview(io.BytesIO(damaged))

    def test_image_files(self):
        def read(path):
            if path == "/system/product/etc/build.prop":
                return b"ro.product.first_api_level=35\n"
            if path.endswith("build.prop"):
                return b"ro.product.system.brand=PrivateOS\n"
            if path.endswith("libandroid_runtime.so"):
                return arm_library(2 if "/lib64/" in path else 1)
            if "Provision/" in path or "SdkSetup/" in path:
                return b""
            return b"present"

        serenity.check_files(read)
        for level in (b"", b"ro.product.first_api_level=33",
                      b"ro.product.first_api_level=35\nro.product.first_api_level=35"):
            with self.subTest(level=level), self.assertRaisesRegex(ValueError, "launch level"):
                serenity.check_files(lambda p: level if p.endswith("/product/etc/build.prop") else read(p))
        for base in ("/system/system_ext", "/system"):
            for suffix in (".apex", ".capex", "/apex_manifest.pb"):
                permitted = base + "/apex/com.android.vndk.v33" + suffix
                with self.subTest(valid=permitted):
                    serenity.check_files(lambda p: read(p) if "vndk" not in p or p == permitted else b"")
        for missing in ("PrivateOSControls", "SetupWizard2", "TrichromeWebViewDualArch", "33.0.cil",
                        "compatibility_matrix.7.xml", "product/etc/vintf/compatibility_matrix.xml",
                        "apns-conf.xml", "bootanimation.zip", "com.android.vndk.v33"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                serenity.check_files(lambda p: b"" if missing in p else read(p))
        with self.assertRaises(ValueError):
            serenity.check_files(lambda p: b"present" if "SdkSetup/" in p else read(p))


class InterfaceChecks(unittest.TestCase):
    def test_eea_matrix_has_only_reviewed_vendor_extensions(self):
        root = ET.parse(serenity.DATA / "eea-matrix.xml").getroot()
        self.assertEqual(root.get("type"), "framework")
        self.assertIsNone(root.get("level"))
        self.assertEqual(len(root.findall("hal")), 24)
        self.assertFalse(root.findall(".//regex-instance"))
        rows = set()
        for hal in root.findall("hal"):
            name = hal.findtext("name")
            self.assertTrue(name.startswith(("vendor.sprd.", "vendor.unisoc.", "vendor.xiaomi.")))
            for version, interface, instance in self.scan.declarations(hal):
                self.assertRegex(version, r"^\d+(?:\.\d+)?$")
                row = (hal.get("format"), name, version, interface, instance)
                self.assertNotIn(row, rows)
                rows.add(row)
        self.assertEqual(len(rows), 33)
        for n in (1, 2):
            self.assertIn(("aidl", "vendor.unisoc.hardware.radio.sim", "1", "IExtRadioSim", f"slot{n}"), rows)

    @classmethod
    def setUpClass(cls):
        path = serenity.DATA / "interfaces.py"
        spec = importlib.util.spec_from_file_location("interfaces", path)
        cls.scan = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.scan)

    def test_full_version_and_instance(self):
        hal = ET.fromstring("""<hal format="hidl"><name>android.hardware.camera.provider</name>
            <version>2.4-7</version><interface><name>ICameraProvider</name>
            <regex-instance>[^/]+/[0-9]+</regex-instance></interface></hal>""")
        matrix = ET.Element("compatibility-matrix")
        matrix.append(hal)
        for version, instance, status in (("2.4", "legacy/0", "listed"), ("2.7", "usb/1", "listed"),
                                          ("2.8", "legacy/0", "review"), ("3.4", "legacy/0", "review"),
                                          ("2.4", "legacy/0xxx", "review")):
            row = (hal.findtext("name"), "hidl", version, "ICameraProvider", instance)
            self.assertEqual(self.scan.compare(row, matrix), status)

    def test_dual_sim_default_aidl_version(self):
        hal = ET.fromstring("""<hal format="aidl"><interface><name>IRadioData</name>
            <instance>slot1</instance><instance>slot2</instance></interface></hal>""")
        self.assertEqual(list(self.scan.declarations(hal)),
                         [("1", "IRadioData", "slot1"), ("1", "IRadioData", "slot2")])


@unittest.skipUnless(os.getenv("SERENITY_SOURCE"), "Set SERENITY_SOURCE for a real pinned build/make tree")
class SourceChecks(unittest.TestCase):
    def test_overlay_and_cleanup_after_failure(self):
        root = Path(os.environ["SERENITY_SOURCE"]).resolve()
        project = root / "build/make"
        serenity.check_source(root)
        with self.assertRaisesRegex(RuntimeError, "simulated"):
            with serenity.patched(project):
                serenity.review(root)
                self.assertEqual((project / serenity.EEA_MATRIX).read_bytes(),
                                 (serenity.DATA / "eea-matrix.xml").read_bytes())
                raise RuntimeError("simulated interruption")
        self.assertFalse((project / serenity.EEA_MATRIX).exists())
        self.assertEqual(serenity.git(project, "status", "--porcelain"), "")

    def test_rejects_unreviewed_revision(self):
        with patch("serenity.git", return_value="0" * 40), self.assertRaises(ValueError):
            serenity.check_source(Path.cwd())


if __name__ == "__main__":
    unittest.main()
