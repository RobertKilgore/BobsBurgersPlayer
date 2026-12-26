import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import Mock, patch

from player.appliance import build_command, load_settings
import player.appliance_supervisor as supervisor


class ApplianceSupervisorTests(unittest.TestCase):
    def test_loads_settings_from_json(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "settings.json"
            path.write_text(json.dumps({"media_directory": "/media/test"}), encoding="utf-8")

            self.assertEqual(load_settings(path), {"media_directory": "/media/test"})

    def test_builds_silent_player_command(self):
        settings = {
            "media_directory": "/media/bobs-burgers",
            "library": "/opt/bobs-burgers/data/library.json",
            "state": "/opt/bobs-burgers/data/playback_state.json",
        }

        command = build_command(settings)

        self.assertIn("-m", command)
        self.assertIn("player.app", command)
        self.assertIn("--appliance", command)
        self.assertIn("/media/bobs-burgers", command)

    def test_missing_media_directory_is_rejected(self):
        with self.assertRaises(ValueError):
            build_command({})

    def test_installers_preserve_git_and_data(self):
        repository_root = Path(__file__).resolve().parents[1]
        for relative_script in (
            "deploy/install_appliance.sh",
            "deploy/install_appliance_no_rsync.sh",
        ):
            script = (repository_root / relative_script).read_text(encoding="utf-8")
            self.assertNotIn("rm -rf /opt/bobs-burgers/.git", script)
            self.assertNotIn("rm -rf /opt/bobs-burgers/*", script)

    def test_kiosk_boot_options_use_debian_grub_dropin(self):
        repository_root = Path(__file__).resolve().parents[1]
        grub_options = (repository_root / "deploy/grub/50_bobs-burgers.cfg").read_text(encoding="utf-8")
        for relative_script in (
            "deploy/install_appliance.sh",
            "deploy/install_appliance_no_rsync.sh",
            "deploy/restart_kiosk.sh",
        ):
            script = (repository_root / relative_script).read_text(encoding="utf-8")
            self.assertIn("/etc/default/grub.d", script)
            self.assertNotIn(
                "install -m 0644 deploy/grub/50_bobs-burgers.cfg /etc/grub.d",
                script,
            )
            self.assertIn('quiet_boot="1"', script)
            self.assertIn("/usr/share/initramfs-tools/scripts/functions", script)
            self.assertIn("update-initramfs -u -k all", script)
        self.assertIn("quiet loglevel=3", grub_options)
        self.assertNotIn("splash", grub_options)
        self.assertNotIn("fsck.mode=skip", grub_options)
        restart = (repository_root / "deploy/restart_kiosk.sh").read_text(encoding="utf-8")
        self.assertIn("systemctl mask", restart)
        self.assertIn("plymouth-start.service", restart)
        self.assertIn("NetworkManager-wait-online.service", restart)
        self.assertIn('quiet_boot="1"', restart)
        self.assertIn('logsave -a \\$FSCK_LOGFILE fsck', restart)
        self.assertIn("update-initramfs -u -k all", restart)
        mpv_ipc = (repository_root / "player/mpv_ipc.py").read_text(encoding="utf-8")
        self.assertIn('"--cursor-autohide=always"', mpv_ipc)
        recovery = (repository_root / "deploy/recover_appliance.sh").read_text(encoding="utf-8")
        self.assertIn("update-grub", recovery)

    def test_authentication_dialog_stays_below_fullscreen_player(self):
        repository_root = Path(__file__).resolve().parents[1]
        config = ET.parse(repository_root / "deploy/openbox/rc.xml").getroot()
        namespace = {"openbox": "http://openbox.org/3.4/rc"}
        application = config.find(
            "openbox:applications/openbox:application[@title='Authenticate']",
            namespace,
        )

        self.assertIsNotNone(application)
        self.assertEqual(application.findtext("openbox:layer", namespaces=namespace), "below")
        self.assertEqual(application.findtext("openbox:focus", namespaces=namespace), "no")

    def test_installers_disable_only_network_online_wait(self):
        repository_root = Path(__file__).resolve().parents[1]
        for relative_script in (
            "deploy/install_appliance.sh",
            "deploy/install_appliance_no_rsync.sh",
            "deploy/restart_kiosk.sh",
        ):
            script = (repository_root / relative_script).read_text(encoding="utf-8")
            self.assertIn("systemctl disable NetworkManager-wait-online.service", script)
            self.assertNotIn("systemctl disable NetworkManager.service", script)

    def test_restart_kiosk_explicitly_restores_service(self):
        repository_root = Path(__file__).resolve().parents[1]
        script = (repository_root / "deploy/restart_kiosk.sh").read_text(encoding="utf-8")
        self.assertIn("systemctl unmask bobs-burgers.service", script)
        self.assertIn("systemctl enable bobs-burgers.service", script)
        self.assertIn("systemctl restart bobs-burgers.service", script)
        self.assertIn("[[ ! -e \"$PROJECT/data/editing_mode.marker\" ]]", script)

    def test_key_recovery_and_systemd_wait_for_display(self):
        repository_root = Path(__file__).resolve().parents[1]
        mpv_player = (repository_root / "player/mpv_player.py").read_text(encoding="utf-8")
        mpv_ipc = (repository_root / "player/mpv_ipc.py").read_text(encoding="utf-8")
        unit = (repository_root / "deploy/systemd/bobs-burgers.service").read_text(encoding="utf-8")
        restart = (repository_root / "deploy/restart_kiosk.sh").read_text(encoding="utf-8")
        self.assertIn("/usr/local/sbin/bobs-burgers-recover", mpv_player)
        self.assertIn('"--vo=gpu", "--gpu-context=x11egl"', mpv_ipc)
        self.assertIn('sys.platform.startswith("linux")', mpv_ipc)
        self.assertIn("ExecStartPre=/bin/sh", unit)
        self.assertIn("XDG_RUNTIME_DIR=/run/user/@BOBS_UID@", unit)
        self.assertIn("loginctl list-sessions --no-legend", unit)
        self.assertIn("bobs[[:space:]]+seat0", unit)
        self.assertIn('$(id -u bobs)', restart)
        self.assertIn("systemctl restart lightdm", restart)
        self.assertIn('loginctl list-sessions --no-legend', restart)
        supervisor = (repository_root / "player/appliance_supervisor.py").read_text(encoding="utf-8")
        player_start = supervisor.split("process = subprocess.Popen(", 1)[1].split("process.wait()", 1)[0]
        self.assertNotIn("stderr=subprocess.DEVNULL", player_start)
        self.assertNotIn("stderr=subprocess.DEVNULL", mpv_ipc)

    def test_recovery_preserves_lightdm_seat(self):
        repository_root = Path(__file__).resolve().parents[1]
        recovery = (repository_root / "deploy/recover_appliance.sh").read_text(encoding="utf-8")
        restart = (repository_root / "deploy/restart_kiosk.sh").read_text(encoding="utf-8")
        for script in (recovery, restart):
            self.assertNotIn("systemctl stop lightdm", script)
            self.assertNotIn("loginctl terminate-seat seat0", script)

    def test_lightdm_switches_sessions_and_keys_recover(self):
        repository_root = Path(__file__).resolve().parents[1]
        recovery = (repository_root / "deploy/recover_appliance.sh").read_text(encoding="utf-8")
        restart = (repository_root / "deploy/restart_kiosk.sh").read_text(encoding="utf-8")
        mpv_player = (repository_root / "player/mpv_player.py").read_text(encoding="utf-8")
        mpv_ipc = (repository_root / "player/mpv_ipc.py").read_text(encoding="utf-8")
        self.assertIn("systemctl restart lightdm", recovery)
        self.assertIn("systemctl restart lightdm", restart)
        self.assertIn('loginctl list-sessions --no-legend', restart)
        self.assertNotIn("dm-tool switch-to-greeter", recovery)
        self.assertNotIn("dm-tool switch-to-greeter", restart)
        self.assertIn('on_key_press("Ctrl+Alt+r")', mpv_player)
        self.assertIn('"Ctrl+Alt+r": "bbp-editing-mode"', mpv_ipc)

    def test_recovery_detaches_before_stopping_appliance_service(self):
        repository_root = Path(__file__).resolve().parents[1]
        recovery = (repository_root / "deploy/recover_appliance.sh").read_text(encoding="utf-8")
        detach = recovery.index("systemd-run --quiet --collect")
        stop_service = recovery.index("systemctl disable --now bobs-burgers.service")
        self.assertLess(detach, stop_service)
        self.assertIn("bobs-burgers\\.service", recovery)

    def test_pause_display_seconds_environment(self):
        with patch.dict(os.environ, {"PAUSE_DISPLAY_SECONDS": "2"}, clear=False):
            self.assertEqual(supervisor.get_pause_display_seconds(), "2.0")
        with patch.dict(os.environ, {"PAUSE_DISPLAY_SECONDS": "invalid"}, clear=False):
            self.assertEqual(supervisor.get_pause_display_seconds(), "60.0")
        with patch.dict(os.environ, {"PAUSE_DISPLAY_SECONDS": "-5"}, clear=False):
            self.assertEqual(supervisor.get_pause_display_seconds(), "0.0")


class ApplianceEditingModeTests(unittest.TestCase):
    def test_marker_path_is_detectable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            marker = Path(temporary_directory) / "editing_mode.marker"
            marker.write_text("editing", encoding="utf-8")

            self.assertTrue(supervisor.editing_mode_active(marker))

    @patch("player.appliance_supervisor.subprocess.Popen")
    @patch("player.appliance_supervisor.shutil.which", return_value="/usr/bin/sudo")
    @patch("player.appliance_supervisor.Path.is_file", return_value=True)
    def test_marker_starts_full_desktop_recovery(self, _is_file, _which, popen):
        self.assertTrue(supervisor.start_full_desktop_recovery())
        popen.assert_called_once()

    def test_supervisor_refreshes_library_before_starting_player(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            media_path = root / "media"
            library_path = root / "data" / "library.json"
            process = Mock()
            process.wait.side_effect = KeyboardInterrupt

            with (
                patch.object(supervisor, "PROJECT_ROOT", root),
                patch.object(
                    supervisor,
                    "read_settings",
                    return_value={
                        "media_directory": str(media_path),
                        "library": str(library_path),
                    },
                ),
                patch.object(supervisor, "editing_mode_active", return_value=False),
                patch.object(supervisor.subprocess, "Popen", return_value=process) as popen,
                patch.object(supervisor.os, "chdir"),
                patch.object(supervisor.logging, "basicConfig"),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    supervisor.main()

            self.assertTrue(library_path.is_file())
            self.assertEqual(json.loads(library_path.read_text(encoding="utf-8"))["episodes"], [])
            popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
