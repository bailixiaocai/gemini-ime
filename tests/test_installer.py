"""Unit and UI smoke tests for the standalone installer, drive picker, and uninstaller."""

import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtWidgets import QApplication

from config import ConfigManager
from engine.memory_store import MemoryStore
from installer.installer_core import (
    GEMINI_TIP_ID,
    DriveInfo,
    default_install_dir,
    detect_dev_repo_dir,
    list_available_drives,
    resolve_browse_dir,
    safe_extract_payload,
)
from installer.setup_gui import SetupWindow
from installer.uninstall_gui import UninstallDialog
from ui.manager_dialog import ManagerDialog


class TestGeminiInstaller(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_drives_and_browse_dir_normalization(self) -> None:
        drives = list_available_drives()
        self.assertGreaterEqual(len(drives), 1)
        self.assertTrue(any(d.letter.upper() == "C" for d in drives))

        def_dir = default_install_dir()
        self.assertTrue(os.path.isabs(def_dir))
        self.assertTrue(def_dir.lower().endswith("geminiime"))

        self.assertEqual(os.path.normpath(resolve_browse_dir("D:\\")), os.path.normpath(r"D:\GeminiIME"))
        self.assertEqual(
            os.path.normpath(resolve_browse_dir(r"D:\Software")),
            os.path.normpath(r"D:\Software\GeminiIME"),
        )
        self.assertEqual(
            os.path.normpath(resolve_browse_dir(r"E:\Custom\GeminiIME")),
            os.path.normpath(r"E:\Custom\GeminiIME"),
        )

    def test_safe_extract_payload_install_and_upgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = os.path.join(tmp, "payload.zip")
            dest_dir = os.path.join(tmp, "GeminiIME")
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("GeminiIME.exe", b"EXE_V1")
                zf.writestr("_internal/assets/tsf/GeminiTSF.dll", b"DLL_V1")

            cnt1 = safe_extract_payload(zip_path, dest_dir)
            self.assertEqual(cnt1, 2)
            with open(os.path.join(dest_dir, "GeminiIME.exe"), "rb") as f:
                self.assertEqual(f.read(), b"EXE_V1")

            # Overwrite upgrade with V2
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("GeminiIME.exe", b"EXE_V2")
                zf.writestr("_internal/assets/tsf/GeminiTSF.dll", b"DLL_V2")

            cnt2 = safe_extract_payload(zip_path, dest_dir)
            self.assertEqual(cnt2, 2)
            with open(os.path.join(dest_dir, "GeminiIME.exe"), "rb") as f:
                self.assertEqual(f.read(), b"EXE_V2")

    def test_setup_uninstall_and_manager_update_tab_ui(self) -> None:
        win = SetupWindow()
        win.show()
        self.app.processEvents()
        self.assertGreaterEqual(win.width(), 600)
        self.assertEqual(win.pages.count(), 3)

        # Pick C drive button programmatically if present
        win._on_pick_drive(DriveInfo(letter="C", root="C:\\", free_gb=50.0, total_gb=200.0))
        self.assertIn("GeminiIME", win.path_edit.text())
        self.assertTrue(win.path_edit.text().upper().startswith("C:"))

        win._on_pick_drive(DriveInfo(letter="D", root="D:\\", free_gb=120.0, total_gb=500.0))
        self.assertEqual(os.path.normpath(win.path_edit.text()), os.path.normpath(r"D:\GeminiIME"))
        win.close()

        udlg = UninstallDialog(install_dir=r"D:\GeminiIME")
        udlg.show()
        self.app.processEvents()
        self.assertTrue(udlg.chk_keep_data.isChecked())
        udlg.close()

        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(os.path.join(tmp, "config.json"))
            mem = MemoryStore(os.path.join(tmp, "user.db"))
            dlg = ManagerDialog(cfg, mem)
            self.assertEqual(dlg.tabs.count(), 4)
            dlg.tabs.setCurrentIndex(3)
            self.app.processEvents()
            self.assertIsNotNone(dlg.btn_check_update)
            self.assertIsNotNone(dlg.lbl_update_status)
            self.assertIsNotNone(dlg.update_progress)
            self.assertIsNotNone(dlg.btn_download_update)
            dlg.close()
            mem.close()

    def test_updater_version_parsing_and_release_payload(self) -> None:
        from installer.updater import is_newer_version, parse_release_payload, parse_version

        self.assertEqual(parse_version("v4.2.0"), (4, 2, 0))
        self.assertEqual(parse_version("4.10.1"), (4, 10, 1))
        self.assertTrue(is_newer_version("v4.2.0", "4.1.2"))
        self.assertTrue(is_newer_version("v4.10.0", "4.2.0"))
        self.assertFalse(is_newer_version("v4.2.0", "4.2.0"))
        self.assertFalse(is_newer_version("v4.1.9", "4.2.0"))

        payload = {
            "tag_name": "v4.2.0",
            "name": "Gemini 智能输入法 v4.2.0",
            "body": "新增在线检查更新",
            "html_url": "https://github.com/bailixiaocai/gemini-ime/releases/tag/v4.2.0",
            "assets": [
                {
                    "name": "notes.txt",
                    "browser_download_url": "https://example.com/notes.txt",
                    "size": 100,
                },
                {
                    "name": "GeminiIME-v4.2.0-Setup.exe",
                    "browser_download_url": "https://example.com/GeminiIME-v4.2.0-Setup.exe",
                    "size": 79374475,
                },
            ],
        }
        rel = parse_release_payload(payload)
        self.assertEqual(rel.tag_name, "v4.2.0")
        self.assertEqual(rel.version, "4.2.0")
        self.assertEqual(rel.asset_name, "GeminiIME-v4.2.0-Setup.exe")
        self.assertEqual(rel.asset_size, 79374475)

    def test_tip_id_matches_tsf_and_input_dll_available(self) -> None:
        import ctypes
        import re

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "tsf", "tsf_defs.h"), "r", encoding="utf-8") as f:
            hdr = f.read()
        guids = re.findall(r"\{[0-9A-Fa-f\-]{36}\}", hdr)
        self.assertIn("{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}", guids)
        self.assertIn("{8F5B7021-AC3D-4E9F-B246-7D3CA102F953}", guids)
        self.assertEqual(
            GEMINI_TIP_ID,
            "0804:{7E4A6F10-9B2C-4D8E-A135-6C2B90F1E842}{8F5B7021-AC3D-4E9F-B246-7D3CA102F953}",
        )
        input_dll = ctypes.WinDLL("input.dll")
        self.assertTrue(hasattr(input_dll, "InstallLayoutOrTip"))

    def test_dev_repo_detection_and_completion_page_github_toggle(self) -> None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertEqual(os.path.normpath(detect_dev_repo_dir(root) or ""), os.path.normpath(root))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(detect_dev_repo_dir(tmp))

        win_dev = SetupWindow(dev_repo_dir=root)
        win_dev.show()
        win_dev._on_install_ok({"install_dir": r"D:\GeminiIME", "user_data_dir": r"C:\Users\test\AppData\Local\GeminiIME"})
        self.app.processEvents()
        self.assertTrue(win_dev.dev_sync_box.isVisible())
        self.assertTrue(win_dev.chk_sync_github.isChecked())
        win_dev.close()

        win_user = SetupWindow(dev_repo_dir="")
        win_user.show()
        win_user._on_install_ok({"install_dir": r"D:\GeminiIME", "user_data_dir": r"C:\Users\test\AppData\Local\GeminiIME"})
        self.app.processEvents()
        self.assertFalse(win_user.dev_sync_box.isVisible())
        win_user.close()

    def test_launch_github_publish_auto_closes_on_success(self) -> None:
        import base64
        from unittest.mock import patch

        from installer.installer_core import launch_github_publish

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        captured: dict = {}

        def fake_popen(cmd, **kwargs):
            captured["cmd"] = cmd
            captured["kwargs"] = kwargs
            return None

        with patch("installer.installer_core.subprocess.Popen", side_effect=fake_popen):
            ok = launch_github_publish(root, "4.2.2", "测试发布")

        self.assertTrue(ok)
        cmd = captured["cmd"]
        self.assertNotIn("-NoExit", cmd)
        enc_idx = cmd.index("-EncodedCommand") + 1
        decoded = base64.b64decode(cmd[enc_idx]).decode("utf-16-le")
        self.assertIn("Start-Sleep", decoded)
        self.assertIn("catch", decoded)
        self.assertIn("Read-Host", decoded)


if __name__ == "__main__":
    unittest.main()
