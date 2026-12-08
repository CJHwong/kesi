"""The shared forwarder, the config files, the logs and the colour filter."""
import os
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
import unittest

from helpers import HERE, isolated_script

ADDRESS = "tcFAKEADDRESSFORTESTS0123456789"


class FakeTailcatTest(unittest.TestCase):
    """ensure_forwarder against fake_tailcat.py on PATH."""

    def setUp(self):
        self.script, folder = isolated_script(self)
        self.state = os.path.join(folder, "fake")
        bin_dir = os.path.join(folder, "bin")
        os.makedirs(self.state)
        os.makedirs(bin_dir)
        shutil.copy(os.path.join(HERE, "fake_tailcat.py"), os.path.join(bin_dir, "tailcat"))
        os.chmod(os.path.join(bin_dir, "tailcat"), 0o755)
        environment = {"PATH": bin_dir + os.pathsep + os.environ["PATH"], "FAKE_TAILCAT_DIR": self.state}
        saved = dict(os.environ)
        os.environ.update(environment)
        self.addCleanup(os.environ.update, saved)
        self.addCleanup(self.kill_fakes)
        self.script.FORWARDER_PROBE_TIMEOUT = 0.5
        self.script.FORWARDER_START_TIMEOUT = 5

    def starts(self):
        try:
            with open(os.path.join(self.state, "starts")) as starts:
                return [int(line) for line in starts]
        except FileNotFoundError:
            return []

    def alive(self, pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        # A zombie child of this test process still answers kill(0).
        result = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], stdout=subprocess.PIPE, text=True)
        return result.stdout.strip() not in ("", "Z", "Z+")

    def kill_fakes(self):
        for pid in self.starts():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def flag(self, name, present=True):
        path = os.path.join(self.state, name)
        if present:
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)

    def port_file(self, host="desk"):
        return os.path.join(self.script.CACHE_DIR, "%s.port" % host)

    def test_starts_once_and_reuses(self):
        first = self.script.ensure_forwarder("desk", ADDRESS)
        second = self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(first, second)
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(stat.S_IMODE(os.stat(self.port_file()).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.script.CACHE_DIR).st_mode), 0o700)
        with open(self.port_file()) as port_file:
            fields = port_file.read().split()
        # Older mosh-tailcat processes read exactly "<pid> <relay port> <ssh port>".
        self.assertEqual(len(fields), 3)

    def test_stale_pid_is_not_killed(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(sleeper.kill)
        with open(self.port_file(), "w") as port_file:
            port_file.write("%d 1111 2222\n" % sleeper.pid)
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertIsNone(sleeper.poll())
        self.assertEqual(len(self.starts()), 1)

    def test_garbage_port_file(self):
        with open(self.port_file(), "w") as port_file:
            port_file.write("12 garbage")
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 1)

    def test_port_file_with_infinity(self):
        with open(self.port_file(), "w") as port_file:
            port_file.write("inf 1111 2222")
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 1)

    def test_concurrent_callers_start_one(self):
        results, errors = [], []

        def call():
            try:
                results.append(self.script.ensure_forwarder("desk", ADDRESS))
            except Exception as error:  # the test reports any error
                errors.append(error)

        threads = [threading.Thread(target=call) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(len(self.starts()), 1)

    def test_failed_start_then_recovery(self):
        self.flag("fail")
        with self.assertRaises(self.script.ForwarderError):
            self.script.ensure_forwarder("desk", ADDRESS)
        self.assertFalse(any(self.alive(pid) for pid in self.starts()))
        self.flag("fail", False)
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertTrue(self.alive(self.starts()[-1]))

    def test_young_forwarder_that_fails_is_replaced(self):
        # After a listener restart, even a forwarder started a moment ago
        # never reaches the new listener. Waiting for it would only fail.
        self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("silent")
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 2)
        self.assertFalse(self.alive(self.starts()[0]))

    def test_replacements_wait_between_tries(self):
        self.script.REPLACE_INTERVAL = 3  # the record holds whole seconds
        self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("silent")
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 2)
        # A host that is down: every caller in the interval keeps the forwarder.
        for _ in range(3):
            with self.assertRaises(self.script.ForwarderError):
                self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 2)
        time.sleep(3.1)
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 3)
        self.flag("silent", False)
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 3)

    def test_orphan_forwarder_is_killed_before_a_new_start(self):
        orphan = subprocess.Popen(["tailcat", "forward", ADDRESS, "0:1", "0:22"],
                                  stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(orphan.kill)
        time.sleep(0.5)
        self.script.ensure_forwarder("desk", ADDRESS)
        orphan.wait(5)
        self.assertIsNotNone(orphan.returncode)

    def test_address_never_logged(self):
        self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("silent")
        self.script.ensure_forwarder("desk", ADDRESS)
        with open(self.script.CLIENT_LOG) as log_file:
            self.assertNotIn(ADDRESS, log_file.read())


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.script, _ = isolated_script(self)

    def write_hosts(self, text):
        with open(self.script.HOSTS_FILE, "w") as hosts:
            hosts.write(text)

    def test_reads_address(self):
        self.write_hosts("# comment\n\ndesk  %s\n" % ADDRESS)
        self.assertEqual(self.script.load_address("desk"), ADDRESS)

    def test_rejects_unsafe_alias(self):
        self.write_hosts("../evil %s\n" % ADDRESS)
        with self.assertRaises(SystemExit):
            self.script.load_address("../evil")

    def test_line_without_address(self):
        self.write_hosts("desk\n")
        with self.assertRaises(SystemExit) as raised:
            self.script.load_address("desk")
        self.assertIn("line 1", str(raised.exception.code))

    def test_address_that_looks_like_a_flag(self):
        self.write_hosts("desk --key=evil\n")
        with self.assertRaises(SystemExit):
            self.script.load_address("desk")


class LogTest(unittest.TestCase):
    def test_log_rotates(self):
        script, _ = isolated_script(self)
        script.LOG_MAX_BYTES = 1000
        for index in range(100):
            script.log("line %d" % index)
        self.assertLessEqual(os.path.getsize(script.CLIENT_LOG), 1100)
        self.assertTrue(os.path.exists(script.CLIENT_LOG + ".1"))


class ColourTest(unittest.TestCase):
    def setUp(self):
        self.script, _ = isolated_script(self)

    def test_keeps_real_replies(self):
        replies = b"\033]10;rgb:ffff/ffff/ffff\033\\\033]11;rgb:1e1e/1e1e/2e2e\a"
        self.assertEqual(self.script.colour_replies(replies), replies)

    def test_drops_injected_input(self):
        hostile = b"\033]11;rgb:0/0/0; rm -rf ~\r\033\\"
        self.assertEqual(self.script.colour_replies(hostile), b"")
        typed = b"ls\r\033]10;rgb:ffff/ffff/ffff\033\\"
        self.assertEqual(self.script.colour_replies(typed), b"\033]10;rgb:ffff/ffff/ffff\033\\")


if __name__ == "__main__":
    unittest.main()
