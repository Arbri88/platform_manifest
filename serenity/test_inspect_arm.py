import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import inspect_arm as a


class AuditTests(unittest.TestCase):
    def test_magic_and_footer(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "system.img"
            for start, magic, name in [
                (1080, b"\x53\xef", "ext4"),
                (1024, b"\xe2\xe1\xf5\xe0", "erofs"),
            ]:
                raw = bytearray(4096)
                raw[start : start + len(magic)] = magic
                f.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "footer"):
                    a.identify(f)
                raw[-64:-60] = b"AVBf"
                f.write_bytes(raw)
                self.assertEqual(a.identify(f), name)
                raw[:4] = b"\x3a\xff\x26\xed"
                f.write_bytes(raw)
                with self.assertRaisesRegex(ValueError, "Sparse"):
                    a.identify(f)

    def test_size_boundaries(self):
        self.assertEqual(a.fit(10, 10, 30), "within-stock-allocation")
        self.assertEqual(a.fit(11, 10, 30), "exceeds-partition")
        self.assertEqual(a.fit(30, 10, 30), "exceeds-partition")
        self.assertEqual(a.fit(31, 10, 30), "exceeds-group")
        with self.assertRaises(ValueError):
            a.fit(0, 10, 30)

    def test_refuse_unsigned(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch("inspect_arm.subprocess.run") as p,
            patch("inspect_arm.subprocess.check_output", return_value="Algorithm: NONE"),
        ):
            with self.assertRaisesRegex(ValueError, "signature"):
                a.avb_check("image", Path(d), Path(d))
            p.assert_not_called()

    def test_extraction_requires_real_contents(self):
        with tempfile.TemporaryDirectory() as d, patch("inspect_arm.subprocess.run") as p:
            dest = Path(d) / "extract"
            dest.mkdir()
            with self.assertRaisesRegex(ValueError, "incomplete"):
                a.extract("system.img", "ext4", Path(d), dest, Path(d) / "log")
            args = p.call_args.args[0]
            self.assertNotIn("-w", args)
            self.assertTrue(any(str(arg).startswith("rdump /system ") for arg in args))

    def test_pinned_key_required(self):
        header = (
            "Algorithm: SHA256_RSA4096\nFlags: 0\nHashtree descriptor:\n"
            "  Partition Name: system\n  Hash Algorithm: sha256\n"
        )
        host = Path("/src/out/serenity/host/linux-x86")
        with (
            tempfile.TemporaryDirectory() as d,
            patch("inspect_arm.subprocess.run") as run,
            patch("inspect_arm.subprocess.check_output", return_value=header),
            patch("inspect_arm.digest", return_value="different"),
        ):
            with self.assertRaisesRegex(ValueError, "key"):
                a.avb_check("image", host, Path(d))
            run.assert_not_called()
            with patch("inspect_arm.digest", return_value=a.PUBLIC_KEY_SHA):
                a.avb_check("image", host, Path(d))
            call = run.call_args.args[0]
            self.assertEqual(
                call[call.index("--key") + 1],
                Path("/src/external/avb/test/data/testkey_rsa4096_pub.pem"),
            )
            self.assertTrue(run.call_args.kwargs["check"])
