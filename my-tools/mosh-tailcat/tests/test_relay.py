"""The framing, the server relay and the client link, on loopback sockets."""
import os
import pty
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from helpers import isolated_script

HEADER = struct.Struct(">H")


def frame(payload):
    return HEADER.pack(len(payload)) + payload


def mosh_port_socket():
    """A UDP socket bound in mosh's port range, standing in for mosh-server."""
    for port in range(60950, 61000):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            udp.bind(("127.0.0.1", port))
            return udp
        except OSError:
            udp.close()
    raise unittest.SkipTest("no free port in mosh's range")


def open_fds():
    return len(os.listdir("/dev/fd"))


class FrameReaderTest(unittest.TestCase):
    def setUp(self):
        self.script, _ = isolated_script(self)

    def test_partial_header_and_payload(self):
        reader = self.script.FrameReader()
        data = frame(b"hello") + frame(b"") + frame(b"world")
        frames = []
        for index in range(len(data)):
            frames += reader.feed(data[index:index + 1])
        self.assertEqual(frames, [b"hello", b"", b"world"])
        self.assertEqual(reader.pending(), 0)

    def test_truncated_frame_stays_pending(self):
        reader = self.script.FrameReader()
        self.assertEqual(reader.feed(frame(b"abcdef")[:-2]), [])
        self.assertEqual(reader.pending(), 6)


