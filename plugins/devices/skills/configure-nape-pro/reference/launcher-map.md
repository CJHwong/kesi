# Launcher map

Every value here was read from the live page or the device JSON. Where a value
came from a real write, the note says so.

## Routes

The app is a hash router. All eight keymap tabs share one route, so the route
names the page and the selected tab is separate state.

| Page | Route |
|---|---|
| Customize | `#/trackball/key` |
| DPI Settings | `#/trackball/dpi` |
| Advanced Mode | `#/trackball/advance` |
| Macro | `#/trackball/macro` |
| Firmware Update | `#/trackball/firmware/kld` |
| Settings | `#/setting` |

`#/trackball/keymap` also renders Customize. `key` is the canonical form.

Setting a route works by assigning `location.hash`. The app picks it up without
a reload. A reload keeps the current route, so land on Customize before a reload
when the next step needs the device panel.

## The device panel

| What | Selector |
|---|---|
| Button target | `div.label`, six of them |
| Dial target | `div.label-btn`, two of them |
| Armed target | the `active` class on either of the above |
| Layer rail | `li`, see the indices below |
| Layer name input | `input.layer-name-input`, values `0` to `7` |
| Connect card | `div.paired-device-card` |
| Connect card label | `span.device-name` |

Button label order is `03 04 01 02 m1 m2` at indices 0 to 5. Dial label order is
`knob-ccw knob-cw` at indices 0 to 1. Both orders hold at every angle, which is
what makes index addressing safe.

Layer rail `li` indices:

| Index | Meaning |
|---|---|
| 0 | the `Layer` header |
| 1 to 8 | layers 0 to 7 |
| 9 to 16 | angles 0, 45, 90, 135, 180, 225, 270, 315 degrees |

So layer N is `li >> nth=N+1` and the angle at position A is `li >> nth=A+9`.

## Connect state

The connect screen carries the text `Please select the device you want to
connect`. The device panel is live when six `div.label` elements exist. Those two
tests are the reliable state check, because the route alone does not tell you
whether the device is attached.

Clicking `div.paired-device-card` reconnects. The HID permission persists, so no
native chooser appears. This was verified after a reload.

## Tabs

`[role=tab]`, eight of them, in this order: Basic, Angle Snap, Combination Key,
Tap / Hold, Press Simultaneously, Layer, Macro, Trackball. The selected tab
carries `aria-selected="true"`.

## The Combination Key builder

| What | Selector | Note |
|---|---|---|
| Modifier chips | `div.key-btns > div` | 0 Control, 1 Shift, 2 Alt/Option, 3 Win/Command |
| Armed chip | the `active` class | |
| Captured key | `div.key-input` | a `div`, so read `textContent`, not `value` |
| Save | `div.card-footer > div.footer-btn` | find the one whose text is `Save` |

The chips read `active` when armed. The key field is a `div` with no child
elements, and it holds the capture as text.

## Which tab holds which action

This matters, because the same physical binding is set from a different tab
depending on what you want, and a missing item is a tab mistake more often than
a missing capability.

| Binding | Tab |
|---|---|
| Mouse actions, plain keys, media keys | Basic |
| `8-Way Angle Snap`, and each single angle `0°` to `315°` | Angle Snap |
| Modified chords, built from a chip plus a key | Combination Key |
| `MO`, `TG`, `TO` for each of the eight layers | Layer |
| Play a macro slot | Macro |
| Swipe and trackball settings | Trackball |

The Angle Snap tab offers a fixed angle per direction. That is a separate
capability from the cycling `8-Way Angle Snap`.

## AI panel

`div.ai-model-select`, `button.ai-model-pill`, `span.ai-model-pill__name`. The
values seen were `Flash` and `Deep Thinking`. Leave it alone: it sends content
outward.

## Command line

`playwright-cli` drives the page. The flags that matter:

| Flag | Effect |
|---|---|
| `-s=<session>` | pick the browser session. This setup uses `chrome` |
| `--raw` | print only the result value, with no status wrapper |
| `--json` | print the whole response as JSON |

Two behaviours to know:

1. `eval` wraps the input as `() => (expr)`. A statement body is a syntax error.
   Send a single IIFE that returns a value.
2. `list` shows whether the session exists. `attach` takes a browser name, and
   `--cdp` takes an endpoint URL as a separate flag.

The session this skill drives is attached to a Chrome that permits remote
debugging, on loopback port 9222. That Chrome does not serve the `/json/version`
HTTP endpoint, so the websocket URL cannot be read from it. Treat the session as
a prerequisite the user sets up once, and check for it with `list` rather than
trying to create it.
