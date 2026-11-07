# Roadmap

The proof of concept is finished: slices S0 to S10 are built and the pre-releases `v0.1.0-alpha.1` and `v0.1.0-alpha.2` are published. This page lists the phases that come after it. Each phase says what it needs from the maintainer, what the work is and when it counts as done. [PROGRESS.md](../PROGRESS.md) has the build log and the known gaps, and the documents linked below have the detail. Nothing here is started unless its status says so.

| Phase | Goal | Needs from the maintainer | Status |
|---|---|---|---|
| 3. Live model | Run the assistant with a real model and tune it | A Copilot token, or an OpenAI or Anthropic key | Parked by the maintainer on 2026-11-04 |
| 4. Sign-in and distribution | Sign in with GitHub, signed installers, a decision on visibility | An organization owner, signing credentials, a yes or no on going public | Not started |
| 5. Depth and design | Close the known gaps, grow the catalog, a design pass | Product choices as they come up | Gaps that need no credential done on 2026-11-05; the rest is open |

Phase 3 comes first because the prompt, the catalog and the sign-in work all depend on how a real model behaves, and so far only scripted and mock models have driven the app. Some items in phases 4 and 5 need no credential and can start at any time; they say so.

## Phase 3: prove it with a real model

**Needs.** One of these: a fine-grained GitHub token with the Copilot Requests permission for an account that has a Copilot plan, an OpenAI API key, or an Anthropic API key. Hand it over as a file outside the repository, never in chat and never committed. On 2026-11-04 the Copilot runtime accepted the maintainer's `gh` login, but the Copilot service refused it with HTTP 403 ([provider-auth.md](provider-auth.md)). The permission name above comes from GitHub's documentation and is not confirmed live.

**Work.**

1. Turn the checks of 2026-11-04 into a repeatable script, `scripts/live_check.py`, with an integration test that skips itself without a key. It lists the models, runs a chat turn through the real API routes and makes a tool round trip against lab router A. It reads the key from an environment variable and never prints it.
2. Run it for each credential at hand: a chat about a lab router, both generated-view demos (the traffic chart and the VLAN form) and one change through the approval card and Safe Mode.
3. Repeat the network check with the real provider. During a chat only the provider's host may be contacted ([ADR 0002](adr/0002-agent-runtime.md)).
4. Tune the system prompt (`src/sagebox/agent/prompt.py`) and the `render_ui` description (`src/sagebox/agent/tools/ui.py` and `DESCRIPTION` in `src/sagebox/genui/catalog.py`). Keep a short list of prompts with the behavior expected from each, so that a change to the prompt is judged against the same cases.
5. Confirm what is only documented today: the permission name above, which token types Copilot accepts, and the default model of each provider. Correct the refusal hints (`src/sagebox/agent/providers/builtin.py`) and `provider-auth.md` to match.

**Done when.** A chat about a lab router works with at least one real provider, both demos and one change through approval work with a real model, and the results are in PROGRESS.md. The "not tested against real services" statements in the README, [security.md](security.md) and PROGRESS.md then say what was tested.

## Phase 4: sign-in and distribution

**Needs.** An owner of the `wiresage` organization (to register the OAuth app), signing credentials, and the maintainer's decision on visibility.

**Work.**

1. **Sign in with GitHub** for Copilot, with the OAuth device flow: register a GitHub OAuth App or GitHub App owned by the organization, add the button to Settings, keep the token in the keychain and handle expiry. The details are in [provider-auth.md](provider-auth.md).
2. **Signing.** Authenticode or Azure Trusted Signing on Windows, a Developer ID with notarization on macOS, a GPG signature for the `.deb`. The steps are in [packaging.md](packaging.md); the change goes into `release.yml` plus repository secrets.
3. **Run the installers on real machines** (no credential): the Windows installer by hand, the `.dmg` on a Mac, the `.deb` and the AppImage on a Linux desktop. Check the warning on the first start, add a router and open the assistant. Until then they are verified by CI only.
4. **Visibility.** A public repository lifts the Actions minute limit, allows branch protection and secret scanning, and is the condition for "Sign in with ChatGPT" ([provider-auth.md](provider-auth.md)). Going public also needs a decision on the bundled routeros-skills references (MikroTik's documentation keeps its own copyright, see the notice that the installers carry), a look through the git history, and a switch from direct pushes to pull requests in AGENTS.md. The repository stays private until the maintainer says otherwise.
5. **Updates.** SageBox checks for nothing today ([security.md](security.md)). Decide whether it should. If it does, say so in security.md and make it opt in.
6. **Other packages** (MSI, `.rpm`, Linux arm64, macOS Intel) only when somebody needs them ([ADR 0005](adr/0005-packaging-and-release.md)).

**Done when.** The installers are signed and open without a warning, the Copilot sign-in works without a pasted token, and the visibility question is answered and acted on.

**Pre-releases.** `v0.1.0-alpha.2` (2026-11-05) carries the fixes made after alpha.1: the clearer messages when a model service refuses a token, the refusal of abbreviated hardware commands, and the removal of a deleted chat's saved copy (alpha.1 leaves it behind, see [security.md](security.md)). Cut the next one when a change that people see lands. A full installer run costs about 200 billed minutes on the Free plan, so cut one on purpose ([releasing.md](releasing.md)).

## Phase 5: depth and design

None of this needs a credential, and each item stands alone. The first group comes from the known gaps. The second group is ideas that need the maintainer's choice.

**From the known gaps, done on 2026-11-05.**

- The change policy refuses an abbreviated hardware-only command such as `/sys rout upg` (`src/sagebox/changes/policy.py`).
- A chat resumes after a restart with the runtime's saved session instead of a text summary, and deleting a chat removes the saved copy (`src/sagebox/agent/runtime.py`). The second part fixed a bug: the copy used to stay behind.
- RouterOS releases that lack `:serialize` are refused with a message that says to update the router. Supporting them is not planned.

**From the known gaps, still open.**

- Capture MNDP packets on a real network and add them as test fixtures (`src/sagebox/routeros/mndp.py`). The lab containers never send MNDP, so this needs a network with MikroTik devices on it.

**Decided against.** mikrotik-mcp accepts any SSH host key. The maintainer decided on 2026-11-05 not to change mikrotik-mcp for this, so SageBox keeps replacing that policy in the child process (`src/sagebox/agent/mcp_child.py`).

**Ideas, not decided.**

- MAC-layer connections and RoMON, which WinBox has and the proof of concept left out.
- More catalog components and generated views, driven by what Phase 3 shows a real model asking for.
- A visual design pass. The proof of concept is deliberately plain; [screenshots/](../screenshots/README.md) has the screens as they are today.
- Views and actions that span several routers.

## Rules for every phase

- Keep CI green on Linux, Windows and macOS, and keep PROGRESS.md current after each piece of work.
- Test against the lab, never against a real router unless the maintainer gives one.
- Credentials never go into the repository, a log, a fixture or a document.
- Direct pushes to `master` stay until there is more than one contributor ([AGENTS.md](../AGENTS.md)).