class ServerTest(unittest.TestCase):
    """serve_connection with a socket pair as the tailcat stream."""

    def setUp(self):
        self.script, _ = isolated_script(self)
        self.script.log_path = os.devnull
        self.script.RELAY_IDLE_TIMEOUT = 0.5
        self.script.HEADER_TIMEOUT = 0.5
        self.client, server = socket.socketpair()
        self.addCleanup(self.client.close)
        self.addCleanup(server.close)
        self.thread = threading.Thread(target=self.script.serve_connection,
                                       args=(server.fileno(), server.fileno()), daemon=True)

    def assert_ends_within(self, seconds):
        self.thread.join(seconds)
        self.assertFalse(self.thread.is_alive(), "the relay did not end")

    def test_no_header_ends(self):
        self.thread.start()
        self.assert_ends_within(3)

    def test_a_transport_check_ends_at_once_and_says_so(self):
        logged = []
        self.script.log = logged.append
        self.thread.start()
        self.client.sendall(frame(HEADER.pack(0)))
        self.assert_ends_within(1)
        self.assertIn("relay ends: transport checked", logged)

    def test_partial_frame_counts_as_silence(self):
        mosh = mosh_port_socket()
        self.addCleanup(mosh.close)
        self.thread.start()
        self.client.sendall(frame(HEADER.pack(mosh.getsockname()[1])) + frame(b"0123456789")[:5])
        self.assert_ends_within(3)

    def test_udp_send_error_drops_the_packet(self):
        class FullSocket:
            def send(self, payload):
                raise OSError(55, "No buffer space available")
        result = self.script.pass_frame(b"x", None, [FullSocket()], [], threading.Event())
        self.assertIsNone(result)

    def test_colours_with_a_missing_command(self):
        result = subprocess.run([sys.executable, self.script.__file__, "colours", "--", "/nonexistent/cmd"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
        self.assertEqual(result.returncode, 127)
        self.assertNotIn("Traceback", result.stderr)

    def test_terminal_restored_after_the_client_dies(self):
        # The child of pty.fork() runs run_client() on a fake mosh-client that
        # sets raw mode and dies without cleanup, then reports the terminal.
        code = ("import importlib.machinery, os, sys, termios\n"
                "import importlib.util\n"
                "path = %r\n"
                "spec = importlib.util.spec_from_file_location('m', path, loader=importlib.machinery.SourceFileLoader('m', path))\n"
                "m = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(m)\n"
                "before = termios.tcgetattr(0)\n"
                "m.run_client([sys.executable, '-c', 'import os, tty; tty.setraw(0); os.kill(os.getpid(), 9)'], dict(os.environ))\n"
                "after = termios.tcgetattr(0)\n"
                "after[3] &= ~termios.PENDIN  # the kernel sets it when canonical mode returns\n"
                "print('RESTORED' if after == before else 'RAW')\n") % self.script.__file__
        pid, fd = pty.fork()
        if pid == 0:
            os.execv(sys.executable, [sys.executable, "-c", code])
        output = b""
        while True:
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            output += chunk
        os.waitpid(pid, 0)
        os.close(fd)
        self.assertIn(b"RESTORED", output)

    def test_terminal_copy_survives_a_paste_while_the_child_floods(self):
        # The child never reads its input and writes 2 MB. A blocking write of
        # the pasted 2 MB into its full input queue would stall both sides.
        code = ("import importlib.machinery, os, pty, sys\n"
                "import importlib.util\n"
                "path = %r\n"
                "spec = importlib.util.spec_from_file_location('m', path, loader=importlib.machinery.SourceFileLoader('m', path))\n"
                "m = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(m)\n"
                "pid, child = pty.fork()\n"
                "if pid == 0:\n"
                "    import tty; tty.setraw(0)\n"
                "    os.write(1, b'y' * 2000000); os._exit(0)\n"
                "m.relay_terminal(child, b'')\n"
                "os.waitpid(pid, 0)\n") % self.script.__file__
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        paste = os.path.join(folder, "paste")
        with open(paste, "wb") as paste_file:
            paste_file.write(b"x" * 2000000)
        with open(paste, "rb") as stdin:
            result = subprocess.run([sys.executable, "-c", code], stdin=stdin, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_port_outside_mosh_range(self):
        self.thread.start()
        self.client.sendall(frame(HEADER.pack(22)))
        self.assert_ends_within(3)

    def test_relays_both_ways(self):
        mosh = mosh_port_socket()
        self.addCleanup(mosh.close)
        mosh.settimeout(3)
        self.script.RELAY_IDLE_TIMEOUT = 5
        self.thread.start()
        self.client.sendall(frame(HEADER.pack(mosh.getsockname()[1])) + frame(b"to-server"))
        payload, relay_address = mosh.recvfrom(100)
        self.assertEqual(payload, b"to-server")
        mosh.sendto(b"to-client", relay_address)
        self.client.settimeout(3)
        reader = self.script.FrameReader()
        frames = []
        while not frames:
            frames = reader.feed(self.client.recv(100))
        self.assertEqual(frames, [b"to-client"])
        self.client.shutdown(socket.SHUT_WR)
        self.assert_ends_within(3)


class FakeForwarder:
    """A TCP listener in place of "tailcat forward": reads the port header,
    then echoes every frame back, or stalls, or hangs up, as told."""

    def __init__(self, mode="echo"):
        self.mode = mode
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.connections = 0
        self.received = []
        self.sockets = []
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            self.connections += 1
            self.sockets.append(connection)
            threading.Thread(target=self.serve, args=(connection,), daemon=True).start()

    def serve(self, connection):
        if self.mode == "hangup":
            connection.close()
            return
        if self.mode == "stall":
            return  # keep it open, read nothing, send nothing
        if self.mode == "trickle":
            # One byte of a frame that never completes, again and again: the
            # socket stays readable, but no packet ever arrives.
            connection.sendall(HEADER.pack(60000))
            while self.mode == "trickle":
                try:
                    connection.sendall(b"x")
                except OSError:
                    return
                time.sleep(0.05)
        reader = FrameReaderFallback()
        header_seen = False
        while True:
            try:
                data = connection.recv(65536)
            except OSError:
                return
            if not data:
                connection.close()
                return
            for payload in reader.feed(data):
                if not header_seen:
                    header_seen = True
                    continue
                self.received.append(payload)
                try:
                    connection.sendall(frame(payload))
                except OSError:
                    return

    def close(self):
        self.listener.close()
        for connection in self.sockets:
            connection.close()


class FrameReaderFallback:
    def __init__(self):
        self.buffer = b""

    def feed(self, data):
        self.buffer += data
        frames = []
        while len(self.buffer) >= 2:
            size = HEADER.unpack(self.buffer[:2])[0]
            if len(self.buffer) < 2 + size:
                break
            frames.append(self.buffer[2:2 + size])
            self.buffer = self.buffer[2 + size:]
        return frames


class LinkTest(unittest.TestCase):
    """TailcatLink between a fake mosh-client socket and a fake forwarder."""

    def setUp(self):
        self.script, _ = isolated_script(self)
        self.script.REDIAL_INTERVAL = 0.05
        self.script.REDIAL_MAX_INTERVAL = 0.2
        self.mosh_client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.mosh_client.bind(("127.0.0.1", 0))
        self.mosh_client.settimeout(0.2)
        self.addCleanup(self.mosh_client.close)

    def start_link(self, forwarder):
        self.addCleanup(forwarder.close)
        self.script.ensure_forwarder = lambda host, address: (forwarder.port, 0)
        link = self.script.TailcatLink("host", "address", 60001)
        link.start()
        self.addCleanup(link.close)
        return link

    def round_trip(self, link, payload, seconds=5):
        """Send until the echo comes back; packets sent while no stream is up are lost."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.mosh_client.sendto(payload, ("127.0.0.1", link.local_port))
            try:
                while True:
                    answer = self.mosh_client.recv(100)
                    if answer == payload:
                        return True
            except socket.timeout:
                continue
        return False

    def test_the_first_packet_after_the_first_dial_gets_through(self):
        # mosh-client starts once the first dial has ended. Its first packet
        # must not be dropped: it would send again only after about 3 seconds.
        link = self.start_link(FakeForwarder())
        self.assertTrue(link.first_dial.wait(5))
        self.mosh_client.sendto(b"first", ("127.0.0.1", link.local_port))
        self.mosh_client.settimeout(2)
        self.assertEqual(self.mosh_client.recv(100), b"first")

    def test_a_failed_first_dial_does_not_hold_the_session(self):
        def down(host, address):
            raise self.script.ForwarderError("the host is down")
        self.script.ensure_forwarder = down
        link = self.script.TailcatLink("host", "address", 60001)
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(link.first_dial.wait(5))
        self.assertIsNone(link.stream)

    def test_recovers_after_failed_forwarder_start(self):
        forwarder = FakeForwarder()
        self.addCleanup(forwarder.close)
        calls = []

        def flaky(host, address):
            calls.append(1)
            if len(calls) <= 2:
                raise self.script.ForwarderError("tailcat forward did not start")
            return forwarder.port, 0

        self.script.ensure_forwarder = flaky
        link = self.script.TailcatLink("host", "address", 60001)
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(self.round_trip(link, b"after-failure"))
        self.assertGreaterEqual(len(calls), 3)

    def test_unexpected_error_in_dial_does_not_kill_the_link(self):
        forwarder = FakeForwarder()
        self.addCleanup(forwarder.close)
        calls = []

        def broken_once(host, address):
            calls.append(1)
            if len(calls) == 1:
                raise SystemExit("an old-style exit from a helper")
            return forwarder.port, 0

        self.script.ensure_forwarder = broken_once
        link = self.script.TailcatLink("host", "address", 60001)
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(self.round_trip(link, b"still-alive"))

    def test_redials_after_hangups_without_leaking(self):
        forwarder = FakeForwarder("hangup")
        link = self.start_link(forwarder)
        deadline = time.monotonic() + 5
        while forwarder.connections < 3 and time.monotonic() < deadline:
            time.sleep(0.05)
        before = open_fds()
        while forwarder.connections < 30 and time.monotonic() < deadline + 5:
            time.sleep(0.05)
        self.assertGreaterEqual(forwarder.connections, 30)
        self.assertLessEqual(open_fds() - before, 3)
        forwarder.mode = "echo"
        self.assertTrue(self.round_trip(link, b"after-hangups"))

    def test_stalled_stream_is_replaced(self):
        self.script.RECEIVE_TIMEOUT = 0.5
        forwarder = FakeForwarder("stall")
        link = self.start_link(forwarder)
        for _ in range(10):
            self.mosh_client.sendto(b"lost", ("127.0.0.1", link.local_port))
            time.sleep(0.1)
        forwarder.mode = "echo"
        self.assertTrue(self.round_trip(link, b"after-stall", seconds=5))
        self.assertGreaterEqual(forwarder.connections, 2)

    def test_trickle_of_an_unfinished_frame_still_counts_as_a_stall(self):
        self.script.RECEIVE_TIMEOUT = 0.5
        forwarder = FakeForwarder("trickle")
        link = self.start_link(forwarder)
        deadline = time.monotonic() + 3
        while forwarder.connections < 2 and time.monotonic() < deadline:
            self.mosh_client.sendto(b"lost", ("127.0.0.1", link.local_port))
            time.sleep(0.1)
        self.assertGreaterEqual(forwarder.connections, 2)

    def test_any_number_of_failures_keeps_the_dialer_alive(self):
        for failures in (1025, 10 ** 6):
            link = self.script.TailcatLink("host", "address", 60001)
            self.addCleanup(link.close)
            link.failures = failures
            self.assertLessEqual(link.redial_delay(), self.script.REDIAL_MAX_INTERVAL)
        forwarder = FakeForwarder()
        self.addCleanup(forwarder.close)
        self.script.ensure_forwarder = lambda host, address: (forwarder.port, 0)
        link = self.script.TailcatLink("host", "address", 60001)
        link.failures = 10 ** 6
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(self.round_trip(link, b"after-a-million"))
        self.assertEqual(link.failures, 0)

    def test_packets_without_a_stream_are_dropped_not_queued(self):
        forwarder = FakeForwarder("hangup")
        link = self.start_link(forwarder)
        for index in range(50):
            self.mosh_client.sendto(b"old-%d" % index, ("127.0.0.1", link.local_port))
        time.sleep(0.3)
        forwarder.mode = "echo"
        self.assertTrue(self.round_trip(link, b"new"))
        self.assertGreater(link.dropped, 0)
        old_after_reconnect = [p for p in forwarder.received if p.startswith(b"old-")]
        self.assertLessEqual(len(old_after_reconnect), 1)

    def test_concurrent_invalidate_closes_once(self):
        forwarder = FakeForwarder()
        link = self.start_link(forwarder)
        self.assertTrue(self.round_trip(link, b"up"))
        stream = link.stream
        errors = []

        def invalidate():
            try:
                link.invalidate(stream, "test")
            except Exception as error:  # the test reports any error
                errors.append(error)

        threads = [threading.Thread(target=invalidate) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertTrue(stream.closed)
        self.assertTrue(self.round_trip(link, b"replaced"))

    def test_a_replaced_stream_that_ends_late_is_not_a_failure(self):
        class Quiet:
            closed = False
            number = 0

            def close(self):
                return True

        link = self.script.TailcatLink("host", "address", 60001)
        self.addCleanup(link.close)
        old, new = Quiet(), Quiet()
        link.stream = new
        link.invalidate(old, "late end of an old stream", answered=False)
        self.assertEqual(link.failures, 0)
        self.assertIs(link.stream, new)
        link.invalidate(new, "no packet back", answered=False)
        self.assertEqual(link.failures, 1)
        self.assertIsNone(link.stream)

    def test_close_stops_all_threads(self):
        forwarder = FakeForwarder()
        link = self.start_link(forwarder)
        self.assertTrue(self.round_trip(link, b"up"))
        link.close()
        for thread in link.threads:
            thread.join(3)
            self.assertFalse(thread.is_alive(), thread.name)


if __name__ == "__main__":
    unittest.main()
