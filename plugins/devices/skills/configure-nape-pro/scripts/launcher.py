#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Drive the Keychron Launcher for a Nape Pro trackball.

The Launcher keeps one armed target (a button or a knob direction) and that
selection survives tab switches. A click on any action item writes to whatever
is armed, so a stray click can silently overwrite a working binding on a device
with no undo. This script makes the safe order the easy order: it verifies the
armed target before it writes anything, and it refuses to save when the builder
does not hold exactly what the caller expected.

Every command prints one line of JSON. Every failure prints an XML block on
stderr and exits non-zero.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys

SESSION = "chrome"
CONNECT_PROMPT = "Please select the device you want to connect"

# Every route in the app is a hash route. All eight keymap tabs share one route,
# so the route names the page and the tab is separate state.
ROUTE_KEYMAP = "#/trackball/key"
ROUTE_DPI = "#/trackball/dpi"
ROUTE_ADVANCED = "#/trackball/advance"
ROUTE_MACRO = "#/trackball/macro"
ROUTE_FIRMWARE = "#/trackball/firmware/kld"
ROUTE_SETTINGS = "#/setting"

BUTTON_ORDER = ["03", "04", "01", "02", "m1", "m2"]
KNOB_ORDER = ["knob-ccw", "knob-cw"]
MOD_ORDER = ["Control", "Shift", "Alt/Option", "Win/Command"]

STATE_JS = """(() => JSON.stringify({
  route: location.hash,
  disconnected: document.body.innerText.includes(%s),
  labels: [...document.querySelectorAll("div.label")].map(e => e.textContent.trim()),
  knob: [...document.querySelectorAll("div.label-btn")].map(e => e.textContent.trim()),
  armedButtons: [...document.querySelectorAll("div.label")].map((e, i) => e.classList.contains("active") ? i : -1).filter(i => i >= 0),
  armedKnob: [...document.querySelectorAll("div.label-btn")].map((e, i) => e.classList.contains("active") ? i : -1).filter(i => i >= 0),
  mods: [...document.querySelectorAll("div.key-btns > div")].filter(e => e.classList.contains("active")).map(e => e.textContent.trim()),
  key: document.querySelector(".key-input") ? document.querySelector(".key-input").textContent.trim() : null
}))()""" % json.dumps(CONNECT_PROMPT)


class LauncherError(Exception):
    """A refusal. The caller asked for something the page does not support."""


def fail(code: str, message: str, **detail: object) -> None:
    lines = [f"<error code=\"{code}\">", f"  <message>{message}</message>"]
    for name, value in detail.items():
        lines.append(f"  <{name}>{value}</{name}>")
    lines.append("</error>")
    print("\n".join(lines), file=sys.stderr)
    raise SystemExit(1)


