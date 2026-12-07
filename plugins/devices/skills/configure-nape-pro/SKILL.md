---
name: configure-nape-pro
description: "Inspect or remap a Keychron Nape Pro trackball in the Keychron Launcher."
---

# Nape Pro, driven through the Keychron Launcher

The Nape Pro is a Keychron trackball with no desktop configurator. Everything is
set in a browser page at `launcher.keychron.com`, over WebHID. This skill drives
that page with `playwright-cli` and records what is actually proven about the
device.

## The two rules that matter most

**Reload before you explore.** The Launcher keeps one selected target and that
selection survives tab switches. Any click on an action item assigns to whatever
was last selected, so a click that looks harmless can write to the wrong control.
This is not hypothetical: a click on `M0` in the Macro tab once landed on the
device dial and replaced a working binding. Reloading the page clears the
selection. Reload first, then read, and only click with a target deliberately
selected.

**Never treat a label as proof of behaviour.** The Launcher renders each label
from what it believes it stored. That label can disagree with what the device
sends. A real case: the dial label read `G(KC_GRV)`, a correct Command plus grave
chord, and the device sent only the grave key. The page looked right the whole
time. A green label is a gate, not evidence. Either confirm the behaviour on the
device, or say plainly that it is unconfirmed.

## Reaching the Launcher

The page only talks to the device from a Chrome instance that allows remote
debugging. That Chrome is a prerequisite the user sets up once. Check for the
session before you assume it is missing:

```bash
playwright-cli list          # this setup uses a session named chrome
```

Then confirm the page and the device:

```bash
playwright-cli -s=chrome eval 'document.querySelectorAll("div.label").length' --raw
```

Six means the device panel is live. Zero means you are on another page, or the
device is not attached. Those two cases look identical in the label count, so
test the connect screen by its text instead: the string `Please select the
device you want to connect`. The route does not tell you which case you are in,
because every keymap tab shares one route.

**Reconnect by clicking `div.paired-device-card`.** The HID permission persists,
so no native chooser appears. This was verified after a reload.

The driver does both checks for you. `launcher.py status` reports the route, the
connect state, the labels, the dial, and what is armed.

**After a page reload the device disconnects.** The device keeps its settings;
only the session drops.

**Prefer the device's own physical press to select a target.** A press on the
device sets the selection from hardware, and it always works. Clicking a label
works too, but it needs the Chrome window focused, and a click on an already
selected label toggles the selection off. That toggle was hit by accident during
this skill's own verification, and the guard in `select` caught it. If clicks
seem to do nothing, bring the window to the front once, then work. Do not
repeatedly steal the user's window focus; ask first if it is disruptive.

## The device, verified

| Element | Detail |
|---|---|
| Buttons | Six: `01`, `02`, `03`, `04`, `m1`, `m2` |
| Dial | Two directions, `knob-ccw` and `knob-cw` |
| Layers | Eight, numbered 0 to 7 |
| Angles | Eight, 0 to 315 in 45 degree steps, stored **per layer** |
| Factory map | `01` Back, `02` Cycle DPI, `03` Scroll, `04` 8-Way Angle Snap, `m1` Left Click, `m2` Right Click |
| Label order | The six button labels are always `03 04 01 02 m1 m2`, at every angle |

The label order is stable, which makes index addressing safe. In the page,
`div.label` index 0 to 5 maps to `03 04 01 02 m1 m2`, and `div.label-btn` index 0
to 1 maps to `knob-ccw knob-cw`.

Two consequences worth stating to the user, because both surprise people:

- **M1 and M2 are left and right click.** They are the click buttons, not spare
  buttons. Never spend them on a layer key without saying what it costs.
- **The keymap is per layer, not per angle.** Rotating the device does not give a
  second mapping. The angle changes the drawing and, per the owner's own test,
  does not steer the cursor.
- **A direction can be bound to one fixed angle.** The Angle Snap tab offers
  `8-Way Angle Snap` plus each single angle from `0°` to `315°`, so a direction
  can snap to a chosen angle instead of cycling.

## Driving it

Use `scripts/launcher.py`. It encodes the loop and refuses unsafe writes. Every
command prints one line of JSON, and every refusal prints an XML block and exits
non-zero.

```bash
uv run scripts/launcher.py status                  # route, connect state, labels, dial, armed
uv run scripts/launcher.py disarm                  # go to Customize, reload, reconnect, prove disarmed
uv run scripts/launcher.py read --layer 7          # labels for a layer, after a reload
uv run scripts/launcher.py layer 7                 # move the editor to a layer
uv run scripts/launcher.py tab "Angle Snap"        # select a keymap tab by exact name
uv run scripts/launcher.py select --button 1       # index 1 is button 04
uv run scripts/launcher.py select --knob 0         # 0 counter-clockwise, 1 clockwise
uv run scripts/launcher.py assign "Middle Click"   # click one action item
uv run scripts/launcher.py save --expect-key Tab --expect-mods Control
```

