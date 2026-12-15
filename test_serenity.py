import importlib.util
import os
import xml.etree.ElementTree as ET
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import serenity


class RedmiChecks(unittest.TestCase):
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
        for bits, machine in ((1, 40), (2, 183)):
            elf = bytearray(20)
            elf[:6] = b"\x7fELF" + bytes([bits, 1])
            elf[18] = machine
            serenity.check_runtime(elf, bits)
            elf[18] = 62  # x86-64
            with self.assertRaises(ValueError):
                serenity.check_runtime(elf, bits)

    def test_image_files(self):
        def read(path):
            if path.endswith("build.prop"):
                return b"ro.product.system.brand=PrivateOS\n"
            if path.endswith("libandroid_runtime.so"):
                wide = "/lib64/" in path
                return b"\x7fELF" + bytes([2 if wide else 1, 1]) + bytes(12) + bytes([183 if wide else 40, 0])
            if "Provision/" in path or "SdkSetup/" in path:
                return b""
            return b"present"

        serenity.check_files(read)
        for missing in ("PrivateOSControls", "SetupWizard2", "TrichromeWebViewDualArch", "33.0.cil",
                        "compatibility_matrix.7.xml", "bootanimation.zip", "com.android.vndk.v33"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                serenity.check_files(lambda p: b"" if missing in p else read(p))
        with self.assertRaises(ValueError):
            serenity.check_files(lambda p: b"present" if "SdkSetup/" in p else read(p))


class InterfaceChecks(unittest.TestCase):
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
                raise RuntimeError("simulated interruption")
        self.assertEqual(serenity.git(project, "status", "--porcelain"), "")

    def test_rejects_unreviewed_revision(self):
        with patch("serenity.git", return_value="0" * 40), self.assertRaises(ValueError):
            serenity.check_source(Path.cwd())


if __name__ == "__main__":
    unittest.main()
