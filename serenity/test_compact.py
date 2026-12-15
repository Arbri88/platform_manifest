"""The compact build must preserve prior images and reject unreviewed inputs."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import compact
import verify_vintf


class CompactChecks(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / "system.img"
        self.backup = self.root / "measured.img"

    def raw(self, magic="ext4"):
        data = bytearray(8192)
        if magic == "ext4":
            data[1080:1082] = b"\x53\xef"
        else:
            data[1024:1028] = b"\xe2\xe1\xf5\xe0"
        data[-64:-60] = b"AVBf"
        self.image.write_bytes(data)
        self.backup.write_bytes(data)

    def test_clean_build(self):
        compact.check_previous(self.image, None, 4096)
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.backup, 4096)
        self.image.symlink_to(self.backup)
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, None, 4096)

    def test_previous_backup(self):
        self.raw()
        compact.check_previous(self.image, self.backup, 4096)
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, None, 4096)
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.image, 4096)
        self.backup.unlink()
        os.link(self.image, self.backup)
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.backup, 4096)

    def test_wrong_or_unneeded_backup(self):
        self.raw()
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.backup, 8192)
        self.backup.write_bytes(b"stale")
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.backup, 4096)
        self.raw("erofs")
        with self.assertRaises(ValueError):
            compact.check_previous(self.image, self.backup, 4096)

    def test_mismatched_input(self):
        files = {f"vendor/etc/vintf/{n}.xml": b"<manifest/>" for n in range(40)}
        with self.assertRaisesRegex(ValueError, "vendor or ODM"):
            verify_vintf.check_baseline(files, b"unverified", "unverified")

    def test_build_keeps_failed_inspection(self):
        self.raw("erofs")
        with patch("compact.subprocess.run") as proc:
            proc.return_value.returncode = 1
            with self.assertRaises(SystemExit) as result:
                compact.compile_candidate(
                    self.root, self.image, self.root / "result", self.root / "inputs"
                )
            self.assertEqual(result.exception.code, 1)
            self.assertEqual(proc.call_count, 2)
            self.assertIn("--image", proc.call_args.args[0])