The loop, in words:

1. `disarm`, so nothing is armed while you look around.
2. `layer` and `tab` to reach the right context.
3. `select`, which verifies the armed target is the one you asked for. It fails
   loudly when the click did not take, rather than assigning to the previous
   target.
4. `assign`, which refuses to run when nothing is armed, then proves the armed
   target received the action.
5. `save` when the tab needs it, gated on the builder holding the expected key
   and modifiers.
6. `disarm`, then `read`, to prove persistence. Persistence is the only proof the
   write reached the device.

**Assignments act on the tab you are on.** A name that exists on another tab
reports as not found, which reads like a missing capability but is a tab mistake.
`8-Way Angle Snap` and each single angle live on the Angle Snap tab, not Basic.
The per-tab map is in `reference/launcher-map.md`.

## Commit semantics, by tab

| Tab | How it commits | Basis |
|---|---|---|
| Basic | Immediately on click | Verified by a real write, a reload, and a restore |
| Angle Snap | Immediately on click | Verified by a real write and a reload |
| Layer | Immediately on click | Verified by reload |
| Combination Key | Needs `Save` | Verified by reload |
| Trackball | Needs `Save` | Save control present, flow not completed |
| Tap / Hold | Has `Confirm` | Control present, flow never completed |
| Press Simultaneously | Has `Confirm` | Control present, a slot is created before any confirm |
| Macro | Per slot | The Macro page has its own slots, none completed |
| DPI Settings | Needs `Confirm`, and **auto-confirms after 15 seconds idle** | Verified from the page text |
| Advanced Mode | Toggles apply at once, the sleep timeout needs `Confirm` | Verified by reload for the toggles |
| Firmware | Explicit update button | Not exercised |

Never leave an edit half-finished. On the DPI page a half-finished edit commits
itself. That is the single most dangerous behaviour on the site.

## Hazards, in the order they bite

1. **The armed selection.** Covered above. It caused two wrong writes in one
   session, both on a device with no undo.
2. **No export and no import.** There is no backup to fall back on. Read the
   current state into a file before changing much, and treat that file as the
   only rollback.
3. **The 15 second auto-confirm** on the DPI page.
4. **Reset scope is not established.** A per-layer reset appears to have cleared
   two layers at once. Treat Reset as destructive to more than it says.
5. **The dial's handling of modifiers is unresolved.** Do not promise dial work
   that depends on a modified chord.
6. **Some catalogue entries are dead.** The action list is shared across Keychron
   devices, so presence proves nothing. `Clicky` and `Music` are QMK audio
   features and this device has no speaker.

## What is verified, and what is not

**Verified by a real run on hardware:** six buttons and both dial directions
addressable; the layer mechanism, by the owner holding a layer key and getting a
different action; modified chords on buttons, proven by Cmd+Tab working; `MO`,
`TG` and `TO` accepted on the Layer tab; per-layer angle storage; the angle not
steering the cursor; a full write cycle on the Basic tab, proven by writing a
change, reloading to see it persist, and restoring the original; the reconnect
click; the `active` selection marker; the Combination Key builder's chips, key
field and Save control.

**Not verified, so do not build on it:**

| Capability | Status |
|---|---|
| Macros | 16 slots exist as draggable items. No authoring flow has been found. Whether a macro can be created at all is unknown |
| Ball gestures | 32 slots exist, 4 directions across 8 layers. None has ever been bound or seen to fire |
| Simultaneous-press chords | 30 slots. A slot can be created, none has been completed |
| Left-click lock | The action exists and firmware V1.3.0 added it. Never tested |
| Trackball tab swipe bindings | The builder exists, never completed |
| Tap / Hold bindings | The builder exists, never completed |
| Reset scope | Unknown, and it has already destroyed work |
| Profiles | Five exist in browser storage. No UI was found for them |
| The dial with modifiers | Unresolved and contradictory: the label claims a chord, the owner reports only the base key arrives |
| The Launcher's AI panel | Present as an input and a chat window. Untouched on purpose, because it sends content outward |

When a user asks for something in the unverified table, say so before building.
The honest phrasing is that the configuration page offers the slot and nobody has
watched it work.

## Files

- `scripts/launcher.py`: the driver. Read it before trusting a flag.
- `reference/launcher-map.md`: selectors, tab indices, and the page's structure.
