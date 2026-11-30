"""
Tests for the file system manager: paths, drives and system-folder protection.

Every test builds its own temporary drives, and points the protection at a
fake system folder inside them, so a failing test can never touch the real
aPEOSI files.

Run from the project folder:   python -m unittest discover tests
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from devices.internal.A.apeos.system2.sys.filesys_mgr import FileSystemManager  # noqa: E402


class FileSystemTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.a = os.path.join(root, "devices", "internal", "A")
        self.b = os.path.join(root, "devices", "external", "B")
        for folder in ("apeos/system2", "basic", "user"):
            os.makedirs(os.path.join(self.a, folder))
        os.makedirs(os.path.join(self.b, "games", "old"))
        with open(os.path.join(self.a, "apeos", "system2", "kernel.txt"), "w") as f:
            f.write("the OS")
        with open(os.path.join(self.a, "basic", "note.txt"), "w") as f:
            f.write("hello")
        with contextlib.redirect_stdout(io.StringIO()):
            self.fs = FileSystemManager(None, root)
        self.fs.system_path = os.path.join(self.a, "apeos")   # the fake OS folder

    def tearDown(self):
        self.tmp.cleanup()

    def cwd(self):
        return self.fs.get_full_current_path()


class TestPaths(FileSystemTest):
    def test_cd_within_a_drive(self):
        self.assertIsNone(self.fs.change_directory("basic"))
        self.assertEqual(self.cwd(), "A:/basic")
        self.assertIsNone(self.fs.change_directory(".."))
        self.assertEqual(self.cwd(), "A:/")

    def test_dotdot_stops_at_the_root(self):
        self.assertIsNone(self.fs.change_directory(".."))
        self.assertEqual(self.cwd(), "A:/")
        self.fs.change_directory("basic")
        self.assertIsNone(self.fs.change_directory("../../../.."))
        self.assertEqual(self.cwd(), "A:/")

    def test_cd_to_another_drive(self):
        self.fs.change_directory("basic")
        self.assertIsNone(self.fs.change_directory("B:/games"))
        self.assertEqual(self.cwd(), "B:/games")
        self.assertIsNone(self.fs.change_directory("old"))
        self.assertEqual(self.cwd(), "B:/games/old")
        self.assertIsNone(self.fs.change_directory("A:"))
        self.assertEqual(self.cwd(), "A:/")
        self.assertIsNone(self.fs.change_directory("b:"))       # lower-case drive letters work
        self.assertEqual(self.cwd(), "B:/")

    def test_backslashes_and_absolute_paths(self):
        self.fs.change_directory("B:\\games\\old")
        self.assertEqual(self.cwd(), "B:/games/old")
        self.fs.change_directory("/")
        self.assertEqual(self.cwd(), "B:/")

    def test_bad_targets(self):
        self.assertIn("Drive 'Z:' not found", self.fs.change_directory("Z:/x"))
        self.assertIn("not a directory", self.fs.change_directory("A:/basic/note.txt"))
        self.assertIn("not a directory", self.fs.change_directory("nowhere"))
        self.assertEqual(self.cwd(), "A:/")

    def test_reading_across_drives(self):
        self.fs.change_directory("B:")
        self.assertEqual(self.fs.read_file("A:/basic/note.txt"), "hello")
        self.assertTrue(self.fs.read_file("../A:/x").startswith("Error"))

    def test_drive_letters_inside_a_path_are_refused(self):
        # On Windows, "C:" inside a path would jump to another host drive.
        for path in ("../C:/x", "basic/C:/Windows", "A:/basic/D:"):
            self.assertIsNone(self.fs._get_host_path(path), path)
        self.assertIn("invalid", self.fs.change_directory("../C:/"))
        self.assertEqual(self.cwd(), "A:/")


class TestSystemProtection(FileSystemTest):
    def assert_os_intact(self):
        self.assertTrue(os.path.exists(os.path.join(self.a, "apeos", "system2", "kernel.txt")))

    def test_deleting_the_os_is_refused(self):
        for attempt in (self.fs.force_delete("apeos"),
                        self.fs.force_delete("A:/apeos/system2/kernel.txt"),
                        self.fs.force_delete("basic/../apeos"),
                        self.fs.force_delete("/"),                 # the drive that holds the OS
                        self.fs.move_to_trash("apeos/system2"),
                        self.fs.remove_directory("apeos/system2"),
                        self.fs.write_file("apeos/evil.txt", "x"),
                        self.fs.create_directory("apeos/new")):
            self.assertIn("Access denied", attempt)
        self.assert_os_intact()
        self.assertFalse(os.path.exists(os.path.join(self.a, "apeos", "evil.txt")))

    def test_user_files_still_work(self):
        self.assertIsNone(self.fs.write_file("basic/new.txt", "data"))
        self.assertIsNone(self.fs.create_directory("basic/sub"))
        self.assertIsNone(self.fs.remove_directory("basic/sub"))
        self.assertIsNone(self.fs.move_to_trash("basic/new.txt"))
        self.assertIsNone(self.fs.force_delete("A:/basic/note.txt"))
        self.assertIsNone(self.fs.force_delete("B:/games/old"))     # other drives are not protected
        self.assert_os_intact()

    def test_trashbin_cannot_swallow_itself(self):
        self.assertIn("contains the trashbin", self.fs.move_to_trash("user"))


if __name__ == "__main__":
    unittest.main()
