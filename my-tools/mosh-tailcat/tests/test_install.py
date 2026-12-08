"""listener/install.sh in a temp HOME, with fake launchctl, systemctl and uname.

No real service is touched. A fake service "starts" by writing the address
file, unless the service file holds the key in $FAKE_STATE/fail_key.
"""
import os
import shutil
import subprocess
import tempfile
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
start() {
  if [ -f "$FAKE_STATE/fail_key" ] && grep -q "$(cat "$FAKE_STATE/fail_key")" "$1"; then
    rm -f "$FAKE_STATE/running"  # it loads, then the program exits at once
  else
    touch "$FAKE_STATE/running"
    echo tcFAKEADDRESS > "$address"
  fi
}
case "$(basename "$0") $1 $2" in
  "launchctl print"*) [ -f "$FAKE_STATE/running" ] && echo "	state = running"; exit 0 ;;
  "launchctl bootout"*) rm -f "$FAKE_STATE/running" ;;
  "launchctl bootstrap"*) start "$3" ;;
  "systemctl --user is-active") [ -f "$FAKE_STATE/running" ] ;;
  "systemctl --user restart") start "$HOME/.config/systemd/user/mosh-tailcat.service" ;;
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
        self.environment = {"HOME": self.home, "USER": "tester", "FAKE_STATE": self.state, "FAKE_UNAME": "Darwin",
                            "PATH": bin_dir + os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin"}

    @staticmethod
    def write(path, text):
        with open(path, "w") as output:
            output.write(text)
        os.chmod(path, 0o755)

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
        subprocess.run(["plutil", "-lint", "-s", self.target()], check=True)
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
