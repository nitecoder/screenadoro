"""Exercise isolated pieces of the installer without root or system changes."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import settings

INSTALL = Path(__file__).with_name("install.sh")


class Installer(unittest.TestCase):
    def test_opening_confirmation(self):
        for answer, expected in [("", 1), ("n", 1), ("y", 0)]:
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    'source "$1"; welcome; echo accepted',
                    "test",
                    str(Path(__file__).with_name("install.sh")),
                ],
                input=answer + "\n",
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertIn("ScreenaDoro installer", result.stdout)
            self.assertEqual(result.returncode, expected)
            self.assertEqual("accepted" in result.stdout, expected == 0)

    def test_sudoers_diagnostics(self):
        for status in (0, 1):
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    """
                source "$1"
                visudo() { echo 'parsed OK'; echo 'test diagnostic' >&2; return "$status"; }
                status=$2
                check_sudoers
                """,
                    "test",
                    str(Path(__file__).with_name("install.sh")),
                    str(status),
                ],
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, status)
            self.assertEqual(result.stdout, "")
            if status:
                self.assertIn("test diagnostic", result.stderr)
            else:
                self.assertEqual(result.stderr, "")

    def test_missing_packages_only(self):
        # Model an installed GStreamer stack pinned to an older release.
        script = """
source "$1"
absent=$2
install_status=$3
confirm() { echo confirm; }
pacman() {
    case $1 in
        -Qq) [[ " $absent " != *" $2 "* ]] ;;
        -S) echo "$*"; return "$install_status" ;;
        *) exit 99 ;;
    esac
}
install_missing_packages
"""
        for absent, status in [
            ("", 0),
            ("uvicorn", 0),
            ("uvicorn python-gobject", 0),
            ("gst-plugins-good", 1),
        ]:
            with self.subTest(absent=absent):
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        script,
                        "test",
                        str(Path(__file__).with_name("install.sh")),
                        absent,
                        str(status),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, status, result.stderr)
                if absent:
                    self.assertEqual(
                        result.stdout.splitlines(),
                        [f"Missing packages: {absent}", "confirm", f"-S --needed {absent}"],
                    )
                else:
                    self.assertEqual(result.stdout, "")
                if status:
                    self.assertIn("full CachyOS update", result.stderr)

    def test_rollback_restores_previous_files_and_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    """
source "$2"
# BSD cp lacks GNU --remove-destination. Only touch the disposable fixture.
cp() { command cp -p "$3" "$4"; }
root=$1
config_dir=$root/etc/screenadoro
app_dir=$root/opt/screenadorod
cd "$root"
stage=$root/stage
backup=$root/backup
unit=screenadorod.service
state=enabled
running=true
files=("$root/old" "$root/new")
mkdir -p "$stage" "$backup$root"
echo original > "$backup$root/old"
echo changed > old
echo added > new
systemctl() { echo "$*" >> calls; }

