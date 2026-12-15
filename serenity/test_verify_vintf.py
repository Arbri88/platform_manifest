import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import verify_vintf as v


class MetadataChecks(unittest.TestCase):
    def test_does_not_confuse_failure_with_a_pass(self):
        for rc, text, expected in (
            (0, "COMPATIBLE\n", "compatible"),
            (65, "INCOMPATIBLE\n", "incompatible"),
            (1, "COMPATIBLE", "inconclusive"),
            (0, "INCOMPATIBLE", "inconclusive"),
            (0, "", "inconclusive"),
            (70, "error", "inconclusive"),
        ):
            with self.subTest(rc=rc, text=text):
                self.assertEqual(v.verdict(rc, text), expected)

    def test_stock_and_gsi_mapping(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            candidate = root / "image/system"
            for part in [
                "stock/system",
                "stock/system_ext",
                "stock/product",
                "stock/vendor",
                "stock/odm",
                "image/system",
                "image/system/system_ext",
                "image/system/product",
            ]:
                vintf = root / part / "etc/vintf"
                vintf.mkdir(parents=True)
                (vintf / "manifest.xml").write_text("<manifest/>")
            stock = v.paths(root)
            gsi = v.paths(root, candidate)
            for part in ("vendor", "odm"):
                self.assertEqual(stock[part], gsi[part])
            self.assertEqual(gsi["system"], candidate)
            for part in ("product", "system_ext"):
                self.assertEqual(gsi[part], candidate / part)
                self.assertNotEqual(stock[part], gsi[part])
            (candidate / "etc/vintf/manifest.xml").unlink()
            with self.assertRaises(ValueError):
                v.paths(root, candidate)

    def test_kernel_and_sku(self):
        p = {
            "ro.product.first_api_level": "35",
            "ro.boot.product.hardware.sku": "serenity_EEA",
            "ro.boot.product.vendor.sku": "",
        }
        cmd = v.arguments(
            Path("host"), Path("in"), {"vendor": Path("v")}, p, "5.15.149-android13-8-test"
        )
        for arg in (
            "ro.product.first_api_level=35",
            "ro.boot.product.hardware.sku=serenity_EEA",
            "ro.boot.product.vendor.sku=",
            "5.15.149-android13-8-test:in/kernel.config",
            "/vendor:v",
        ):
            self.assertIn(arg, cmd)
        p.pop("ro.boot.product.vendor.sku")
        with self.assertRaises(KeyError):
            v.arguments(Path("host"), Path("in"), {}, p, "5.15.149")

    def test_apex_inventory(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            f = root / "apex-info-list.xml"
            active = '<apex-info moduleName="android" isActive="true"/>'
            for fragment in ("", active * 2, active.replace("true", "false")):
                f.write_text("<apex-info-list>" + fragment + "</apex-info-list>")
                with self.assertRaises(ValueError):
                    v.apex_count(root)
            f.write_text("<apex-info-list>" + active + "</apex-info-list>")
            self.assertEqual(v.apex_count(root), 1)

    def test_no_payload_is_a_failure(self):
        with TemporaryDirectory() as td, patch("verify_vintf.subprocess.run") as proc:
            with self.assertRaises(ValueError):
                v.activate(Path("host"), {"system": Path(td)}, Path("apex"))
            proc.assert_not_called()

    def test_changed_capture_fails(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            p = root / "props"
            p.write_bytes(b"35")
            (root / "SHA256SUMS").write_text(v.digest(p) + "  props\n")
            p.write_bytes(b"33")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                v.inputs(root)
