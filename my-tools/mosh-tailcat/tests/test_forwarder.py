"""The shared forwarder, the config files, the logs and the colour filter."""
import fcntl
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
OTHER_ADDRESS = "tcFAKEOTHERADDRESSFORTESTS98765"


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
        self.script.STARTUP_GRACE = 0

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

    def test_a_starting_forwarder_is_kept(self):
        # Its first handshake can take as long as a probe. A second session
        # that probed it then would replace a healthy forwarder.
        self.script.STARTUP_GRACE = 60
        first = self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("silent")
        self.assertEqual(self.script.ensure_forwarder("desk", ADDRESS), first)
        self.assertEqual(len(self.starts()), 1)

    def test_a_forwarder_that_fails_after_starting_is_replaced(self):
        # After a listener restart the forwarder never reaches the new
        # listener. Waiting for it would only fail.
        self.script.STARTUP_GRACE = 1
        self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("silent")
        time.sleep(2.1)  # ps reports start times in whole seconds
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

    def test_two_aliases_of_one_host_share_one_forwarder(self):
        first = self.script.ensure_forwarder("desk", ADDRESS)
        second = self.script.ensure_forwarder("desk-again", ADDRESS)
        self.assertEqual(first, second)
        self.assertEqual(len(self.starts()), 1)
        self.assertTrue(self.alive(self.starts()[0]))
        # Older mosh-tailcat processes still look for the forwarder by alias.
        with open(self.port_file("desk")) as one, open(self.port_file("desk-again")) as other:
            self.assertEqual(one.read(), other.read())

    def test_concurrent_callers_with_different_aliases_start_one(self):
        results, errors = [], []

        def call(alias):
            try:
                results.append(self.script.ensure_forwarder(alias, ADDRESS))
            except Exception as error:  # the test reports any error
                errors.append(error)

        threads = [threading.Thread(target=call, args=("alias%d" % (index % 3),)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(len(self.starts()), 1)

    def test_forwarder_recorded_by_an_older_version_is_kept(self):
        ports = self.script.ensure_forwarder("desk", ADDRESS)
        for name in os.listdir(self.script.CACHE_DIR):
            if name.startswith("fw-"):
                os.remove(os.path.join(self.script.CACHE_DIR, name))
        self.assertEqual(self.script.ensure_forwarder("desk", ADDRESS), ports)
        self.assertEqual(len(self.starts()), 1)

    def test_a_forwarder_started_under_another_locale_is_kept(self):
        # ps prints the start time in the caller's locale.
        os.environ.update(LC_ALL="de_DE.UTF-8", LANG="de_DE.UTF-8")
        ports = self.script.ensure_forwarder("desk", ADDRESS)
        os.environ.update(LC_ALL="C", LANG="C")
        self.assertEqual(self.script.ensure_forwarder("desk", ADDRESS), ports)
        self.assertEqual(len(self.starts()), 1)

    def test_an_unknown_start_time_drops_the_recorded_one(self):
        key = self.script.forwarder_key(ADDRESS)
        self.script.prepare_cache()
        self.script.record_forwarder(key, "desk", 1, 2, 3, "Thu Jan  1 00:00:00 1970")
        self.script.record_forwarder(key, "desk", 4, 5, 6, None)
        self.assertIsNone(self.script.read_started(key))

    def test_a_forwarder_an_older_version_replaced_is_kept(self):
        self.script.ensure_forwarder("desk", ADDRESS)
        first = self.starts()[0]
        os.kill(first, signal.SIGKILL)
        # An older process starts a new one and records it by alias only.
        pid, relay_port, ssh_port = self.script.start_forwarder("desk", ADDRESS)
        with open(self.port_file(), "w") as port_file:
            port_file.write("%d %d %d\n" % (pid, relay_port, ssh_port))
        self.assertEqual(self.script.ensure_forwarder("desk", ADDRESS), (relay_port, ssh_port))
        self.assertTrue(self.alive(pid))
        self.assertEqual(len(self.starts()), 2)

    def test_waits_for_an_older_version_holding_the_alias_lock(self):
        # Older versions lock "<alias>.lock" only, with flock.
        self.script.prepare_cache()
        self.script.LOCK_TIMEOUT = 0.5
        with open(os.path.join(self.script.CACHE_DIR, "desk.lock"), "w") as older:
            fcntl.flock(older, fcntl.LOCK_EX)
            with self.assertRaises(self.script.ForwarderError):
                self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(self.starts(), [])
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(len(self.starts()), 1)

    def test_down_sshd_keeps_a_working_forwarder(self):
        ports = self.script.ensure_forwarder("desk", ADDRESS)
        self.flag("nosshd")
        self.assertEqual(self.script.ensure_forwarder("desk", ADDRESS), ports)
        self.assertEqual(len(self.starts()), 1)

    def test_forwarder_of_another_host_on_a_reused_pid_is_not_killed(self):
        self.script.ensure_forwarder("desk", ADDRESS)
        other_pid = self.starts()[0]
        # Pretend lab's forwarder died and its pid now belongs to desk's.
        key = self.script.forwarder_key(OTHER_ADDRESS)
        with open(os.path.join(self.script.CACHE_DIR, key + ".port"), "w") as port_file:
            port_file.write("%d 1111 2222\n" % other_pid)
        with open(os.path.join(self.script.CACHE_DIR, key + ".started"), "w") as started:
            started.write("Thu Jan  1 00:00:00 1970\n")
        self.script.ensure_forwarder("lab", OTHER_ADDRESS)
        self.assertTrue(self.alive(other_pid))

    def write_hosts(self, text):
        with open(self.script.HOSTS_FILE, "w") as hosts:
            hosts.write(text)
        os.chmod(self.script.HOSTS_FILE, 0o600)

    def test_doctor_counts_a_down_sshd_but_not_a_shared_alias(self):
        self.write_hosts("desk %s\ndesk-again %s\n" % (ADDRESS, ADDRESS))
        self.script.ensure_forwarder("desk", ADDRESS)
        self.assertEqual(self.script.doctor_hosts(), 0)
        self.flag("nosshd")
        self.assertEqual(self.script.doctor_hosts(), 1)
        self.flag("nosshd", False)
        self.flag("silent")
        self.assertEqual(self.script.doctor_hosts(), 1)

    def test_doctor_counts_a_hosts_file_others_can_read(self):
        self.write_hosts("desk %s\n" % ADDRESS)
        os.chmod(self.script.HOSTS_FILE, 0o644)
        self.assertEqual(self.script.doctor_hosts(), 1)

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


class IdentificationTest(unittest.TestCase):
    def setUp(self):
        self.script, _ = isolated_script(self)

    def scan(self, data):
        return self.script.scan_identification(data)[0]

    def test_rfc_4253_lines(self):
        self.assertEqual(self.scan(b"SSH-2.0-OpenSSH_9.6\r\n"), "ok")
        self.assertEqual(self.scan(b"SSH-1.99-old\r\n"), "ok")
        self.assertEqual(self.scan(b"notice\r\nSSH-2.0-x\r\n"), "ok")
        self.assertEqual(self.scan(b"SSH-2.0-OpenSSH"), "more")
        self.assertEqual(self.scan(b"SSH-1.5-old\r\n"), "bad")
        self.assertEqual(self.scan(b"x" * 2000), "bad")
        self.assertEqual(self.scan(b"SSH-2.0-" + b"x" * 300 + b"\r\n"), "bad")
        # "SSH-" inside a line is not an identification.
        self.assertEqual(self.scan(b"echo SSH-2.0-x\r\n"), "more")


class LogTest(unittest.TestCase):
    def test_a_long_running_forwarder_log_is_trimmed(self):
        script, folder = isolated_script(self)
        script.FORWARD_LOG_MAX_BYTES = 1000
        path = os.path.join(folder, "forward.log")
        # The forwarder holds the log open for appending, as start_forwarder opens it.
        writer = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self.addCleanup(os.close, writer)
        os.write(writer, b"old line\n" * 300)
        script.trim_forward_log(path)
        self.assertEqual(os.path.getsize(path), 0)
        self.assertGreater(os.path.getsize(path + ".1"), 1000)
        os.write(writer, b"new line\n")
        with open(path, "rb") as log_file:
            self.assertEqual(log_file.read(), b"new line\n")

    def test_a_missing_forwarder_log_is_not_a_problem(self):
        script, folder = isolated_script(self)
        logged = []
        script.log = logged.append
        script.trim_forward_log(os.path.join(folder, "absent.forward.log"))
        self.assertEqual(logged, [])

    def test_listener_log_on_stderr_is_trimmed_in_place(self):
        script, folder = isolated_script(self)
        path = os.path.join(folder, "listener.err.log")
        writer = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self.addCleanup(os.close, writer)
        os.write(writer, b"".join(b"line %d\n" % index for index in range(2000)))
        script.trim_appended_log(writer, 4000)
        with open(path, "rb") as log_file:
            kept = log_file.read()
        self.assertLessEqual(len(kept), 4000)
        self.assertTrue(kept.endswith(b"line 1999\n"))
        self.assertTrue(kept.startswith(b"line "))
        os.write(writer, b"after\n")
        with open(path, "rb") as log_file:
            self.assertTrue(log_file.read().endswith(b"line 1999\nafter\n"))

    def test_a_trim_running_elsewhere_is_not_repeated(self):
        script, folder = isolated_script(self)
        path = os.path.join(folder, "listener.err.log")
        writer = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self.addCleanup(os.close, writer)
        os.write(writer, b"".join(b"line %d\n" % index for index in range(2000)))
        size = os.path.getsize(path)
        with open(path, "rb") as other_relay:
            fcntl.flock(other_relay, fcntl.LOCK_EX)
            script.trim_appended_log(writer, 4000)
            self.assertEqual(os.path.getsize(path), size)
        script.trim_appended_log(writer, 4000)
        trimmed = os.path.getsize(path)
        self.assertLessEqual(trimmed, 4000)
        # A second relay that saw the old size must not cut what is left.
        script.trim_appended_log(writer, 4000)
        self.assertEqual(os.path.getsize(path), trimmed)
        self.assertGreater(trimmed, 0)

    def test_a_renamed_log_is_trimmed_and_the_new_file_is_not(self):
        script, folder = isolated_script(self)
        path = os.path.join(folder, "listener.err.log")
        writer = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self.addCleanup(os.close, writer)
        os.write(writer, b"line\n" * 2000)
        os.rename(path, path + ".old")
        with open(path, "wb") as other:
            other.write(b"other\n" * 2000)
        script.trim_appended_log(writer, 4000)
        # The fd's own file, under its new name, is trimmed; the new file at
        # the old name is never touched.
        self.assertLessEqual(os.path.getsize(path + ".old"), 4000)
        self.assertEqual(os.path.getsize(path), 12000)

    def test_a_log_not_opened_for_appending_is_left_alone(self):
        script, folder = isolated_script(self)
        path = os.path.join(folder, "plain.log")
        writer = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
        self.addCleanup(os.close, writer)
        os.write(writer, b"x" * 9000)
        script.trim_appended_log(writer, 4000)
        self.assertEqual(os.path.getsize(path), 9000)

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
