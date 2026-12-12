"""Interactive logins use the optional native relay. Never touch a real clipboard."""
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import SCRIPT, load_script


class NativeLoginTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.runtime = self.home / ".local/state/rc-troll/bin/rc-troll"
        self.runtime.parent.mkdir(parents=True)
        self.record = self.home / "args"
        self.stub(self.runtime, 'if [ "$2" = --help ]; then echo "--shell --tmux"; exit; fi')
        self.stub(self.home / "ssh", "")
        master, self.tty = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, self.tty)

    def stub(self, program, probe):
        program.write_text(f'#!/bin/sh\n{probe}\nprintf "%s\\n" "$@" > "$HOME/args"\n')
        program.chmod(0o700)

    def login(self, *args, interactive=True):
        self.record.unlink(missing_ok=True)
        fd = self.tty if interactive else subprocess.DEVNULL
        subprocess.run([sys.executable, SCRIPT, *args], stdin=fd, stdout=fd, check=True, timeout=5,
                       env=dict(os.environ, HOME=str(self.home), PATH=str(self.home) + ":" + os.environ["PATH"]))
        return self.record.read_text().splitlines()

    def test_shell_and_tmux_arguments(self):
        self.assertEqual(self.login("sample"), ["attach", "sample", "--via", "mosh-tailcat", "--shell"])
        self.assertEqual(self.login("--ssh", "sample"), ["attach", "sample", "--via", "ssh", "--shell"])
        self.assertEqual(self.login("sample", "--", "tmux"),
                         ["attach", "sample", "--via", "mosh-tailcat", "--tmux"])
        self.assertEqual(self.login("--ssh", "sample", "tmux", "attach", "-t", "two words"),
                         ["attach", "sample", "--via", "ssh", "--tmux", "attach", "-t", "two words"])

    def test_previous_login_can_still_invoke_its_worker(self):
        worker = Path(SCRIPT).parent.parent / "lib/mosh-tailcat/paste.py"
        for route, flags in (("tailcat", ["--tailcat"]), ("ssh", [])):
            subprocess.run([sys.executable, worker, "sample", "marker", route],
                           env=dict(os.environ, HOME=str(self.home)), check=True, timeout=5)
            self.assertEqual(self.record.read_text().splitlines(), ["paste-image", "sample", "marker", *flags])
        self.runtime.unlink()
        missing = subprocess.run([sys.executable, worker, "sample", "marker", "ssh"],
                                 env=dict(os.environ, HOME=str(self.home)), timeout=5)
        self.assertEqual(missing.returncode, 2)

    def test_transport_callback_and_other_commands_skip_the_relay(self):
        module = load_script()
        with patch.object(module.os, "isatty", return_value=True), patch.object(module.os, "access") as lookup:
            for argv in (["sh", "-c", "tmux attach"], ["echo", "tmux"]):
                module.attach_if_available("sample", argv, "mosh-tailcat")
            lookup.assert_not_called()

    def test_noninteractive_older_and_absent_installations_keep_ssh(self):
        self.assertEqual(self.login("--ssh", "sample", interactive=False), ["-t", "sample"])
        self.stub(self.runtime, 'if [ "$2" = --help ]; then echo "attach"; exit; fi')
        self.assertEqual(self.login("--ssh", "sample", "tmux"), ["-t", "sample", "tmux"])
        self.runtime.unlink()
        self.assertEqual(self.login("--ssh", "sample"), ["-t", "sample"])
