#!/usr/bin/env python3
"""A stand-in for "tailcat forward <address> 0:1 0:22", for the tests.

It listens on two loopback ports and prints the lines tailcat prints. The
ssh port sends an SSH banner unless the file $FAKE_TAILCAT_DIR/silent
exists. It records its pid in $FAKE_TAILCAT_DIR/starts. With
$FAKE_TAILCAT_DIR/fail present it exits at once.
"""
import os
import socket
import sys
import threading
import time

state = os.environ["FAKE_TAILCAT_DIR"]
with open(os.path.join(state, "starts"), "a") as starts:
    starts.write("%d\n" % os.getpid())
if os.path.exists(os.path.join(state, "fail")):
    sys.stderr.write("fake tailcat: failing on purpose\n")
    sys.exit(1)
if sys.argv[1:2] != ["forward"]:
    sys.exit(2)


def serve_ssh(listener):
    while True:
        connection, _ = listener.accept()
        if not os.path.exists(os.path.join(state, "silent")):
            connection.sendall(b"SSH-2.0-fake\r\n")
        threading.Timer(10, connection.close).start()


def serve_relay(listener):
    while True:
        connection, _ = listener.accept()
        threading.Timer(10, connection.close).start()


listeners = {}
for remote in ("1", "22"):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    listeners[remote] = listener
# Like tailcat, report each listener once it listens.
time.sleep(float(os.environ.get("FAKE_TAILCAT_DELAY", "0")))
for remote, listener in listeners.items():
    sys.stderr.write("# forwarding 127.0.0.1:%d -> remote localhost:%s\n" % (listener.getsockname()[1], remote))
    sys.stderr.flush()
threading.Thread(target=serve_relay, args=(listeners["1"],), daemon=True).start()
serve_ssh(listeners["22"])
