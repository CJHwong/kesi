"""ssh-route: route checks, the race, the SSH identification, the pump and the mDNS parser."""
import contextlib
import importlib.machinery
import importlib.util
import os
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.abspath(os.path.join(HERE, "..", ".local", "bin", "ssh-route"))


def load_script():
    loader = importlib.machinery.SourceFileLoader("ssh_route", SCRIPT)
    spec = importlib.util.spec_from_loader("ssh_route", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def python(code):
    return [sys.executable, "-c", code]


SILENT = python("import time; time.sleep(30)")
BANNER = python("import os, sys, time; os.write(1, b'SSH-2.0-test\\r\\n'); time.sleep(30)")


def gone(pid):
    """True when the pid is neither running nor a zombie."""
    result = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], stdout=subprocess.PIPE, text=True)
    return result.stdout.strip() == ""


class RouteParsingTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_valid_routes(self):
        routes = self.script.parse_routes(["tailcat:desk", "jump:desk", "relay:desk"], "22", in_jump=False)
        self.assertEqual(routes, [("direct", None), ("tailcat", "desk"), ("jump", "desk"), ("relay", "desk")])

    def test_relay_dropped_inside_a_jump(self):
        routes = self.script.parse_routes(["tailcat:desk", "relay:desk"], "22", in_jump=True)
        self.assertEqual(routes, [("direct", None), ("tailcat", "desk")])

    def test_rejects_bad_routes(self):
        for bad in (["ftp:desk"], ["tailcat:"], ["tailcat"], ["jump:-oProxyCommand=x"], ["jump:a b"]):
            with self.assertRaises(self.script.RouteError, msg=bad):
                self.script.parse_routes(bad, "22", in_jump=False)

    def test_tailcat_reaches_port_22_only(self):
        with self.assertRaises(self.script.RouteError):
            self.script.parse_routes(["tailcat:desk"], "2222", in_jump=False)

    def test_rejects_bad_targets(self):
        for host, port in (("-oProxyCommand=x", "22"), ("desk;reboot", "22"), ("desk", "x"), ("desk", "70000"),
                           ("desk", "\u00b2")):
            with self.assertRaises(self.script.RouteError, msg=(host, port)):
                self.script.check_target(host, port)
        self.script.check_target("desk.local.", "22")
        self.script.check_target("fe80::1%en0", "22")


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_jump_brackets_an_ipv6_target(self):
        command = self.script.build_command("jump", "bastion", "fe80::1%en0", "22")[0]
        self.assertIn("[fe80::1%en0]:22", command)
        command = self.script.build_command("jump", "bastion", "desk.local", "22")[0]
        self.assertIn("desk.local:22", command)

    def test_relay_needs_no_base64_or_nc(self):
        # macOS 12 and older have "base64 -D", not "-d". The relay host must
        # need nothing but python3, and the relay uses one connection.
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        for name, body in (("base64", "echo 'base64: invalid option -- d' >&2; exit 64"),
                           ("nc", "echo 'nc must not run' >&2; exit 64")):
            path = os.path.join(folder, name)
            with open(path, "w") as stub:
                stub.write("#!/bin/sh\n%s\n" % body)
            os.chmod(path, 0o755)
        server = EchoServer()
        self.addCleanup(server.listener.close)
        remote = self.script.build_command("relay", "relay-host", "localhost", str(server.port))[0][-1]
        result = subprocess.run(["sh", "-c", remote], input=b"hello\n", stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"]),
                                timeout=20)
        self.assertEqual(result.stdout, b"SSH-2.0-echo\r\nhello\n", result.stderr)
        self.assertEqual(server.accepts, 1)


def relay_namespace(script):
    namespace = {}
    exec(script.relay_source(), namespace)
    return namespace


class SilentServer:
    """Takes connections and sends nothing, or the given bytes."""

    def __init__(self, reply=b""):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.reply = reply
        self.held = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.held.append(connection)
            connection.sendall(self.reply)


