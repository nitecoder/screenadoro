"""Simulate UFW CLI output in memory. No real firewall or network access."""

import ipaddress
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import firewall as fw


class Firewall(unittest.TestCase):
    def setUp(self):
        self.rules = set()
        self.rule = "allow in on wlan0 from 192.168.1.0/24 to any port 18443 proto tcp"
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "firewall.json"
        for mock in (
            patch.object(fw, "ufw", self.command),
            patch.object(fw.shutil, "which", return_value=True),
            patch.object(
                fw, "networks", return_value=[("wlan0", ipaddress.ip_network("192.168.1.0/24"))]
            ),
            patch("builtins.print"),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def command(self, *args):
        if args == ("status",):
            return "Status: active\n"
        if args == ("show", "added"):
            return "\n".join(self.rules)
        if args[0] == "delete":
            rule = "ufw " + " ".join(args[1:]) + " comment "
            self.rules.remove(next(line for line in self.rules if line.startswith(rule)))
        else:
            self.assertEqual(args[-2], "comment")
            self.rules.add(fw.managed(" ".join(args[:-2]), args[-1]))

    def plan(self, *answers):
        with patch("builtins.input", side_effect=answers):
            data = fw.plan("0.0.0.0", "18443")
        if data:
            self.path.write_text(json.dumps(data))
        return data

    def test_proposal_and_rollback(self):
        self.assertEqual(self.plan("y")["new"], self.rule)
        fw.update(self.path)
        self.assertEqual(self.rules, {fw.managed(self.rule)})
        fw.update(self.path, rollback=True)
        self.assertFalse(self.rules)

    def test_narrow_and_restore_previous_rule(self):
        self.rules.add(fw.managed(self.rule))
        new = self.plan("0.0.0.0/0", "10.1.2.3", "192.168.1.9", "y", "y")["new"]
        self.assertIn("from 192.168.1.9 ", new)
        fw.update(self.path)
        self.assertEqual(self.rules, {fw.managed(new)})
        fw.update(self.path, rollback=True)
        self.assertEqual(self.rules, {fw.managed(self.rule)})

    def test_restore_previous_label_on_rollback(self):
        for label in ("Screenpeek LAN", "Screenadoro LAN"):
            with self.subTest(label=label):
                old = fw.managed(self.rule, label)
                self.rules = {old}
                new = self.plan("192.168.1.19", "y", "y")["new"]
                fw.update(self.path)
                self.assertEqual(self.rules, {fw.managed(new)})
                fw.update(self.path, rollback=True)
                self.assertEqual(self.rules, {old})

    def test_skip_and_existing(self):
        self.assertIsNone(self.plan(""))
        self.assertIsNone(fw.plan("127.0.0.1", "18443"))
        for suffix in ("", " comment 'manual'", " comment 'ScreenaDoro LAN'"):
            existing = "ufw " + self.rule + suffix
            self.rules = {existing}
            self.assertIsNone(self.plan("y"))
            self.assertEqual(self.rules, {existing})

    def test_changed_before_apply(self):
        self.plan("y")
        self.rules.add("ufw " + self.rule)
        with self.assertRaises(SystemExit):
            fw.update(self.path)
        fw.update(self.path, rollback=True)
        self.assertEqual(self.rules, {"ufw " + self.rule})

    def test_partial_failure(self):
        self.plan("y")

        def fail_after_add(*args):
            result = self.command(*args)
            if args[0] == "allow":
                raise OSError()
            return result

        with patch.object(fw, "ufw", fail_after_add), self.assertRaises(OSError):
            fw.update(self.path)
        fw.update(self.path, rollback=True)
        self.assertFalse(self.rules)


class Detection(unittest.TestCase):
    def test_physical_only(self):
        links = [
            {"ifname": name, "addr_info": [{"scope": "global", "local": ip, "prefixlen": 24}]}
            for name, ip in [
                ("wlan0", "10.1.2.3"),
                ("tailscale0", "100.64.1.1"),
                ("eth0", "198.51.100.1"),
                ("br0", "172.16.1.1"),
            ]
        ]
        with (
            patch.object(fw.subprocess, "check_output", return_value=json.dumps(links)),
            patch.object(Path, "exists", lambda path: path.parent.name in ("wlan0", "eth0")),
        ):
            self.assertEqual(
                list(fw.networks("0.0.0.0")), [("wlan0", ipaddress.ip_network("10.1.2.0/24"))]
            )
            self.assertEqual(list(fw.networks("10.1.2.99")), [])
