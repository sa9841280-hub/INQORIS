import base64
import contextlib
import io
import os
import secrets
import stat
import tempfile
import unittest
from argparse import Namespace

from chaosmind.cli import cmd_doctor
from chaosmind.collab.backup import backup_sqlite, restore_sqlite
from chaosmind.collab.db import Database
from chaosmind.collab.security import (
    _local_secret_key_bytes,
    local_master_key_source,
    user_key_dir,
    user_master_key_path,
    windows_acl_command,
)
from chaosmind.collab.service import PlatformService


class TestPhase113KeyProtection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old_env = dict(os.environ)
        os.environ.pop("INQORIS_SECRET_MASTER_KEY", None)
        for key in list(os.environ):
            if key.startswith("INQORIS_SECRET_KEY_V"):
                del os.environ[key]
        self.xdg = os.path.join(self.tmp.name, "xdg")
        os.environ["XDG_DATA_HOME"] = self.xdg
        self.db_path = os.path.join(self.tmp.name, "phase113.db")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)

    def _make_service(self):
        svc = PlatformService(db_path=self.db_path)
        self.addCleanup(svc.close)
        return svc

    def test_new_key_created_in_user_key_folder(self):
        svc = self._make_service()
        _local_secret_key_bytes(svc.db)
        expected = user_master_key_path()
        self.assertTrue(os.path.isfile(expected))
        self.assertEqual(os.path.dirname(expected), user_key_dir())
        self.assertFalse(os.path.exists(
            os.path.join(self.tmp.name, ".secret_master.key")))

    def test_legacy_key_is_still_read_and_not_deleted(self):
        legacy_path = os.path.join(self.tmp.name, ".secret_master.key")
        key = base64.urlsafe_b64encode(secrets.token_bytes(32))
        with open(legacy_path, "wb") as fh:
            fh.write(key)
        user_path = user_master_key_path()
        if os.path.exists(user_path):
            os.unlink(user_path)
        svc = self._make_service()
        self.assertEqual(_local_secret_key_bytes(svc.db), key)
        self.assertTrue(os.path.exists(legacy_path))

    def test_doctor_names_key_source(self):
        svc = self._make_service()
        _local_secret_key_bytes(svc.db)
        svc.close()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmd_doctor(Namespace(db=self.db_path))
        output = buf.getvalue()
        self.assertIn("key source:", output)
        self.assertIn(user_master_key_path(), output)

    def test_key_file_mode_on_posix(self):
        if os.name == "nt":
            self.skipTest("POSIX mode check")
        svc = self._make_service()
        _local_secret_key_bytes(svc.db)
        mode = stat.S_IMODE(os.stat(user_master_key_path()).st_mode)
        self.assertEqual(mode, 0o600)

    def test_windows_acl_command_for_path_with_spaces(self):
        path = r"C:\Users\Alice Smith\keys\secret_master.key"
        self.assertEqual(
            windows_acl_command(path),
            ["icacls", path, "/inheritance:r", "/grant:r",
             "%s:(F)" % __import__("getpass").getuser()],
        )

    def test_restore_success_removes_safety_copy(self):
        svc = self._make_service()
        svc.close()
        backup_path = os.path.join(self.tmp.name, "backup.db")
        backup_sqlite(self.db_path, backup_path)
        restore_sqlite(backup_path, self.db_path, overwrite=True)
        self.assertFalse(os.path.exists(self.db_path + ".pre-restore"))

    def test_restore_failure_keeps_safety_copy(self):
        svc = self._make_service()
        svc.close()
        backup_path = os.path.join(self.tmp.name, "backup.db")
        backup_sqlite(self.db_path, backup_path)

        import chaosmind.collab.backup as backup_mod
        original_replace = backup_mod.os.replace
        calls = {"count": 0}

        def fake_replace(src, dst):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("forced failure")
            return original_replace(src, dst)

        backup_mod.os.replace = fake_replace
        self.addCleanup(setattr, backup_mod.os, "replace", original_replace)
        with self.assertRaises(Exception):
            restore_sqlite(backup_path, self.db_path, overwrite=True)
        self.assertTrue(os.path.exists(self.db_path + ".pre-restore"))


if __name__ == "__main__":
    unittest.main()