def run_cli(args: list[str]) -> str:
    proc = subprocess.run(
        ["playwright-cli", f"-s={SESSION}", *args],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise LauncherError(proc.stderr.strip() or proc.stdout.strip())
    return proc.stdout


def evaluate(expression: str) -> object:
    """Evaluate one JS expression and return the parsed value.

    The CLI wraps the input as ``() => (expr)``, so a statement body is a syntax
    error. Every expression this script sends is therefore a single IIFE call
    that returns a JSON string.
    """
    out = run_cli(["eval", expression, "--raw"]).strip()
    if not out:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return out


def read_state() -> dict:
    raw = evaluate(STATE_JS)
    if not isinstance(raw, str):
        fail("NOT_JSON", "The page state did not parse. Is the Launcher page loaded?")
    return json.loads(raw)


def click(target: str) -> None:
    run_cli(["click", target])


def goto_route(route: str) -> None:
    evaluate(f'(() => {{ location.hash = "{route}"; return "ok"; }})()')


def require_device_panel(state: dict) -> dict:
    """Prove the Customize page is showing with a live device panel.

    The route alone does not prove this, because every keymap tab shares one
    route. The six button labels are the real evidence that the panel is up.
    """
    if state["disconnected"]:
        fail(
            "DEVICE_NOT_CONNECTED",
            "The connect screen is showing. Run the connect command first.",
        )
    if len(state["labels"]) != 6:
        fail(
            "NO_DEVICE_PANEL",
            "The Customize page is not showing a device panel. Run the disarm command, "
            "which returns to Customize and reconnects.",
            route=state["route"],
            labelsFound=len(state["labels"]),
        )
    return state


def cmd_status(_args: argparse.Namespace) -> None:
    state = read_state()
    state["buttonOrder"] = BUTTON_ORDER
    state["knobOrder"] = KNOB_ORDER
    print(json.dumps(state))


def cmd_connect(_args: argparse.Namespace) -> None:
    state = read_state()
    if not state["disconnected"]:
        print(json.dumps({"connected": True, "changed": False}))
        return
    click("div.paired-device-card")
    after = read_state()
    if after["disconnected"]:
        fail(
            "CONNECT_FAILED",
            "The device card was clicked but the connect screen is still showing. "
            "The HID permission may need a human click in the browser.",
        )
    print(json.dumps({"connected": True, "changed": True, "labels": after["labels"]}))


def cmd_disarm(_args: argparse.Namespace) -> None:
    """Reload, reconnect, and prove nothing is armed.

    Reloading is the only way to clear the armed selection that has been verified.
    The reload drops the device session, so this command reconnects afterwards.
    It lands on Customize first, because a reload keeps whatever route it was on.
    """
    goto_route(ROUTE_KEYMAP)
    run_cli(["reload"])
    state = read_state()
    if state["disconnected"]:
        click("div.paired-device-card")
        state = read_state()
    if state["disconnected"]:
        fail("CONNECT_FAILED", "The reload succeeded but the device did not reconnect.")
    if state["armedButtons"] or state["armedKnob"]:
        fail(
            "STILL_ARMED",
            "A target is armed after a reload. Do not write until this is understood.",
            armedButtons=state["armedButtons"],
            armedKnob=state["armedKnob"],
        )
    print(json.dumps({"armed": [], "labels": state["labels"], "knob": state["knob"]}))


def cmd_read(args: argparse.Namespace) -> None:
    state = require_device_panel(read_state())
    if args.layer is None:
        print(json.dumps({"labels": state["labels"], "knob": state["knob"]}))
        return
    cmd_layer(argparse.Namespace(layer=args.layer))
    state = require_device_panel(read_state())
    print(json.dumps({"layer": args.layer, "labels": state["labels"], "knob": state["knob"]}))


def cmd_layer(args: argparse.Namespace) -> None:
    """Select an editor layer from the layer rail.

    The rail holds a header at index 0, then layers 0 to 7 at indices 1 to 8,
    then the eight angles at indices 9 to 16.
    """
    if not 0 <= args.layer <= 7:
        fail("BAD_LAYER", "A layer number runs from 0 to 7.", got=args.layer)
    require_device_panel(read_state())
    index = args.layer + 1
    click(f"li >> nth={index}")
    name = evaluate(f"document.querySelectorAll('li')[{index}].textContent.trim()")
    if str(name).strip() != str(args.layer):
        fail(
            "LAYER_NOT_SELECTED",
            "The layer rail did not land on the layer that was asked for.",
            wanted=args.layer,
            got=name,
        )
    print(json.dumps({"layer": args.layer, "selected": name}))


def cmd_tab(args: argparse.Namespace) -> None:
    require_device_panel(read_state())
    click(f'[role=tab]:has-text("{args.name}")')
    selected = evaluate(
        "(() => {const t=document.querySelector('[role=tab][aria-selected=true]');"
        "return t ? t.textContent.trim() : null;})()"
    )
    if selected is None or args.name not in str(selected):
        fail(
            "TAB_NOT_SELECTED",
            "The tab that was asked for is not the selected tab.",
            wanted=args.name,
            got=selected,
        )
    print(json.dumps({"tab": selected}))


def cmd_select(args: argparse.Namespace) -> None:
    """Arm one target, then prove it is the only armed target.

    A click on an already armed label toggles it off, and a click that misses
    leaves the previous target armed. Both cases would send the next assignment
    somewhere the caller did not intend, so this verifies rather than assumes.
    """
    require_device_panel(read_state())
    if args.knob is not None:
        if not 0 <= args.knob <= 1:
            fail("BAD_KNOB", "A knob direction is 0 (counter-clockwise) or 1 (clockwise).", got=args.knob)
        click(f"div.label-btn >> nth={args.knob}")
        wanted_buttons, wanted_knob = [], [args.knob]
        name = KNOB_ORDER[args.knob]
    else:
        if not 0 <= args.button <= 5:
            fail("BAD_BUTTON", "A button index runs from 0 to 5.", got=args.button)
        click(f"div.label >> nth={args.button}")
        wanted_buttons, wanted_knob = [args.button], []
        name = BUTTON_ORDER[args.button]

    state = read_state()
    if state["armedButtons"] != wanted_buttons or state["armedKnob"] != wanted_knob:
        fail(
            "SELECTION_DID_NOT_TAKE",
            "The armed target is not the target that was asked for. Nothing was written. "
            "If a click does nothing, the Chrome window may need focus once.",
            wanted=name,
            armedButtons=state["armedButtons"],
            armedKnob=state["armedKnob"],
        )
    print(json.dumps({"armed": name, "buttonIndex": args.button, "knobIndex": args.knob}))


def armed_label(state: dict) -> str | None:
    """Return the label on the armed target, whichever kind it is."""
    if state["armedButtons"]:
        return state["labels"][state["armedButtons"][0]]
    if state["armedKnob"]:
        return state["knob"][state["armedKnob"][0]]
    return None


def cmd_assign(args: argparse.Namespace) -> None:
    """Click one action item and prove the armed target received it.

    The proof is the armed target's own label. For a plain key the label reads
    back as the action text. For a chord it reads back as device notation, so a
    change counts too. A no-op re-assignment is legitimate and is not an error;
    the click landing on the right element is what the click failure reports.
    """
    require_device_panel(read_state())
    before = read_state()
    if len(before["armedButtons"]) + len(before["armedKnob"]) != 1:
        fail(
            "NOTHING_ARMED",
            "Exactly one target must be armed before an assignment. Run disarm, then select.",
            armedButtons=before["armedButtons"],
            armedKnob=before["armedKnob"],
        )
    try:
        click(f'[role=tabpanel] >> text="{args.action}"')
    except LauncherError:
        fail(
            "ACTION_NOT_FOUND",
            "No action item on this tab carries that text. Check the tab, not only the name.",
            action=args.action,
            route=before["route"],
        )
    after = read_state()
    landed = armed_label(after)
    moved = after["labels"] != before["labels"] or after["knob"] != before["knob"]
    if landed != args.action and not moved:
        fail(
            "LABEL_UNCHANGED",
            "The action was clicked but the armed target did not change. Nothing is proven.",
            action=args.action,
            labelBefore=armed_label(before),
            labelAfter=landed,
        )
    print(
        json.dumps(
            {
                "action": args.action,
                "labelBefore": armed_label(before),
                "labelAfter": landed,
                "noop": not moved,
                "labels": after["labels"],
                "knob": after["knob"],
            }
        )
    )


def cmd_save(args: argparse.Namespace) -> None:
    """Save a modified chord, but only when the builder holds what was intended.

    The Launcher renders the label from what it believes it stored, and that can
    disagree with what the device sends. So a save is gated on the builder's own
    state, and the label is never treated as proof of behaviour.
    """
    require_device_panel(read_state())
    state = read_state()
    if len(state["armedButtons"]) + len(state["armedKnob"]) != 1:
        fail("NOTHING_ARMED", "Exactly one target must be armed before a save.")
    got_key = (state["key"] or "").strip()
    if got_key != args.expect_key:
        fail(
            "KEY_MISMATCH",
            "The builder does not hold the expected key. Nothing was saved.",
            expected=args.expect_key,
            got=got_key,
        )
    wanted_mods = sorted(m.strip() for m in args.expect_mods.split(",") if m.strip())
    if sorted(state["mods"]) != wanted_mods:
        fail(
            "MOD_MISMATCH",
            "The builder does not hold the expected modifiers. Nothing was saved.",
            expected=wanted_mods,
            got=state["mods"],
        )
    click('div.card-footer > div.footer-btn:has-text("Save")')
    print(json.dumps({"saved": True, "key": got_key, "mods": state["mods"]}))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Drive the Keychron Launcher for a Nape Pro.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="print the connection, route, labels, dial and armed target")
    sub.add_parser("connect", help="click the device card when the connect screen shows")
    sub.add_parser("disarm", help="reload, reconnect, and prove nothing is armed")

    read = sub.add_parser("read", help="print the labels for the current or a named layer")
    read.add_argument("--layer", type=int, default=None)

    layer = sub.add_parser("layer", help="select an editor layer, 0 to 7")
    layer.add_argument("layer", type=int)

    tab = sub.add_parser("tab", help="select a keymap tab by its exact name")
    tab.add_argument("name")

    select = sub.add_parser("select", help="arm one button or knob direction")
    select.add_argument("--button", type=int, default=None, help="0 to 5, in the order 03 04 01 02 m1 m2")
    select.add_argument("--knob", type=int, default=None, help="0 counter-clockwise, 1 clockwise")

    assign = sub.add_parser("assign", help="click one action item on the armed target")
    assign.add_argument("action")

    save = sub.add_parser("save", help="save a modified chord behind a builder check")
    save.add_argument("--expect-key", required=True)
    save.add_argument("--expect-mods", default="", help="comma separated, for example Control,Shift")

    return parser


COMMANDS = {
    "status": cmd_status,
    "connect": cmd_connect,
    "disarm": cmd_disarm,
    "read": cmd_read,
    "layer": cmd_layer,
    "tab": cmd_tab,
    "select": cmd_select,
    "assign": cmd_assign,
    "save": cmd_save,
}


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "select" and (args.button is None) == (args.knob is None):
        fail("BAD_SELECT", "Pass exactly one of --button or --knob.")
    try:
        COMMANDS[args.command](args)
    except LauncherError as exc:
        fail("CLI_FAILED", str(exc))


if __name__ == "__main__":
    main()
