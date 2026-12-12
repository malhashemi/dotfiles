# Local AI setup

`ai-setup` provisions the shared Claude/Codex/Grok preferences, hook venv,
CLIProxyAPI, T3 installation, service units and Tailscale access. `--install`
retains those responsibilities; `--update-plan` previews explicit tool upgrades
and `--update-t3-plan` the T3 one. No upgrade is needed for this migration.

Claude uses one local CLIProxyAPI pool. T3 uses built-in `claudeAgent`, binary
`claude`, blank `homePath`, empty provider environment, native model discovery,
and Opus 5.5 at high effort. Terminal Claude shares this pool through the
private `env` in normal `~/.claude/settings.json`. Hooks, skills, MCP, project
trust, and transcripts remain in their normal homes. The retired alternate
home is left on disk; no history database is rewritten.

The active scheduler picks the usable account whose weekly quota resets soonest
for each request. Personal, Work and Backup share credential priority 100.
When the scheduler lacks fresh quota data, CLIProxyAPI uses its built-in
fill-first policy with session affinity (720h, including subagents).
Cooldowns persist. Bare model IDs use the pool. Optional prefixes provide
diagnostic routes. T3 load balancing is off. Native Codex/Grok and OpenCode
OpenAI remain independent. [Upstream quota-reset-router](https://github.com/WebDevCaptain/quota-reset-router)

`install-quota-router` installs the checksum-verified v0.2.1 library into
`~/.config/cli-proxy-api/plugins/`. The configuration uses an absolute
`plugins.dir` so systemd and Homebrew load the same library layout.
Setup verifies the installed library before enabling it. To check the running
plugin, use an authenticated loopback GET to
`/v0/management/plugins/quota-reset-router/status`. A PATCH to
`/v0/management/plugins/quota-reset-router/enabled` with `{"enabled":false}`
disables it live.

## Targeted rollout

Deploy source-managed inputs and binaries with scripts excluded. Existing
machines' run-once setup also refuses automatic installation and prints the
migration command. Do not use `--install` to migrate an existing machine.

1. Review `ai-setup --pool-diff` (read-only; secrets are never printed).
2. Arrange a brief proxy maintenance window. The operator must stop its managed
   supervisor and exclude concurrent starts, raw OAuth writers and refreshers.
   The helper never stops/restarts anything. T3 may remain open during this phase.
3. If duplicate tokens differ, explicitly choose the canonical credential after
   checking identity; never infer freshness from file modification times:
   `cpapi --proxy-stopped reconcile work claude-account-b.json` (use the actual
   registered canonical filename). Other same-identity credentials move to private
   `archive/`, outside watched `auth/`, with inventory quarantine records. A private
   reconciliation journal rolls forward after interruptions; rerun the account
   command before starting the proxy. No token is copied over the canonical file.
4. While the proxy remains stopped, run
   `ai-setup --proxy-stopped --apply-pool-accounts`. Metadata reads the latest
   on-disk credential and atomically merges priority/disabled only, and sets
   personal, work and backup to the shared priority 100. Upstream v8.0.20
   live fields/status PATCH snapshots can overwrite refreshed tokens; they are not
   used. Process/endpoint checks detect mistakes; they cannot exclude a concurrent
   start. Operator-controlled maintenance is the safety boundary.
5. Run `ai-setup --apply-pool-config`. It requires verified account metadata,
   then runs `install-quota-router` and checks the library before writing
   anything. It preserves unrelated configuration and backs up replacements under
   `~/.local/share/ai-setup-backups`. It updates proxy/Claude configuration only;
   T3 may stay running. Resume the proxy using its existing supervisor separately;
   that restart loads the plugin.
6. For live T3, run `ai-setup --export-pool-t3-patch /PRIVATE/NEW-PATH.json`.
   The exclusive mode-0600 export contains `serverSettingsPatch` and
   `clientSettingsPatch`; model favorites/menu are also patched on the server
   which owns them in T3 0.1.1. The export is secret-bearing and must never be printed or logged.
   The rollout owner applies it through T3's authenticated supported settings
   APIs (server RPC `server.updateSettings`, payload `{patch: serverSettingsPatch}`),
   re-reading current settings before applying map replacements. The helper does
   not create an unauthenticated API or attempt authentication. Remove the private
   export after use. Alternatively, close T3 normally and run
   `ai-setup --apply-pool-t3-offline`; this fallback checks the server and desktop
   are closed before writing their files. Only this T3 file phase requires closure.
7. Verify native Claude, the local usage hub, and Fleet doctor without inference.
   Repeated account/config/offline-T3 phases are idempotent. The combined legacy
   `--proxy-stopped --apply-pool-changes` requires both proxy and T3 stopped.

These commands do not install packages, invoke inference, restart services or
rewrite histories. Private machine-local management keys stay loopback-only.
The config reader supports JSON-compatible YAML, including legacy top-level and
v8 nested `server`, `access`, and `oauth` fields. Arbitrary YAML is not supported;
convert it privately to equivalent JSON before using these helpers.

## Accounts

Generic policy, including the quota router block, lives in `bootstrap.json` and `models.json`. Mutable account
state lives in private `~/.config/cli-proxy-api/accounts.json`; auth files,
client key, management key and inventory are excluded from chezmoi. Setup seeds
personal/work/backup only when inventory is absent, all at priority 100. A new
Claude account from `cpapi add` also defaults to 100; other providers default to 0. Backup is pending and
optional until login. Removed records are tombstones and never re-seeded.

```
cpapi list
cpapi --proxy-stopped login personal -no-browser
cpapi --proxy-stopped login work -no-browser
cpapi login backup -no-browser
cpapi add second-openai codex --priority 50
cpapi login second-openai
cpapi add second-grok xai --priority 25
cpapi login second-grok
cpapi --proxy-stopped priority second-openai 60
cpapi --proxy-stopped disable backup
cpapi --proxy-stopped enable backup
cpapi --proxy-stopped remove backup
```

Providers `openai` and `grok` alias `codex` and `xai`; legacy `claude-a/b`
alias personal/work. OAuth runs in an isolated auth directory, validates stable
identity and tokens, rejects duplicate identities, and keeps the registered
filename on refresh. Login never edits T3. Remove disables and archives the
inventory record without deleting tokens. Use `cpapi --proxy-stopped restore NAME` to reactivate retained credentials,
or re-add the same removed name and login again. Removed/quarantined identities
are not active collisions; another active account's identity is protected.
Newly added accounts are optional pending login, then required on activation.
Adding a pending account and its first login can run while the proxy is up:
the staged credential is published exclusively and never replaces an existing
file. Changes to existing credentials, including relogin, require the
proxy-stopped maintenance boundary above. OAuth staging overrides both legacy
and v8 auth-dir fields.

OpenCode uses `claude/claude-opus-5-5#high` and bare wire model IDs. Its local
compatibility plugin keeps stripping unsupported thinking block_binding and
its beta header. Existing threads using old Claude logical provider IDs may
need manual model selection; no history rewrite is performed.

Other setup commands remain available: `--cli-diff`, `--apply-cli-changes`,
`--apply-claude-hooks`, `--t3-diff`, `--apply-t3-changes`, `--proxy-diff`,
`--apply-proxy-changes`, `--connections`, `--update-plan`, `--update-tools`,
`--update-t3-plan`, `--update-t3`.
T3 file preference merges require T3 closed; use the targeted pool action when
only migrating the pool. CLI preference merge installs the hook venv; the
pool action does not.

## Directory map

This directory contains installation and preference inputs. Applications do not
read it directly: `ai-setup` reads these files and merges selected values
into each application's own settings. There is no background synchronization.

| File | Purpose | Used when |
| --- | --- | --- |
| `models.json` | Shared model choices (including T3 Git-text, fallback and speech models), reasoning effort and Codex service tier | CLI and T3 preference merges |
| `cli-preferences.json` | Shared Claude, Codex and Grok preferences; `claudePlugins` shared marketplaces, plugins and exact replacements | CLI preference merge |
| `t3/preferences.json` | Shared server, desktop, browser and model-menu preferences; `server.favorites` are added when missing; `retiredClient` keys are removed | T3 preference merge |
| `t3/profiles.json` | Native provider definitions: `set` fields are owned, `seed` only creates a missing instance, `platforms` overlays per OS | T3 preference and pool merges |
| `t3/keybindings.json` | Intentional shortcut overrides (`bindings`, platform-specific modifiers) and `retired` ones this setup removes | T3 preference merge |
| `bootstrap.json` | Seed configuration for a new proxy and the quota-reset-router plugin block | Installation and pool config phase |
| `proxy-headers.json` | Explicit provider header overrides; `null` removes a managed header | Installation or proxy header merge |
| `machine.json` | This machine's role, hosts and remote-access choices, rendered from local chezmoi answers | Setup and connection commands |
| `deployment-targets.json` | Explicit file list for a targeted AI setup rollout | Deployment planning |

### Where the effective settings live

Paths below are relative to each machine's home directory.

| Application | Files it actually reads |
| --- | --- |
| Claude | `~/.claude/settings.json` and `~/.claude/CLAUDE.md` |
| Codex | `~/.codex/config.toml` |
| Grok | `~/.grok/config.toml` |
| T3 server: providers, models, title/Git-text generation and server behavior | `~/.t3/userdata/settings.json` |
| T3 desktop preferences | `~/.t3/userdata/client-settings.json` |
| T3 keyboard shortcuts | `~/.t3/userdata/keybindings.json` |
| T3 window and desktop connection settings | `~/.t3/userdata/desktop-settings.json`; window geometry stays local |
| CLIProxyAPI and its launchers | `~/.config/cli-proxy-api/`; see its [runtime guide](../cli-proxy-api/README.md) |

Edit the chezmoi source for portable changes, then deploy only the relevant input
files and helper. Preview with `ai-setup --cli-diff` or `--t3-diff`, then
use the corresponding `--apply-cli-changes` or `--apply-t3-changes`. Updating an
input file alone does not change an existing app's settings. Close T3 before
applying its preferences; start new CLI sessions to use updated defaults.
Direct changes inside an app stay local until deliberately captured in these
portable inputs. A later preference merge reapplies the selected shared keys.

The merges own only the fields named in these inputs. Provider instances keep
every field their profile does not own (for example `usageAccess`, display
names and custom models); favorites, model menus and keybindings the user adds
are never removed or reordered; keys such as `guestSharingEnabled` that no
input names are left as each machine has them. T3 keybindings list only
deliberate overrides, not the app's defaults; a missing shared shortcut goes
before any existing rule for the same key (T3 lets the last match win, so the
user's rules keep winning); `retired` removes only exact key/command/condition
matches this setup wrote earlier. `mcpGatewayEnabled` is
set only when the local chezmoi answer `ai.t3_mcp_gateway` is `true` or `false`.
CLI TOML values that already match are left exactly as written (an unchanged
file keeps its exact bytes); a changed line keeps its inline comment. Quoted
table headers and single-line inline tables are supported. A fresh `--install`
creates `~/.claude/settings.json` with the shared preferences.

`--cli-diff` also lists the ordered Claude plugin steps that
`--apply-cli-changes` and a fresh `--install` run at user scope: add a missing
marketplace and check it is registered from the expected source; install a
missing plugin and check it is registered at user scope (a project- or
local-scope install does not count); enable it; only then, for a `replace`
entry, uninstall exactly its `from` ID and remove its `enabledPlugins` entry.
Any failure stops there with the previous plugins still enabled. A managed
marketplace registered or declared with another source stops before anything
is installed (`STOP:` in the preview). Only the IDs in `claudePlugins.enabled`
are managed; every other plugin keeps its state.

The legacy `claude-mixed-setup` launcher no longer manages T3 settings: its
per-account provider profiles were retired with the pooled setup, so its T3
commands and its `--install` are refused before anything is installed or
written, with a message pointing to `ai-setup`.

The helper is `~/.local/bin/ai-setup`. The proxy directory holds live
connection settings and credentials, while private historical backups belong
under `~/.local/share/claude-archives/`, outside the public dotfiles repository.


## Installation inputs

`chezmoi init` asks once for:

- Machine role: `laptop`, `desktop`, or `headless`. The existing `is_headless`
  value supplies a migration default; the chosen role replaces hostname guesses.
- Whether to install the shared AI setup.
- Tailscale usage and whether to enable T3 remote access through Tailscale HTTPS.
- Optional Bitwarden import, SSH username, and any missing hostnames.

The public template is `.chezmoi.toml.tmpl`. Answers live in the machine's
`~/.config/chezmoi/chezmoi.toml`; the generated
`~/.config/ai-setup/machine.json` passes only required machine configuration
to the setup helper. Changes to these local values do not require editing the
public repository. To change a saved answer, use `chezmoi edit-config`, then
preview the affected targets. To ask again for a particular imported value,
remove that local key and rerun `chezmoi init`.

The SSH template uses the saved SSH username and omits aliases with blank hosts.
On an existing machine, review `chezmoi diff ~/.ssh/config` separately before
applying it; the AI-only target list leaves the current SSH configuration alone.

Disabling AI setup excludes its managed targets and skips its install hook.
It does not uninstall packages or delete an existing working setup.

## Bitwarden

Reuse the existing `dotfiles-secrets` item (or choose a different item name/ID).
Add the following **custom fields**, including on a Secure Note item:

| Field | Value |
| --- | --- |
| `T3_DEV_HUB_HOST` | Headless host's Tailscale FQDN or IPv4 address |
| `T3_ARCH_DESKTOP_HOST` | Arch desktop's Tailscale FQDN or IPv4 address |
| `T3_MAC_WORKSTATION_HOST` | Laptop's Tailscale FQDN or IPv4 address |
| `T3_SSH_USER` | SSH username shared by the machines |

A fully qualified Tailscale hostname is preferable for an HTTPS Remote link.
A bare IP or short hostname still works as an SSH target, but use the server's
advertised HTTPS hostname for phone/Remote link pairing.

The existing `secrets` command exports custom fields as environment variables.
The new init template can also read these four fields directly through chezmoi's
`bitwardenFields`. It never imports arbitrary fields or API tokens into template
data. Only these machine-details fields are accepted.

For a first direct vault import, install `bw` if necessary and log in/unlock it
in the same shell before `chezmoi init`. For example, in bash or zsh:

```sh
bw login                         # only if not already signed in
export BW_SESSION="$(bw unlock --raw)"
bw sync
chezmoi init
unset BW_SESSION
```

The init template does not install packages or unlock the vault itself. If `bw`
is missing or locked, it explains that and uses ordinary prompts instead. The
existing OS bootstrap installs `bw`, so this is not a requirement for completing
the rest of a fresh installation. An ambiguous item name or failed vault lookup
stops init; use the item's ID or choose manual prompts after resolving it.

Value precedence is: **saved local answer, supplied environment variable,
Bitwarden field, interactive prompt**. Saved values are not silently refreshed
from the vault. Later init runs with complete local answers do not access it.

Reusable API secrets for unrelated tools can continue using `secrets`. This
subscription setup requires no OpenAI/xAI API key. The setup helper reads its
local JSON explicitly; services and desktop launches do not depend on shell
startup files or an unlocked Bitwarden vault.

`private_` in a chezmoi source filename restricts target file permissions; it
does not encrypt the source or conceal it from Git. Never commit raw secrets,
OAuth files, pairing codes, generated connection catalogs, or application state.


## T3 service layout

Every machine runs T3 as a background service, independent of the desktop app:
`t3 service install` creates a systemd user unit (`t3code.service`, with linger)
on Linux and a launchd agent (`~/Library/LaunchAgents/com.t3tools.t3code.service.plist`)
on macOS. The service listens on loopback only: the helper creates
`~/.t3/service.env` with `T3CODE_HOST=127.0.0.1` (from T3 0.1.5 a service
otherwise listens on every private network, LAN included). An existing
`service.env` is left alone; a new one takes effect at the next
`t3 service restart`. An installed service is never reinstalled, upgraded or
restarted by `--install`; Linux only enables it, macOS bootstraps it with
`t3 service restart` when the agent is not loaded.

Only one T3 server can use a T3 home, so the service owns `~/.t3` and every
desktop app runs with `localEnvironmentEnabled: false` in
`desktop-settings.json`, connecting to its own machine's service like any other
environment: pair it once with `t3 pair --label "This desktop"` and open the
printed `t3code://pair` link on that desktop. An existing T3 server that is not
the service (the app's own server, or one another machine's app started over
SSH) must be stopped before the first install; threads and settings in
`~/.t3/userdata` carry over.

With `remote_access`, Tailscale Serve maps `https://HOST/` (port 443, path `/`)
to the service's loopback origin. `tailscale` is found on PATH, or at
Homebrew's `/opt/homebrew/bin/tailscale` on macOS. Other Serve handlers and
ports are left alone; an existing 443 `/` pointing elsewhere is refused. This
package never enables public Tailscale Funnel.

On Linux, protect the server from agents under memory pressure once (needs
sudo): `t3 service protect --yes`. It does not apply to macOS.

### Updates

T3 is never pinned: it releases almost daily, so installs and updates use npm's
`latest`. `ai-setup --update-t3` installs `t3@latest` into the setup-owned CLI
prefix `~/.local/share/t3-cli`, then runs `t3 update <that version> --yes`,
which restarts the service onto it (running turns on that machine are
interrupted), then on Linux `t3 service protect --yes` when `sudo -n` works
(otherwise it prints the command). The desktop app may stay open. A server
runtime is ~140 MB and can take several minutes to download. A T3 CLI
installed by something else is refused; update it with its own installer.

`--update-tools` updates the provider CLIs, the proxy and the desktop app
package (`t3code-bin` / `t3-code` cask; close the app first) and no longer
touches the T3 CLI or service, so an unrelated package failure (for example an
AUR checksum) cannot leave T3 half-updated.

## Remote environments and phone access

```sh
ai-setup --connections
```

This displays the saved hosts and SSH username, T3 Connect status, this
machine's environment links, and the exact next steps for anything missing.
`--install` prints the same T3 guidance. Neither signs in or links anything,
and both use passive signals only: the boot log, whether
`secrets/cloud-linked-user-id.bin` exists (never its value), the local
`/ready` of the `cloudflared` running under the T3 server, and a read-only
open of T3's state database for stored links. They never run
`t3 connect status` or `t3 environment list`: those mint a short-lived CLI
session, can restart the tunnel connector and can refresh stored peer labels.
Run them yourself when you want a live check.

- **Desktop apps**: add each machine in Settings -> Environments with a fresh
  pairing code from it: `t3 auth pairing create --label "Arch desktop" --ttl 5m`.
  SSH connections in the apps are backup routes. When a service does not
  answer, an app's SSH connection can start its own `t3 serve` on that host,
  which then holds the T3 home and keeps the service failing
  (`ServerAlreadyRunningError` in `~/.t3/userdata/logs/boot-service.log`); stop
  that process, then `t3 service restart`.
- **T3 Connect** (relay; one T3 account for all machines): sign in once per
  machine, approved by a human with a device code, then restart, since the
  server applies a link only at startup:
  `t3 connect link --headless && t3 service restart`. Live check (touches T3
  state, see above): `t3 connect status` ("Tunnel connected"). If the environment was linked to a
  different T3 account, the boot log shows `CloudLinkAccountMismatchError` and
  no tunnel comes up: `t3 connect unlink`, then link and restart again.
  `t3 connect link` refuses while the server is mid-migration; retry later.
- **Environment links** (agents on one machine work on another): on the target
  run `t3 auth pairing create --ttl 5m --label "<linker> environment link" --json`
  (field `credential`), then on the linker
  `t3 environment link --pairing-code <credential> --url <relay URL> --access full-access https://<target>.ts.net`.
  Flags must precede the positional URL, or it only prints help. The Tailscale
  URL is tried first, the relay URL second. To add an address to an existing
  link, `t3 environment unlink <environmentId>` first. Links last 30 days;
  live check (touches T3 state): `t3 environment list`.

Each connecting client gets its own authorization, listed by
`t3 auth session list --json`; relinking leaves the old session behind, so
revoke stale ones with `t3 auth session revoke <id>`. The installer never
revokes or recreates existing pairings.

The host inventory is portable; encrypted connection catalogs and authorizations
remain in each app's local storage. Copying those files between machines is not
part of setup.

## References

- [chezmoi init prompts](https://www.chezmoi.io/user-guide/setup/)
- [chezmoi Bitwarden integration](https://www.chezmoi.io/user-guide/password-managers/bitwarden/)
- [CLIProxyAPI installation](https://github.com/router-for-me/CLIProxyAPIDocs/blob/main/docs/en/introduction/quick-start.md)
- [T3 background service](https://github.com/pingdotgg/t3code/blob/main/docs/user/background-service.md)
- [T3 remote access](https://github.com/pingdotgg/t3code/blob/main/docs/user/remote-access.md)
- [Grok Build installation](https://docs.x.ai/build/overview)