trap rollback EXIT
exit 17
""",
                    "test",
                    tmp,
                    str(INSTALL),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 17, result.stderr)
            self.assertEqual((root / "old").read_text(), "original\n")
            self.assertFalse((root / "new").exists())
            self.assertFalse((root / "stage").exists())
            self.assertEqual(
                (root / "calls").read_text().splitlines(),
                [
                    "stop screenadorod.service",
                    "daemon-reload",
                    "enable screenadorod.service",
                    "reset-failed screenadorod.service",
                    "start screenadorod.service",
                ],
            )

    def test_failed_transition_restores_previous_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    """
                source "$2"
                cd "$1"
                config_dir=$PWD/config app_dir=$PWD/app unit_dir=$PWD
                stage=$PWD/stage backup=$PWD/backup
                migrating=true legacy_state=enabled legacy_running=true
                state=not-found running=false
                legacy_files=("$unit_dir/$legacy_unit")
                files=("$unit_dir/$unit" "${legacy_files[@]}")
                mkdir -p "$stage" "$backup$PWD"
                echo old > "$unit_dir/$legacy_unit"
                command cp "$unit_dir/$legacy_unit" "$backup$unit_dir/$legacy_unit"
                cp() { command cp -p "$3" "$4"; }
                systemctl() { echo "$*" >> calls; }
                install() {
                    [[ ! -e $unit_dir/$legacy_unit ]] || exit 23
                    echo new > "$unit_dir/$unit"
                    return 17
                }
                deploy
                """,
                    "test",
                    tmp,
                    str(INSTALL),
                ],
                check=False,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 17, result.stderr)
            self.assertFalse((root / "screenadorod.service").exists())
            self.assertEqual((root / "screenpeekd.service").read_text(), "old\n")
            calls = (root / "calls").read_text().splitlines()
            self.assertEqual(calls[0], "disable --now screenpeekd.service")
            self.assertEqual(
                calls[-2:], ["enable screenpeekd.service", "start screenpeekd.service"]
            )

    def test_previous_release_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            previous = root / "screenpeek"
            previous.mkdir()
            config = {
                "bind": "127.0.0.1",
                "port": 18444,
                "password": {"salt": "12" * 16, "hash": "ab" * 32},
            }
            (previous / "control.json").write_text(json.dumps(config))
            shutil.copy(INSTALL.with_name("settings.py"), root)
            result = subprocess.run(
                [
                    "bash",
                    "-c",
                    """
                source "$1"
                cd "$2"
                umask 077
                host=localhost
                unit_dir=$PWD
                legacy_app=$PWD/screenpeekd
                legacy_config=$PWD/screenpeek
                app_dir=$PWD/screenadorod
                config_dir=$PWD/screenadoro
                mkdir "$legacy_app" "$legacy_app/web"
                touch "$legacy_app/screenpeekd.py" "$legacy_app/web/history.js"
                echo 'ExecStart=/usr/bin/python /opt/screenpeekd/screenpeekd.py' > "$legacy_unit"
                stage=$legacy_config
                prepare_tls
                prepare_history_key
                stage=$PWD
                directories=()
                detect_previous_release
                $migrating
                stage_configuration "$legacy_config" "$legacy_app"
                [[ $bind == 127.0.0.1 && $port == 18444 ]]
                [[ $config_dir == "$PWD/screenadoro" ]]
                touch "$unit"
                if (detect_previous_release); then exit 2; fi
            """,
                    "test",
                    str(INSTALL),
                    tmp,
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads((root / "control.json").read_text()), config)
            for filename in ("server.crt", "server.key", "timeline.key"):
                self.assertEqual((previous / filename).read_bytes(), (root / filename).read_bytes())

    def test_history_key_retained_across_upgrades(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def prepare(folder, source):
                stage = root / folder
                stage.mkdir()
                return subprocess.run(
                    [
                        "bash",
                        "-c",
                        'source "$1"; stage=$2 config_dir=$3 app_dir=$2; prepare_history_key',
                        "test",
                        str(INSTALL),
                        str(stage),
                        str(root / source),
                    ],
                    capture_output=True,
                    check=False,
                )

            self.assertEqual(prepare("first", "absent").returncode, 0)
            self.assertEqual(prepare("second", "first").returncode, 0)
            original = (root / "first/timeline.key").read_bytes()
            self.assertEqual(len(original), 32)
            self.assertEqual((root / "second/timeline.key").read_bytes(), original)
            (root / "second/timeline.key").write_bytes(b"damaged")
            self.assertNotEqual(prepare("third", "second").returncode, 0)

    def test_fresh_setup_prompts_only_for_port_and_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / "new"
            with (
                patch("builtins.input", side_effect=[""]),
                patch("builtins.print"),
                patch.object(
                    settings, "make_password", return_value={"salt": "00" * 16, "hash": "00" * 32}
                ),
            ):
                settings.prepare(Path(tmp) / "absent", staged)
            config = settings.load_config(staged)
            self.assertEqual((config["bind"], config["port"]), ("0.0.0.0", 18443))

    def test_upgrade_preserves_address_and_verifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, staged = Path(tmp) / "old", Path(tmp) / "new"
            config = {
                "password": {"salt": "00" * 16, "hash": "00" * 32},
                "bind": "127.0.0.1",
                "port": 18443,
            }
            source.write_text(json.dumps(config))
            with patch("builtins.print"):
                settings.prepare(source, staged)
            self.assertEqual(settings.load_config(staged), config)
            config["password"]["hash"] = ""
            staged.write_text(json.dumps(config))
            with self.assertRaises(SystemExit):
                settings.load_config(staged)

    @unittest.skipUnless(shutil.which("openssl"), "requires OpenSSL")
    def test_certificate_reuse_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def prepare(name, source="empty", hostname="cachy", success=True):
                stage = root / name
                stage.mkdir()
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        """
                    source "$1"
                    umask 077
                    stage=$2 config_dir=$3 host=$4
                    prepare_tls
                """,
                        "test",
                        str(Path(__file__).with_name("install.sh")),
                        str(stage),
                        str(root / source),
                        hostname,
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                if success:
                    self.assertEqual(result.stdout + result.stderr, "")
                else:
                    self.assertTrue(result.stderr)
                return stage

            first = prepare("first")
            second = prepare("second", "first")
            for item in ("server.key", "server.crt"):
                self.assertEqual((first / item).read_bytes(), (second / item).read_bytes())
            names = subprocess.check_output(
                [
                    "openssl",
                    "x509",
                    "-in",
                    first / "server.crt",
                    "-noout",
                    "-ext",
                    "subjectAltName",
                ],
                text=True,
            )
            self.assertEqual(names.splitlines()[-1].strip(), "DNS:cachy, DNS:cachy.local")
            prepare("renamed", "first", "other", False)
            another = prepare("another")
            shutil.copy(another / "server.key", first / "server.key")
            prepare("mismatch", "first", success=False)
            (first / "server.key").unlink()
            prepare("missing", "first", success=False)
