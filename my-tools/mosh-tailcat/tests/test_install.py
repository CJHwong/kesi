"""listener/install.sh in a temp HOME, with fake launchctl, systemctl and uname.

No real service is touched. A fake service "starts" a sleep as its process
and writes the address file, unless the service file holds the key in
$FAKE_STATE/fail_key.
"""
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALL = os.path.join(HERE, "..", "listener", "install.sh")
GOOD_KEY = "nodekey:" + "a" * 64
OTHER_KEY = "nodekey:" + "b" * 64
BAD_KEY = "nodekey:" + "f" * 64

FAKE_SERVICE = r'''#!/bin/sh
# Fake launchctl and systemctl. $0 tells which.
echo "$(basename "$0") $*" >> "$FAKE_STATE/calls"
address="$HOME/.config/mosh-tailcat/address"
stop() {
  [ -f "$FAKE_STATE/running" ] && kill "$(cat "$FAKE_STATE/running")" 2>/dev/null
  rm -f "$FAKE_STATE/running"
}
start() {
  stop
  if [ -f "$FAKE_STATE/fail_key" ] && grep -q "$(cat "$FAKE_STATE/fail_key")" "$1"; then
    return 0  # it loads, then the program exits at once
  fi
  sleep 300 </dev/null >/dev/null 2>&1 &
  echo $! > "$FAKE_STATE/running"
  echo tcFAKEADDRESS > "$address"
}
case "$(basename "$0") $1 $2" in
  "launchctl print"*)
    [ -f "$FAKE_STATE/running" ] && printf '\tstate = running\n\tpid = %s\n' "$(cat "$FAKE_STATE/running")"
    exit 0 ;;
  "launchctl bootout"*) stop ;;
  "launchctl bootstrap"*) start "$3" ;;
  "systemctl --user is-active") [ -f "$FAKE_STATE/running" ] ;;
  "systemctl --user show") cat "$FAKE_STATE/running" 2>/dev/null || echo 0 ;;
  "systemctl --user restart") start "$HOME/.config/systemd/user/mosh-tailcat.service" ;;
  "systemctl --user disable") stop ;;
esac
'''


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="install test & <home> ")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.state = os.path.join(self.home, "state")
        bin_dir = os.path.join(self.home, "bin")
        os.makedirs(self.state)
        os.makedirs(bin_dir)
        os.makedirs(os.path.join(self.home, ".local", "bin"))
        self.write(os.path.join(self.home, ".local", "bin", "mosh-tailcat"), "#!/bin/sh\n")
        self.write(os.path.join(bin_dir, "launchctl"), FAKE_SERVICE)
        self.write(os.path.join(bin_dir, "systemctl"), FAKE_SERVICE)
        self.write(os.path.join(bin_dir, "uname"), '#!/bin/sh\necho "$FAKE_UNAME"\n')
        self.write(os.path.join(bin_dir, "tailcat"), "#!/bin/sh\n[ \"$1\" = genkey ] && echo default\n")
        self.write(os.path.join(bin_dir, "mosh-server"), "#!/bin/sh\n")
        self.write(os.path.join(bin_dir, "loginctl"), "#!/bin/sh\necho yes\n")
        if shutil.which("plutil") is None:
            # Linux has no plutil; check the plist the same way plutil -lint does.
            self.write(os.path.join(bin_dir, "plutil"), "#!/bin/sh\nexec %s -c 'import plistlib, sys; "
                       "plistlib.load(open(sys.argv[-1], \"rb\"))' \"$@\"\n" % sys.executable)
        self.environment = {"HOME": self.home, "USER": "tester", "FAKE_STATE": self.state, "FAKE_UNAME": "Darwin",
                            "PATH": bin_dir + os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin"}

    @staticmethod
    def write(path, text):
        with open(path, "w") as output:
            output.write(text)
        os.chmod(path, 0o755)

    def tearDown(self):
        running = os.path.join(self.state, "running")
        if os.path.exists(running):
            with open(running) as pid_file:
                pid = pid_file.read().strip()
            if pid:
                subprocess.run(["kill", pid], stderr=subprocess.DEVNULL)

    def install(self, *keys, check=True):
        arguments = []
        for key in keys:
            arguments += ["--allow", key]
        # START_TIMEOUT stays as shipped; a fake start is immediate.
        result = subprocess.run(["sh", INSTALL, *arguments], env=self.environment, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, timeout=120)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def calls(self):
        path = os.path.join(self.state, "calls")
        if not os.path.exists(path):
            return []
        with open(path) as calls:
            lines = calls.read().splitlines()
        os.remove(path)
        return lines

    def starts(self):
        return [call for call in self.calls() if " bootstrap " in call or " restart " in call]

    def target(self):
        if self.environment["FAKE_UNAME"] == "Darwin":
            return os.path.join(self.home, "Library", "LaunchAgents", "dev.tailcat.mosh-tailcat.plist")
        return os.path.join(self.home, ".config", "systemd", "user", "mosh-tailcat.service")

    def read_target(self):
        with open(self.target()) as target:
            return target.read()

    def test_fresh_install_then_rerun_leaves_it_alone(self):
        self.install(GOOD_KEY)
        self.assertEqual(len(self.starts()), 1)
        with open(self.target(), "rb") as plist:
            self.assertEqual(plistlib.load(plist)["Label"], "dev.tailcat.mosh-tailcat")
        self.assertIn("&amp;", self.read_target())
        self.install(GOOD_KEY)
        self.assertEqual(self.starts(), [])

    def test_unchanged_but_stopped_starts_it(self):
        self.install(GOOD_KEY)
        self.calls()
        os.remove(os.path.join(self.state, "running"))
        before = self.read_target()
        result = self.install(GOOD_KEY)
        self.assertIn("not running", result.stdout)
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(self.read_target(), before)

    def test_failed_update_rolls_back(self):
        self.install(GOOD_KEY)
        before = self.read_target()
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(BAD_KEY)
        result = self.install(GOOD_KEY, BAD_KEY, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("previous listener runs again", result.stderr)
        self.assertEqual(self.read_target(), before)
        self.assertTrue(os.path.exists(os.path.join(self.state, "running")))

    def test_stale_address_file_is_not_proof(self):
        os.makedirs(os.path.join(self.home, ".config", "mosh-tailcat"))
        self.write(os.path.join(self.home, ".config", "mosh-tailcat", "address"), "tcOLD\n")
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(GOOD_KEY)
        result = self.install(GOOD_KEY, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("did not start", result.stderr)

    def running(self):
        return os.path.exists(os.path.join(self.state, "running"))

    def start_install(self, *keys):
        arguments = []
        for key in keys:
            arguments += ["--allow", key]
        process = subprocess.Popen(["sh", INSTALL, *arguments], env=self.environment, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.kill)
        return process

    def test_failed_first_install_leaves_nothing(self):
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(GOOD_KEY)
        for system in ("Darwin", "Linux"):
            self.environment["FAKE_UNAME"] = system
            result = self.install(GOOD_KEY, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(os.path.exists(self.target()), system)
            self.assertFalse(self.running(), system)

    def test_interrupted_update_puts_the_previous_listener_back(self):
        self.install(GOOD_KEY)
        before = self.read_target()
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(BAD_KEY)
        process = self.start_install(GOOD_KEY, BAD_KEY)
        deadline = time.monotonic() + 10
        while self.read_target() == before and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertNotEqual(self.read_target(), before, "the update never started")
        time.sleep(1.5)
        process.send_signal(signal.SIGTERM)
        _, errors = process.communicate(timeout=30)
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual(self.read_target(), before, errors)
        self.assertTrue(self.running(), errors)

    def test_a_running_install_holds_off_another(self):
        lock = os.path.join(self.home, ".config", "mosh-tailcat", "install.lock")
        os.makedirs(lock)
        sleeper = subprocess.Popen(["sleep", "30"])
        self.addCleanup(sleeper.kill)
        with open(os.path.join(lock, "pid"), "w") as pid_file:
            pid_file.write("%d\n" % sleeper.pid)
        self.environment["MOSH_TAILCAT_LOCK_WAIT"] = "1"
        result = self.install(GOOD_KEY, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("another install.sh", result.stderr)
        self.assertFalse(os.path.exists(self.target()))

    def test_a_stale_lock_is_taken_over(self):
        lock = os.path.join(self.home, ".config", "mosh-tailcat", "install.lock")
        os.makedirs(lock)
        gone = subprocess.Popen(["true"])
        gone.wait()
        with open(os.path.join(lock, "pid"), "w") as pid_file:
            pid_file.write("%d\n" % gone.pid)
        self.install(GOOD_KEY)
        self.assertFalse(os.path.exists(lock))

    def test_a_lock_without_a_pid_is_taken_over(self):
        # A run that died between mkdir and writing its pid.
        lock = os.path.join(self.home, ".config", "mosh-tailcat", "install.lock")
        os.makedirs(lock)
        self.environment["MOSH_TAILCAT_LOCK_WAIT"] = "30"
        self.install(GOOD_KEY)
        self.assertFalse(os.path.exists(lock))

    def test_a_signal_during_the_undo_does_not_cut_it_short(self):
        self.install(GOOD_KEY)
        before = self.read_target()
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(BAD_KEY)
        process = self.start_install(GOOD_KEY, BAD_KEY)
        deadline = time.monotonic() + 10
        while self.read_target() == before and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertNotEqual(self.read_target(), before, "the update never started")
        # The new listener fails; after the start timeout the undo writes the old file back.
        deadline = time.monotonic() + 60
        while self.read_target() != before and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(self.read_target(), before, "the undo never started")
        process.send_signal(signal.SIGTERM)
        _, errors = process.communicate(timeout=60)
        self.assertNotEqual(process.returncode, 0)
        self.assertTrue(self.running(), errors)
        self.assertIn("runs again", errors)

    def test_an_undo_that_cannot_write_says_so(self):
        self.install(GOOD_KEY)
        before = self.read_target()
        with open(os.path.join(self.state, "fail_key"), "w") as fail_key:
            fail_key.write(BAD_KEY)
        process = self.start_install(GOOD_KEY, BAD_KEY)
        deadline = time.monotonic() + 10
        while self.read_target() == before and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertNotEqual(self.read_target(), before, "the update never started")
        folder = os.path.dirname(self.target())
        os.chmod(folder, 0o555)
        self.addCleanup(os.chmod, folder, 0o755)
        _, errors = process.communicate(timeout=90)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("cannot put back", errors)
        self.assertNotIn("runs again", errors)
        self.assertNotIn("file is back", errors)

    def test_concurrent_installs_run_one_at_a_time(self):
        processes = [self.start_install(GOOD_KEY), self.start_install(GOOD_KEY)]
        outputs = []
        for process in processes:
            output, errors = process.communicate(timeout=120)
            self.assertEqual(process.returncode, 0, errors)
            outputs.append((output, errors))
        self.assertEqual(len(self.starts()), 1, outputs)

    def test_a_linked_service_file_stays_a_link(self):
        self.install(GOOD_KEY)
        real = os.path.join(self.home, "kept", "listener.plist")
        os.makedirs(os.path.dirname(real))
        shutil.move(self.target(), real)
        os.symlink(real, self.target())
        self.install(GOOD_KEY, OTHER_KEY)
        self.assertTrue(os.path.islink(self.target()))
        with open(real) as real_file:
            self.assertIn(OTHER_KEY, real_file.read())

    def test_unchanged_and_running_but_with_an_old_address_restarts(self):
        self.install(GOOD_KEY)
        self.calls()
        address = os.path.join(self.home, ".config", "mosh-tailcat", "address")
        an_hour_ago = time.time() - 3600
        os.utime(address, (an_hour_ago, an_hour_ago))
        result = self.install(GOOD_KEY)
        self.assertIn("not healthy", result.stdout)
        self.assertEqual(len(self.starts()), 1)

    def test_rejects_a_malformed_key(self):
        for key in ("nodekey:xyz", "nodekey:%s</string><string>evil" % ("a" * 64), "a" * 64):
            result = self.install(key, check=False)
            self.assertNotEqual(result.returncode, 0)
        self.assertFalse(os.path.exists(self.target()))

    def test_linux_unit(self):
        self.environment["FAKE_UNAME"] = "Linux"
        self.install(GOOD_KEY, OTHER_KEY)
        unit = self.read_target()
        self.assertIn("--allow=%s --allow=%s" % (GOOD_KEY, OTHER_KEY), unit)
        self.assertEqual(len(self.starts()), 1)
        self.install(GOOD_KEY, OTHER_KEY)
        self.assertEqual(self.starts(), [])

    def test_linux_quotes_a_path_with_spaces(self):
        self.environment["FAKE_UNAME"] = "Linux"
        result = self.install(GOOD_KEY)
        self.assertIn("ExecStart=\"%s/bin/tailcat\" serve" % self.home.replace("%", "%%"), self.read_target())
        self.assertEqual(result.returncode, 0)


class PrintCompatibilityTest(unittest.TestCase):
    """For a plain home path, the rendered file must match the old script's
    byte for byte, or every host's listener restarts on the next run."""

    def test_same_as_before(self):
        old = subprocess.run(["git", "show", "HEAD:my-tools/mosh-tailcat/listener/install.sh"], cwd=HERE,
                             stdout=subprocess.PIPE, text=True)
        if old.returncode != 0:
            self.skipTest("no git history")
        home = tempfile.mkdtemp(prefix="plainhome")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, ".local", "bin"))
        bin_dir = os.path.join(home, "bin")
        os.makedirs(bin_dir)
        for name, text in (("mosh-tailcat", "#!/bin/sh\n"),):
            InstallTest.write(os.path.join(home, ".local", "bin", name), text)
        for name, text in (("tailcat", "#!/bin/sh\n"), ("mosh-server", "#!/bin/sh\n"),
                           ("uname", '#!/bin/sh\necho "$FAKE_UNAME"\n')):
            InstallTest.write(os.path.join(bin_dir, name), text)
        old_path = os.path.join(home, "old-install.sh")
        InstallTest.write(old_path, old.stdout)
        for system in ("Darwin", "Linux"):
            environment = {"HOME": home, "FAKE_UNAME": system, "PATH": bin_dir + ":/usr/bin:/bin"}
            outputs = [subprocess.run(["sh", script, "--allow", GOOD_KEY, "--allow", OTHER_KEY, "--print"],
                                      env=environment, stdout=subprocess.PIPE, check=True).stdout
                       for script in (old_path, INSTALL)]
            self.assertEqual(outputs[0], outputs[1], system)


if __name__ == "__main__":
    unittest.main()