class ScriptedServer:
    """Sends an SSH banner, then hands each connection to a function in a thread."""

    def __init__(self, handle):
        self.listener = socket.socket()
        # Small buffers, so the kernel cannot hold a whole transfer and hide
        # a relay that stops reading. Accepted sockets inherit them.
        for option in (socket.SO_RCVBUF, socket.SO_SNDBUF):
            self.listener.setsockopt(socket.SOL_SOCKET, option, 16384)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.port = self.listener.getsockname()[1]
        self.handle = handle
        self.result = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        connection, _ = self.listener.accept()
        connection.sendall(b"SSH-2.0-scripted\r\n")
        self.result.append(self.handle(connection))


def read_all(connection):
    received = 0
    while True:
        data = connection.recv(65536)
        if not data:
            return received
        received += len(data)


class RelayPumpTest(unittest.TestCase):
    """The relay script, run as the relay host runs it, against a local server."""

    def run_relay(self, server, upload, timeout=30):
        self.addCleanup(server.listener.close)
        remote = load_script().build_command("relay", "relay-host", "localhost", str(server.port))[0][-1]
        relay = subprocess.Popen(["sh", "-c", remote], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

        def send():
            with contextlib.suppress(BrokenPipeError):
                relay.stdin.write(upload)
            relay.stdin.close()

        sender = threading.Thread(target=send, daemon=True)
        sender.start()
        timer = threading.Timer(timeout, relay.kill)
        timer.start()
        output = relay.stdout.read()
        relay.wait()
        timer.cancel()
        sender.join(5)
        return output, relay.returncode

    def test_what_the_client_sends_after_the_server_half_closes_arrives(self):
        def half_close_then_count(connection):
            connection.shutdown(socket.SHUT_WR)
            return read_all(connection)

        server = ScriptedServer(half_close_then_count)
        upload = os.urandom(1 << 20)
        output, status = self.run_relay(server, upload)
        self.assertEqual(output, b"SSH-2.0-scripted\r\n")
        self.assertEqual(status, 0)
        self.assertEqual(server.result, [len(upload)])

    def test_both_directions_full_at_once_do_not_deadlock(self):
        # The server writes 4 MB before it reads anything. A relay that blocks
        # writing the client's bytes to it never reads, and both wait forever.
        download = os.urandom(4 << 20)

        def write_then_read(connection):
            connection.sendall(download)
            received = read_all(connection)
            connection.close()
            return received

        server = ScriptedServer(write_then_read)
        upload = os.urandom(4 << 20)
        output, status = self.run_relay(server, upload)
        self.assertEqual(output, b"SSH-2.0-scripted\r\n" + download)
        self.assertEqual(server.result, [len(upload)])
        self.assertEqual(status, 0)


class RelayOpenTest(unittest.TestCase):
    """The relay keeps the first connection that sends an SSH banner."""

    def setUp(self):
        self.open_ssh = relay_namespace(load_script())["open_ssh"]
        self.good = EchoServer()
        self.addCleanup(self.good.listener.close)

    def server(self, reply=b""):
        server = SilentServer(reply)
        self.addCleanup(server.listener.close)
        return server

    def test_an_address_that_sends_no_banner_is_skipped(self):
        silent = self.server()
        connection, data = self.open_ssh([("127.0.0.1", silent.port), ("127.0.0.1", self.good.port)], 0.5, 5)
        self.addCleanup(connection.close)
        self.assertEqual(data, b"SSH-2.0-echo\r\n")
        self.assertEqual(self.good.accepts, 1)

    def test_an_address_with_a_bad_banner_is_skipped(self):
        bad = self.server(b"SSH-1.5-old\r\n")
        connection, data = self.open_ssh([("127.0.0.1", bad.port), ("127.0.0.1", self.good.port)], 2, 5)
        self.addCleanup(connection.close)
        self.assertEqual(data, b"SSH-2.0-echo\r\n")

    def test_an_address_that_refuses_is_skipped(self):
        # 192.0.2.1 is TEST-NET-1: nothing answers there.
        connection, data = self.open_ssh([("192.0.2.1", 22), ("127.0.0.1", self.good.port)], 0.5, 5)
        self.addCleanup(connection.close)
        self.assertEqual(data, b"SSH-2.0-echo\r\n")

    def test_bytes_after_the_banner_are_kept(self):
        eager = self.server(b"SSH-2.0-eager\r\n\x00\x00\x01\x0ckex")
        connection, data = self.open_ssh([("127.0.0.1", eager.port)], 2, 5)
        self.addCleanup(connection.close)
        self.assertEqual(data, b"SSH-2.0-eager\r\n\x00\x00\x01\x0ckex")

    def test_a_repeated_address_is_tried_once(self):
        # getaddrinfo with no socket type lists each address once per type.
        silent = self.server()
        targets = [("127.0.0.1", silent.port)] * 3 + [("127.0.0.1", self.good.port)]
        connection, data = self.open_ssh(targets, 1, 2.5)
        self.addCleanup(connection.close)
        self.assertEqual(data, b"SSH-2.0-echo\r\n")

    def test_the_system_resolver_lists_each_address_once(self):
        resolve = relay_namespace(load_script())["resolve_with_system"]
        self.assertEqual(resolve("localhost", 2), ["127.0.0.1"])

    def test_the_overall_deadline_ends_the_search(self):
        silent = [self.server() for _ in range(3)]
        began = time.monotonic()
        connection, data = self.open_ssh([("127.0.0.1", server.port) for server in silent], 3, 1)
        self.assertIsNone(connection)
        self.assertLess(time.monotonic() - began, 2)


class IdentificationTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def scan(self, data):
        return self.script.scan_identification(data)[0]

    def test_needs_the_whole_line(self):
        self.assertEqual(self.scan(b"SS"), "more")
        self.assertEqual(self.scan(b"SSH-2.0-Open"), "more")
        self.assertEqual(self.scan(b"SSH-2.0-OpenSSH_9.8\r\n"), "ok")

    def test_lines_before_the_identification(self):
        self.assertEqual(self.scan(b"Welcome\r\nNo SSH here yet\r\n"), "more")
        self.assertEqual(self.scan(b"Welcome\r\nSSH-2.0-x\r\n\x00\x00\x01"), "ok")

    def test_rejects(self):
        self.assertEqual(self.scan(b"SSH-1.5-old\r\n"), "bad")
        self.assertEqual(self.scan(b"SSH-2.0-" + b"x" * 300 + b"\r\n"), "bad")
        self.assertEqual(self.scan(b"x" * 300), "more")  # a long line before the banner is allowed
        self.assertEqual(self.scan(b"x" * 2000), "bad")
        self.assertEqual(self.scan(b"line\r\n" * 2000), "bad")

    def test_keeps_every_byte_from_a_fragmented_banner(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        sent = b"Hello\r\nSSH-2.0-test\r\n\x00\x00\x00\x0cKEXINIT"

        def trickle():
            for index in range(len(sent)):
                os.write(write_fd, sent[index:index + 1])
                time.sleep(0.002)
            os.close(write_fd)

        threading.Thread(target=trickle).start()
        banner, reason = self.script.wait_for_banner(read_fd, time.monotonic() + 5, 5)
        self.assertIsNone(reason)
        rest = b""
        while True:
            chunk = os.read(read_fd, 100)
            if not chunk:
                break
            rest += chunk
        self.assertEqual(banner + rest, sent)

    def test_eof_and_timeout(self):
        read_fd, write_fd = os.pipe()
        self.addCleanup(os.close, read_fd)
        os.write(write_fd, b"SSH-2.0")
        banner, reason = self.script.wait_for_banner(read_fd, time.monotonic() + 0.3, 0.3)
        self.assertIsNone(banner)
        self.assertIn("no SSH banner", reason)
        os.close(write_fd)
        banner, reason = self.script.wait_for_banner(read_fd, time.monotonic() + 1, 1)
        self.assertIn("closed", reason)


class RaceTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()
        self.script.BANNER_TIMEOUT = {"direct": 0.5, "tailcat": 0.5, "jump": 0.5, "relay": 0.5}
        self.script.DIRECT_HEAD_START = 0.1
        self.script.log = lambda host, message: None
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def run_race(self, commands, timeout=10):
        def build(kind, value, host, port):
            command = commands[kind]
            command = command() if callable(command) else command
            return [command] if command else None

        self.script.build_command = build
        contest = self.script.Race("desk", "22", time.monotonic() + timeout)
        self.addCleanup(contest.stop_all)
        routes = [(kind, None) for kind in commands]
        result = []
        thread = threading.Thread(target=lambda: result.append(self.script.race(contest, routes)), daemon=True)
        thread.start()
        thread.join(timeout + 5)
        self.assertFalse(thread.is_alive(), "race() did not return")
        return result[0], contest

    def pid_recorder(self, name):
        path = os.path.join(self.folder, name)
        return python("import os, time; open(%r, 'w').write(str(os.getpid())); time.sleep(30)" % path), path

    def test_missing_program_fails_the_route_without_a_hang(self):
        winner, _ = self.run_race({"direct": ["/nonexistent/nc"], "tailcat": BANNER})
        self.assertEqual(winner[0], "tailcat")

    def test_route_that_raises_fails_without_a_hang(self):
        def broken():
            raise RuntimeError("broken config")
        winner, _ = self.run_race({"direct": broken, "tailcat": broken})
        self.assertIsNone(winner)

    def test_overall_deadline(self):
        self.script.BANNER_TIMEOUT = {"direct": 60, "tailcat": 60, "jump": 60, "relay": 60}
        started = time.monotonic()
        winner, _ = self.run_race({"direct": SILENT, "tailcat": SILENT}, timeout=1)
        self.assertIsNone(winner)
        self.assertLess(time.monotonic() - started, 4)

    def test_losing_child_is_stopped_and_reaped(self):
        self.script.BANNER_TIMEOUT = {"direct": 3, "tailcat": 3, "jump": 3, "relay": 3}
        slow_direct, pid_file = self.pid_recorder("direct")

        def resolve_late():
            time.sleep(0.3)  # resolves after its head start, so tailcat runs too
            return slow_direct

        slow_banner = python("import os, time; time.sleep(0.8); os.write(1, b'SSH-2.0-t\\r\\n'); time.sleep(30)")
        winner, contest = self.run_race({"direct": resolve_late, "tailcat": slow_banner})
        self.assertEqual(winner[0], "tailcat")
        with open(pid_file) as recorded:
            loser = int(recorded.read())
        deadline = time.monotonic() + 5
        while not gone(loser) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(gone(loser))

    def test_route_starting_after_the_decision_never_runs(self):
        late, pid_file = self.pid_recorder("late")

        def resolve_very_late():
            time.sleep(0.5)
            return late

        winner, _ = self.run_race({"direct": resolve_very_late, "tailcat": BANNER})
        self.assertEqual(winner[0], "tailcat")
        time.sleep(1)
        self.assertFalse(os.path.exists(pid_file))


    def test_unresolved_direct_route_ends_the_head_start(self):
        # The banner comes 0.4 s after Python starts. On a loaded machine
        # that passes the 0.5 s the other tests allow.
        self.script.BANNER_TIMEOUT = dict(self.script.BANNER_TIMEOUT, tailcat=5)
        late, pid_file = self.pid_recorder("jump")
        slow_banner = python("import os, time; time.sleep(0.4); os.write(1, b'SSH-2.0-t\\r\\n'); time.sleep(30)")
        winner, _ = self.run_race({"direct": lambda: None, "tailcat": slow_banner, "jump": late})
        self.assertEqual(winner[0], "tailcat")
        time.sleep(0.5)
        self.assertFalse(os.path.exists(pid_file), "jump ran beside tailcat")

    def test_banner_after_the_decision_closes_its_pipes(self):
        self.script.build_command = lambda kind, value, host, port: [python(
            "import os, time; time.sleep(0.3); os.write(1, b'SSH-2.0-t\\r\\n'); time.sleep(30)")]
        contest = self.script.Race("desk", "22", time.monotonic() + 10)
        self.addCleanup(contest.stop_all)
        threading.Timer(0.1, lambda: setattr(contest, "decided", True)).start()
        outcome = contest.run_attempt("tailcat", None)
        self.assertEqual(outcome[0], "failed")
        child = contest.children[0]
        self.assertIsNotNone(child.poll())
        self.assertTrue(child.stdout.closed and child.stdin.closed)


    def test_relay_and_jump_pass_the_chain_on(self):
        for kind in ("jump", "relay"):
            record = os.path.join(self.folder, kind)
            self.script.build_command = lambda kind, value, host, port, record=record: [python(
                "import os; open(%r, 'w').write(os.environ.get('SSH_ROUTE_CHAIN', '') + ' ' + "
                "os.environ.get('SSH_ROUTE_IN_JUMP', ''))" % record)]
            contest = self.script.Race("desk", "22", time.monotonic() + 10, chain="laptop,desk")
            self.addCleanup(contest.stop_all)
            contest.run_attempt(kind, "hop")
            with open(record) as recorded:
                self.assertEqual(recorded.read(), "laptop,desk 1", kind)

    def test_stopping_a_route_spares_the_shared_forwarder(self):
        forwarder_file = os.path.join(self.folder, "forwarder")
        proxy, proxy_file = self.pid_recorder("proxy")
        # Like mosh-tailcat proxy: start a forwarder in its own session, then
        # wait for it without a banner.
        proxy = python("import os, subprocess, sys, time; "
                       "forwarder = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], "
                       "start_new_session=True); open(%r, 'w').write(str(forwarder.pid)); "
                       "open(%r, 'w').write(str(os.getpid())); time.sleep(30)" % (forwarder_file, proxy_file))
        self.script.build_command = lambda kind, value, host, port: [proxy]
        contest = self.script.Race("desk", "22", time.monotonic() + 10)
        contest.start("tailcat", "desk")
        deadline = time.monotonic() + 5
        while not os.path.exists(proxy_file) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)
        contest.stop_all()
        with open(proxy_file) as recorded:
            proxy_pid = int(recorded.read())
        with open(forwarder_file) as recorded:
            forwarder_pid = int(recorded.read())
        self.addCleanup(lambda: os.kill(forwarder_pid, signal.SIGKILL))
        self.assertTrue(gone(proxy_pid))
        self.assertFalse(gone(forwarder_pid))

    def test_next_address_after_one_that_fails(self):
        server = EchoServer()
        self.addCleanup(server.listener.close)
        self.script.BANNER_TIMEOUT = dict(self.script.BANNER_TIMEOUT, direct=2)
        # 192.0.2.1 is TEST-NET-1: nothing answers there.
        self.script.resolve_locally = lambda host, timeout: ["192.0.2.1", "127.0.0.1"]
        contest = self.script.Race("desk.local.", str(server.port), time.monotonic() + 10)
        self.addCleanup(contest.stop_all)
        outcome = contest.run_attempt("direct", None)
        self.assertEqual(outcome[0], "won", outcome)
        self.assertEqual(outcome[4], b"SSH-2.0-echo\r\n")


class AddressTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_link_local_ipv6_keeps_its_scope(self):
        name = socket.if_indextoname(1)
        self.assertEqual(self.script.address_text(socket.AF_INET6, ("fe80::1", 22, 0, 1)), "fe80::1%" + name)
        self.assertEqual(self.script.address_text(socket.AF_INET6, ("2001:db8::1", 22, 0, 0)), "2001:db8::1")
        self.assertEqual(self.script.address_text(socket.AF_INET, ("192.0.2.1", 22)), "192.0.2.1")


class PumpTest(unittest.TestCase):
    def setUp(self):
        self.script = load_script()

    def test_route_that_closes_its_output_first_still_gets_all_input(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        record = os.path.join(folder, "input")
        child = subprocess.Popen(python("import os, shutil, sys; os.close(1); "
                                        "shutil.copyfileobj(sys.stdin.buffer, open(%r, 'wb'))" % record),
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(child.kill)
        ssh_in, to_pump = os.pipe()
        from_pump, ssh_out = os.pipe()
        thread = threading.Thread(target=self.script.pump, args=(child, b"SSH-2.0-t\r\n", ssh_in, ssh_out),
                                  daemon=True)
        thread.start()
        # The route's output ends first: ssh must see that end at once.
        received, ended = b"", False
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if not select.select([from_pump], [], [], 0.1)[0]:
                continue
            chunk = os.read(from_pump, 65536)
            if not chunk:
                ended = True
                break
            received += chunk
        self.assertEqual(received, b"SSH-2.0-t\r\n")
        self.assertTrue(ended, "ssh did not see the end of the route's output")
        # ssh still sends, then closes. Nothing it sent may be lost.
        payload = os.urandom(300 * 1024)
        os.write(to_pump, payload[:1000])
        time.sleep(0.2)
        with os.fdopen(to_pump, "wb") as writer:
            writer.write(payload[1000:])
        thread.join(10)
        self.assertFalse(thread.is_alive(), "pump did not end")
        child.stdin.close()
        child.wait(5)
        with open(record, "rb") as recorded:
            self.assertEqual(recorded.read(), payload)
        for fd in (ssh_in, from_pump):
            with contextlib.suppress(OSError):
                os.close(fd)


class EchoServer:
    """A stand-in sshd: send a banner, then echo every byte."""

    def __init__(self):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.accepts = 0
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.accepts += 1
            threading.Thread(target=self.echo, args=(connection,), daemon=True).start()

    @staticmethod
    def echo(connection):
        connection.sendall(b"SSH-2.0-echo\r\n")
        while True:
            data = connection.recv(65536)
            if not data:
                connection.shutdown(socket.SHUT_WR)
                return
            connection.sendall(data)


class ScriptTest(unittest.TestCase):
    """ssh-route as ssh runs it, against a local echo server on the direct route."""

    def setUp(self):
        self.server = EchoServer()
        self.addCleanup(self.server.listener.close)
        self.environment = dict(os.environ)
        self.environment.pop("SSH_ROUTE_CHAIN", None)

    def start(self, *arguments):
        process = subprocess.Popen([sys.executable, SCRIPT, *arguments], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.environment)
        self.addCleanup(process.kill)
        return process

    def test_bulk_both_ways_with_a_slow_reader(self):
        process = self.start("127.0.0.1", str(self.server.port))
        payload = os.urandom(8 * 1024 * 1024)
        expected = b"SSH-2.0-echo\r\n" + payload
        received = []

        def read_slowly():
            # Stop at the last byte, not at EOF: OpenBSD nc keeps the
            # connection open after its input ends, unless given -N.
            total = 0
            while total < len(expected):
                chunk = process.stdout.read1(65536)
                if not chunk:
                    return
                received.append(chunk)
                total += len(chunk)
                time.sleep(0.0005)

        reader = threading.Thread(target=read_slowly, daemon=True)
        reader.start()
        process.stdin.write(payload)
        process.stdin.close()
        reader.join(60)
        self.assertFalse(reader.is_alive(), "the pump stalled")
        self.assertEqual(b"".join(received), expected)

    def test_cycle_is_refused(self):
        self.environment["SSH_ROUTE_CHAIN"] = "desk.local."
        process = self.start("desk.local.", "22", "jump:desk")
        _, errors = process.communicate(timeout=10)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn(b"cycle", errors)

    def test_bad_route_is_refused_before_any_dial(self):
        process = self.start("127.0.0.1", str(self.server.port), "ftp:desk")
        _, errors = process.communicate(timeout=10)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn(b"ftp", errors)

    def test_sigterm_stops_the_route(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        pid_file = os.path.join(folder, "nc.pid")
        with open(os.path.join(folder, "nc"), "w") as fake_nc:
            fake_nc.write("#!/bin/sh\necho $$ > %s\nexec sleep 30\n" % pid_file)
        os.chmod(os.path.join(folder, "nc"), 0o755)
        self.environment["PATH"] = folder + os.pathsep + self.environment["PATH"]
        process = self.start("127.0.0.1", "22")
        deadline = time.monotonic() + 5
        while not os.path.exists(pid_file) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.1)
        with open(pid_file) as recorded:
            nc_pid = int(recorded.read())
        process.send_signal(signal.SIGTERM)
        process.wait(5)
        deadline = time.monotonic() + 5
        while not gone(nc_pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(gone(nc_pid))


def dns_name(text):
    return b"".join(bytes([len(label)]) + label.encode() for label in text.split(".")) + b"\0"


def dns_record(owner, rtype, data, rclass=0x8001):
    return owner + struct.pack(">HHIH", rtype, rclass, 120, len(data)) + data


def dns_packet(answers, questions=b"", question_count=0, flags=0x8400):
    return struct.pack(">6H", 0, flags, question_count, len(answers), 0, 0) + questions + b"".join(answers)


class ResolverTest(unittest.TestCase):
    """The parser that runs on the relay host."""

    def setUp(self):
        namespace = {"__name__": "resolver"}
        exec(load_script().relay_source(), namespace)
        self.parse = namespace["parse_addresses"]

    def test_a_record(self):
        packet = dns_packet([dns_record(dns_name("lab.local"), 1, bytes([192, 168, 1, 9]))])
        self.assertEqual(self.parse(packet, "lab.local."), ["192.168.1.9"])

    def test_case_and_compression(self):
        question = dns_name("LAB.local") + struct.pack(">HH", 1, 1)
        pointer = b"\xc0\x0c"  # offset 12: the question's name
        packet = dns_packet([dns_record(pointer, 1, bytes([10, 0, 0, 5]))], question, 1)
        self.assertEqual(self.parse(packet, "lab.local"), ["10.0.0.5"])

    def test_ignores_other_owners_and_queries(self):
        other = dns_record(dns_name("printer.local"), 1, bytes([10, 0, 0, 7]))
        self.assertEqual(self.parse(dns_packet([other]), "lab.local"), [])
        query = dns_packet([dns_record(dns_name("lab.local"), 1, bytes([10, 0, 0, 5]))], flags=0)
        self.assertEqual(self.parse(query, "lab.local"), [])

    def test_several_records_prefers_ipv4(self):
        ipv6 = socket.inet_pton(socket.AF_INET6, "2001:db8::9")
        link_local = socket.inet_pton(socket.AF_INET6, "fe80::9")
        packet = dns_packet([
            dns_record(dns_name("lab.local"), 28, ipv6),
            dns_record(dns_name("lab.local"), 28, link_local),
            dns_record(dns_name("lab.local"), 16, b"\x03txt"),
            dns_record(dns_name("lab.local"), 1, bytes([10, 0, 0, 5])),
        ])
        self.assertEqual(self.parse(packet, "lab.local"), ["10.0.0.5", "2001:db8::9"])

    def test_damaged_packets(self):
        good = dns_packet([dns_record(dns_name("lab.local"), 1, bytes([10, 0, 0, 5]))])
        for cut in range(len(good)):
            self.parse(good[:cut], "lab.local")  # must not raise
        loop = dns_packet([dns_record(b"\xc0\x0c", 1, bytes([10, 0, 0, 5]))])
        self.assertEqual(self.parse(loop, "lab.local"), [])
        wrong_length = dns_packet([dns_record(dns_name("lab.local"), 1, bytes([10, 0, 0]))])
        self.assertEqual(self.parse(wrong_length, "lab.local"), [])


if __name__ == "__main__":
    unittest.main()
