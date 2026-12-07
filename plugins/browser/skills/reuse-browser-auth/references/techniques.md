# Techniques: cookie-carry vs drive-the-real-profile

## Technique A — carry cookies from an external profile into Playwright

Use when the target site authenticates by cookies alone and you don't need the
originating browser's device identity.

### Read Firefox cookies

Firefox stores cookies in `cookies.sqlite` inside the profile dir (snap Firefox:
`~/snap/firefox/common/.mozilla/firefox/<profile>.default/cookies.sqlite`).
Read it with Node's built-in `node:sqlite` (no native deps; in ESM resolve it
via `createRequire` since ESM ignores `NODE_PATH`):

```js
import { DatabaseSync } from 'node:sqlite';
const db = new DatabaseSync(cookiesPath, { readOnly: true });
const rows = db.prepare(
  'SELECT host, name, value, path, expiry, isSecure, isHttpOnly FROM moz_cookies'
).all();
db.close();
```

**`expiry` is in milliseconds.** Playwright wants seconds, so
`expires: Math.floor(expiry / 1000)`. Forget this and cookies get absurd
far-future expiry and some are silently dropped. Filter to the hosts you need
(`google.com`, `googleusercontent.com`, `gstatic.com` for Google) and skip
`expiry <= 0` (session cookies).

Map to Playwright's cookie shape:

```js
const cookies = rows
  .filter(c => c.host.includes('google.com') && c.expiry > 0)
  .map(c => ({
    name: c.name, value: c.value,
    domain: c.host.startsWith('.') ? c.host.slice(1) : c.host,
    path: c.path || '/', secure: !!c.isSecure, httpOnly: !!c.isHttpOnly,
    sameSite: 'Lax', expires: Math.floor(c.expiry / 1000),
  }));
await context.addCookies(cookies);
```

Reading `cookies.sqlite` while Firefox is running is fine in `readOnly` mode
(SQLite allows concurrent readers); you don't need to close the browser.

### Why this loses device trust

The cookies prove *which account* (Google still shows the account chooser), but
the fresh browser is an unrecognized device. For low-risk pages that's enough;
for OAuth consent Google demands a password step-up. Cookie-carry is right for
read-only scraping of cookie-authenticated sites, wrong for Google OAuth
re-consent — there, use Technique B.

## Technique B — drive the real profile natively (works for Google)

Launch the real browser binary yourself and drive it through its debugging
protocol, using the real trusted profile. For Firefox that's geckodriver; for
Chrome that's a self-launched `--remote-debugging-port` instance with
`--enable-automation` omitted, driven over CDP. The rest of this section is the
Firefox + geckodriver path (proven for Google).

### Use the real Firefox ELF, not the wrapper

On Ubuntu, `firefox` is a shell script that execs the snap. geckodriver rejects
it with "binary is not a Firefox executable" — it wants an ELF. Use the snap's
real binary:

```
/snap/firefox/current/usr/lib/firefox/firefox
```

That ELF has no rpath, so set `LD_LIBRARY_PATH` to its directory or it can't
find `libxul.so` and friends. Set it in the harness env so geckodriver (and the
Firefox it spawns) inherit it:

```js
process.env.LD_LIBRARY_PATH =
  '/snap/firefox/current/usr/lib/firefox:' + (process.env.LD_LIBRARY_PATH || '');
```

A `Sandbox: CanCreateUserNamespace() EPERM` line on stderr is harmless — the
content sandbox just fell back to no-sandbox.

### Use a copy of the trusted profile

Don't point automation at the live profile — a second instance on it risks
corruption and fights the user's running Firefox. Copy it, dropping the heavy
caches and the lock files:

```bash
cp -a ~/snap/firefox/common/.mozilla/firefox/<profile>.default ~/ff_trusted_profile
rm -rf ~/ff_trusted_profile/{cache2,startupCache,safebrowsing}
rm -f ~/ff_trusted_profile/{lock,.parentlock}
```

Pass `-profile <copy>` as a Firefox arg; geckodriver honors it in-place (do not
use `moz:firefoxOptions.profile`, which copies to a snap-inaccessible `/tmp`).
See [google-oauth.md](google-oauth.md) for the profile-refresh caveat — the copy
is a snapshot and needs refreshing from the live profile to stay logged in.

### Run under a virtual display

Real Firefox wants an X display even when driven headlessly:

```bash
xvfb-run -a -s "-screen 0 1280x1024x24" node recover.mjs
```

### geckodriver + selenium-webdriver skeleton

```js
const { Builder, By } = require('selenium-webdriver');
const firefox = require('selenium-webdriver/firefox');
const options = new firefox.Options();
options.setBinary('/snap/firefox/current/usr/lib/firefox/firefox');
options.addArguments('-profile', process.env.HOME + '/ff_trusted_profile',
                     '-no-remote', '--width=1280', '--height=1024');
const driver = await new Builder().forBrowser('firefox')
  .setFirefoxOptions(options).build();
```

geckodriver is found via `$PATH` (snap puts it at `/snap/bin/geckodriver`).
selenium-webdriver clicks are trusted enough for Google's consent buttons — no
need for coordinate-based clicking.

### Chrome equivalent (CDP)

For completeness: spawn the Chrome binary yourself with
`--remote-debugging-port=9222`, `--user-data-dir=<profile>`,
`--disable-blink-features=AutomationControlled`, and **no** `--enable-automation`,
then `chromium.connectOverCDP('http://127.0.0.1:9222')`. This clears the wall
(`navigator.webdriver=false`) but a fresh Chrome profile still hits the password
challenge, so it only fully works if the Chrome profile is already a trusted,
logged-in device.