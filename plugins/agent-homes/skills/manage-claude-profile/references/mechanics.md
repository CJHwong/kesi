# Mechanics behind the profile scripts

Everything here was read out of a shipped Claude Code binary or confirmed with a
live run. Where a claim is unverified, it says so. Re-check anything that stops
matching observed behavior, because these are implementation details rather than
a published interface.

## Contents

- [How Claude Code picks a credential](#how-claude-code-picks-a-credential)
- [The Keychain entry per config directory](#the-keychain-entry-per-config-directory)
- [The OAuth refresh call](#the-oauth-refresh-call)
- [Why apiKeyHelper is not an option](#why-apikeyhelper-is-not-an-option)
- [Why a hook cannot renew a session](#why-a-hook-cannot-renew-a-session)

## How Claude Code picks a credential

A profile can authenticate two ways.

1. **A static bearer token**, from `env.ANTHROPIC_AUTH_TOKEN` in `settings.json`.
   Read once at process start. It works immediately and expires silently.
2. **Its own stored credential**, which the CLI refreshes on a schedule through
   an internal `checkAndRefreshOAuthTokenIfNeeded` path.

The sync script writes option 1, because option 2 requires either a real login or
`--install-keychain`. Option 2 never expires from the user's point of view, which
is why it is worth the extra coordination when a profile has to last. Option 1
asks nothing of the account owner, which is why it stays the default. SKILL.md
carries the full ordering.

## The Keychain entry per config directory

The service name is derived from the config directory path:

```js
n = CLAUDE_CONFIG_DIR.normalize("NFC")
suffix = isDefaultDir ? "" : "-" + sha256(n).hex.slice(0, 8)
service = "Claude Code" + OAUTH_FILE_SUFFIX + "-credentials" + suffix
```

`OAUTH_FILE_SUFFIX` is empty in production. So a non-default config directory
gets `Claude Code-credentials-<8 hex>`, and the default one gets the bare name.

This is why every profile that has been logged into leaves its own Keychain
entry, and why a machine used with many profiles accumulates many entries. It
also means a logged-in profile is self-sufficient: Claude Code owns and renews
that entry with no help from these scripts.

`claude-profile-refresh --check` prints the entry name a given folder maps to.

The formula is read directly from the binary. Matching existing entries back to
the directories that produced them was not possible, since the hash is one way,
so the formula itself is verified only as code and not against a fresh login.

## The OAuth refresh call

```
POST https://platform.claude.com/v1/oauth/token
Content-Type: application/json

{
  "grant_type": "refresh_token",
  "refresh_token": "<the profile's refreshToken>",
  "client_id": "9d1c250a-e61b-44d9-88ed-5944d1962f5e",
  "scope": "user:inference user:profile"
}
```

Verified live with a deliberately invalid token, which returns
`{"error": "invalid_grant", "error_description": "Refresh token not found or invalid"}`.
That response proves the endpoint, the client id, and the body shape are right,
without spending a real credential.

Watch out for a second client id in the binary, `22422756-60c9-4084-8eb7-27705fd5cf9a`.
That one belongs to the local development config block and is rejected in
production with `Client with id ... not found`. Read the surrounding config
object before trusting any constant pulled out of the bundle.

### Rotation

The CLI destructures the response as `{access_token, refresh_token = e, expires_in}`,
where `e` is the token it sent, so it tolerates a response that omits
`refresh_token`.

**In practice the server does rotate.** Two live refreshes against a real
subscription credential each returned a new refresh token, and each returned a
fresh access token with an 8h life. Treat rotation as the normal case.

The consequence is that a refresh performed outside Claude Code kills every
other copy of that credential at that instant. If the same refresh token also
lives in the Keychain, that account is logged out the next time the CLI tries
its stale copy. This was observed directly, and repairing it means writing the
rotated credential back with:

```
security add-generic-password -U -s "<service>" -a "<account>" -w "<json>"
```

`claude-profile-refresh` finds the overlapping entry, refuses by default, and
performs exactly that write-back when `--allow-keychain-overlap` is passed. It
reads the entry back afterwards rather than assuming the write took.

### The refresh-token ceiling is fixed at login

`refreshTokenExpiresAt` is set when the account logs in and **a refresh does not
push it out**. Measured directly: a credential read 668.3h before any refresh,
was refreshed twice, and then read 667.6h. That tracks ordinary decay. Had the
window rolled forward it would have read about 671.7h, and the absolute date
stayed put at the same minute throughout.

So refreshing mints access tokens indefinitely *within* a fixed window of roughly
28 days from the login, and cannot extend past it. After that the profile needs a
real login.

An expired refresh token returns `{"error": "invalid_grant", "error_description":
"Refresh token expired"}`, distinct from the `not found or invalid` you get for a
malformed one. That was observed on a profile idle for 91 days.

### What this means for a carried profile

Three separate ceilings apply, and the shortest one usually decides:

| Ceiling | Typical length | Set by |
|---|---|---|
| Access token, never refreshed | up to 8h | when the token was minted |
| Refresh-token hard expiry | ~28 days, fixed | when the **owner** logged in |
| The owner's own CLI refreshing | hours | their normal usage |

The third dominates in practice. The owner's Claude Code refreshes whenever their
access token ages out, and that rotation invalidates the carried copy. An owner
who keeps working kills the handed-over token the same day. The 28-day figure
only holds if they stop using that credential entirely, and it counts from their
login rather than from the handover.

## Why apiKeyHelper is not an option

`apiKeyHelper` looks like the right mechanism. Claude Code caches its output for
a TTL and re-invokes it, which would renew a token mid-session, and there is a
`CLAUDE_CODE_API_KEY_HELPER_TTL_MS` env var to tune it.

It does not work with an OAuth token. Tested with one config directory, one
credential, and only the auth mechanism changed:

| `settings.json` | Result |
|---|---|
| `env.ANTHROPIC_AUTH_TOKEN` with the token | Prompt answered normally |
| `apiKeyHelper` printing the same token | Hangs, no output, even with `--debug` |

The likely cause is that the helper's output is treated as an API key rather
than a bearer token, but that part is inference. The behavior is not.

If a profile setup script appears to "delete the refresh mechanism" by removing
`apiKeyHelper` and an accompanying helper script, that is probably a deliberate
workaround for this, not an oversight.

## Why a hook cannot renew a session

Hooks run inside an already-started process. `ANTHROPIC_AUTH_TOKEN` is read from
`settings.json` at startup, so rewriting the file changes what the next session
gets and does nothing for the current one. Since `apiKeyHelper` is unavailable,
nothing consults the credential again mid-session.

The practical consequence: renew at launch, and accept that a session running
longer than the token's life will need a restart.
