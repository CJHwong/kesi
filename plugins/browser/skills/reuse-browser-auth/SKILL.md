---
name: reuse-browser-auth
description: "Reuse authenticated browser sessions for headless automation and Google OAuth re-consent."
---

# Browser Auth Reuse

Reuse a real browser's logged-in session in headless automation, and automate
Google OAuth re-consent without a human in the loop.

## When to use

- You need a headless browser to act as an already-logged-in user, and you have
  access to that user's real browser profile.
- You're automating an OAuth installed-app flow that normally needs a human to
  click "Allow" in a browser (e.g. `gws auth login`, Google Drive/Gmail/
  Calendar consent).
- You've hit Google's "This browser or app may not be secure" wall
  (`signin/rejected`) with Playwright/Puppeteer.
- Google is demanding a password (`signin/challenge/pwd`) mid-flow even though
  the session cookies are valid.

## The core decision: carry cookies, or drive the real profile?

Two techniques, and the choice matters most for Google:

**Cookie-carry** — read session cookies out of the real browser profile and
inject them into a fresh Playwright/Puppeteer context. Cheap, isolated, no real
browser needed. Works for sites that authenticate by cookies alone. **Fails for
Google at the OAuth consent step**: the fresh profile is an untrusted device, so
Google either rejects the browser outright (the wall, with Playwright's Juggler
engine) or demands a password.

**Drive the real profile natively** — launch the real browser binary yourself
and drive it via its debugging protocol (geckodriver for Firefox, CDP for
Chrome) using the *actual trusted profile*, not a fresh one. **This is what
works for Google**: the trusted profile is a known device (no password) and a
real browser binary passes the "browser not secure" wall.

Full code for both is in [references/techniques.md](references/techniques.md).
For Google OAuth specifically, read [references/google-oauth.md](references/google-oauth.md)
— it has the wall/device-trust explanation, the `login_hint` trick, the
consent-flow click sequence, the selector gotchas, and the profile-refresh
caveat.

## Key gotchas (so you don't relearn them the hard way)

- **The wall is about the automation protocol, not `navigator.webdriver`.**
  Playwright's Juggler Firefox and Playwright/Puppeteer Chromium trip
  `signin/rejected` even with stealth. Real Firefox driven by geckodriver
  (`navigator.webdriver=true`) passes it. A self-launched Chrome with
  `--enable-automation` removed, driven over CDP, also passes it.
- **Device trust is not in the cookies.** Injecting a trusted profile's cookies
  into a fresh browser does not reproduce device trust — Google still treats it
  as a new device and demands a password. You need the real profile used
  natively by a real browser.
- **Firefox `cookies.sqlite` `expiry` is in milliseconds**, not seconds. Divide
  by 1000 for Playwright's `addCookies`.
- **Google nests button text in spans**, so XPath `contains(text(),'繼續')`
  misses it. Use `contains(.,'繼續')`, or locate by tag/role then filter by
  `getText()`/`innerText`.

For the generic Playwright storage primitives (save/load storage state, named
sessions), see the `playwright-cli` skill's `references/storage-state.md` and
`references/session-management.md`.
