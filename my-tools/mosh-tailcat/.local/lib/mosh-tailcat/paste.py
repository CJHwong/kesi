"""Forward Ctrl+V for terminals opened before native image paste was installed."""
import os
import sys


def main():
    if len(sys.argv) != 4 or sys.argv[3] not in ("ssh", "tailcat"):
        return 2
    _, host, marker, route = sys.argv
    runtime = os.path.expanduser("~/.local/state/rc-troll/bin/rc-troll")
    args = [runtime, "paste-image", host, marker]
    if route == "tailcat":
        args.append("--tailcat")
    try:
        os.execv(runtime, args)
    except OSError:
        return 2


if __name__ == "__main__":
    sys.exit(main())
