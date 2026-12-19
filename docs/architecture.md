# Architecture

ArchUpdater is organized around explicit dependency boundaries. New code should fit one
of these roles before introducing a new module.

## Layers

- `archupdater.domain`: pure data structures, enums, and small domain helpers. It must not
  import Qt, subprocess, services, infrastructure, presentation, or helper code.
- `archupdater.application`: use cases and orchestration. It may depend on domain objects
  and service-facing protocols, but not on Qt, presentation, infrastructure, or helper code.
- `archupdater.services`: concrete backend integrations such as pacman, Flatpak, fwupd,
  KDE Store, process runners, and parser logic. Services may depend on domain objects but
  not on application, infrastructure, presentation, or helper code.
- `archupdater.infrastructure`: persistence and desktop adapters such as `QSettings`,
  autostart, and cache storage. Infrastructure must stay independent from application and
  presentation workflows.
- `archupdater.presentation`: Qt UI, view models, dialogs, presenters, and window
  coordination. Presentation talks to the application facade and infrastructure adapters,
  but must not import backend services directly.
- `archupdater.batch`: command-line update-session bootstrap and orchestration. This is an
  entrypoint layer, so it wires application use cases, services, process execution, events,
  and auth policy for the external batch updater.
- `archupdater.helper`: privileged helper process and helper actions. It communicates through
  application-level helper protocol objects and must not import presentation code.
- `archupdater.container`: composition root for the desktop app. It is allowed to instantiate
  concrete services and adapters because it connects the layers.

## Dependency Direction

The stable direction is:

`presentation -> application -> domain`

`services -> domain`

`infrastructure -> domain`

Entrypoints (`app.py`, `batch_update_runner.py`, `batch`, and `container`) are the places
where concrete objects are assembled.

## Guardrails

The architecture boundary tests in `tests/test_architecture_boundaries.py` enforce the most
important rules:

- domain stays pure;
- presentation does not import services or helper code;
- services do not import application, infrastructure, presentation, or helper code;
- application does not import infrastructure, presentation, helper, Qt, or concrete
  process/filesystem adapters such as `subprocess`, `shutil`, and `os`;
- infrastructure does not import application, presentation, or helper code;
- the privileged helper does not import Qt or `archupdater.i18n`: it emits English text with
  its catalog key (`HelperText`), and the unprivileged GUI and batch processes translate it;
- services do not own Qt process/object adapters.

When adding a feature, prefer extending these tests if a new boundary becomes important.

## Component Ownership

`services/aur.py` coordinates update discovery and keeps the application's existing
`AurUpdateService` API. Its collaborators have separate lifetimes and responsibilities:

- `aur_metadata.py` and `aur_sources.py` parse metadata and source descriptions without I/O.
- `AurRpcClient` owns bounded HTTP requests; tests can inject its opener.
- `AurVcsTracker` resolves remote commits and filters already installed revisions;
  `AurVcsStateStore` persists installation receipts with atomic replacement.
- `AurReviewManager` owns temporary checkouts from preparation through discard, including
  manifest validation and dependency checks. It shares the service's RPC and VCS collaborators.

`helper/actions/privileged_updates.py` preserves the public entry points through explicit
re-exports. Backend actions live in `system_updates.py`, `flatpak_updates.py`,
`firmware_updates.py`, and `aur_updates.py`. AUR review validation, workspace ownership,
and artifact verification are separate modules. `update_commands.py` owns shared command
execution and shutdown inhibition. Artifact validation and installation remain in the
privileged process.

AUR builds run in a transient `systemd-run` service with `DynamicUser=yes`, not as the
desktop user, so other processes of that user cannot alter the reviewed sources during the
build or replace the package before it is verified. The helper bind-mounts a read-only input
tree: the sealed reviewed checkout, a generated `makepkg.conf`, and the public keys named by
`validpgpkeys` in the reviewed `.SRCINFO`, exported from the user's keyring. The generated
configuration sources the system `makepkg.conf` files and adds only the user's `MAKEFLAGS`
(restricted to `-j`/`-l`, since other make options can run code) and a printable `PACKAGER`.
The build state lives under the root-only `/var/lib/private/archupdater-aur`; the unit has
no access to `/home`. The helper always stops the unit with `systemctl stop` before reading
its output, because `systemd-run --wait` leaves the unit running when it is interrupted,
then removes the state. State left by a killed helper is removed before the next build.

Development packages are built in two units that share the same state. The `fetch` unit runs
`makepkg --verifysource`, which only downloads sources (Git sources as mirrors in `SRCDEST`)
and checks their integrity; no `prepare()`, `pkgver()` or `build()` runs. With that unit
stopped, the helper verifies that each approved branch, or `HEAD`, in the mirrors points to the
commit approved during review. Only then does the `build` unit run `makepkg --holdver`, which
creates the working copy from those mirrors without fetching before any upstream code runs.
Checking only after the build would be unreliable: code built from a changed remote could
rewrite its own Git metadata.

`CheckScheduleController` owns one automatic check timer and the network subscription used
when a due check is offline. `BackgroundBehaviorController` calculates the remaining interval
from the last successful check, persisted by `AppStateCache` and restored at launch. There is
no separate startup timer: a fresh foreground launch requests an immediate check through the
same controller. Hidden startup at login respects the periodic-check preference. Manual checks
use the normal check flow and reset the same deadline on success. Closing the window for real
stops the timer and disconnects the network subscription; hiding to the tray retains them.
Long delays wake up in slices of at most five minutes and compare against the wall clock,
because `QTimer` follows the monotonic clock, which stops during suspend.

`PacmanUpdateService` runs `checkupdates` once per remote check. A per-user directory
lock covers synchronization, the full `pacman -Qu` query (including ignored packages) and
metadata reads. The completion digest covers `pacman-conf` output and the sync files.
Changes, corruption, an unfinished scan or a leftover transaction lock invalidate the cache.
The temporary link to pacman's installed packages is removed when the scan ends. Installation
passes the original expected versions directly to the helper. It checks the actual
`pacman -Syu` summary before answering the installation prompt. Failed and cancelled
transactions trigger a fresh remote check even if system packages were selected.

The helper and the UI share a parser for the English pacman summary. The UI compares
the final rows with the active system packages. Only a new installation with a matching
direct dependency in the reviewed metadata gets an informational prompt. A missing
update is distinct from a removal. The original summary remains available in Details.
The default answer to a changed transaction is always Cancel.

Supervised commands start an isolated interpreter to set the parent-death signal and
verify the parent PID before replacing themselves with the requested program. No Python
callback runs between fork and exec. Critical transactions can still finish after a disconnect.

The managed launchers use `venv/bin/python` linked to `/usr/bin/python3` and expose
only the application package and its distribution metadata through `venv/app`. This keeps
the app visible when Python changes its versioned site directory. Arch supplies PySide6
and packaging. A self-update skips dependencies from a different Python minor version.

Before a remote package check, `UpdateCheckWorker` queries pacman's effective download
timeout setting off the GUI thread. If timeouts are disabled, a foreground window offers
to enable them once per application session. The worker waits for the choice and any
authentication to finish; background checks continue without prompting. The dedicated
`pacman-config` Polkit scope only permits commenting out `DisableDownloadTimeout` in
`/etc/pacman.conf`, with an atomic replacement and verification of the effective setting.
It creates no backup and accepts no file paths from the frontend. The edited candidate is
checked with `pacman-conf --config` before it replaces the original, so an `Include` that
still disables timeouts leaves `/etc/pacman.conf` unchanged. Declining or cancelling
authentication resumes the check with the existing configuration and its 60-second limit.

`UpdateHistoryStore` atomically persists the five most recent finished update snapshots and
their completion times under `$XDG_STATE_HOME/archupdater/update-history.json` (defaulting to
`~/.local/state`). A new snapshot is validated before the history is replaced; a damaged entry is
skipped without hiding the others. Each session has an id, so a final snapshot emitted again
after completion (for example when a closing message is logged) updates its own entry instead of
adding one. The single `last-update.json` session written by 1.1.1 and
earlier is read as the first entry and removed after the next save.
Each snapshot lists the packages of the session with their versions and outcome. The progress
model derives the outcome from the step result: completed steps updated their packages, failed
steps that changed nothing did not, steps that never ran are not executed, and declined AUR
PKGBUILD reviews are skipped. When a step changed the system only partially, the batch does not
report which packages were applied, so those packages are marked for checking the log.
`UpdateProgressPresenter` saves final results and opens `UpdateHistoryDialog`, an expandable
session → source → package tree with the selected session's log and export. It is unaffected by
live progress or package scans. An empty or invalid history leaves the history button disabled.

`UpdateProgressSnapshot.result` provides the shared outcome classification for progress,
automatic closing and exports. It combines completion status with step and summary results;
cancellation is explicitly preserved in saved sessions. The backend success flag alone is not
enough to report full success when some steps failed, were skipped or remain incomplete.

`presentation/theme.py` assembles the stylesheet from `presentation/styles/`. `palette.py`
derives colors once, and the section builders retain the original cascade order. Keep this
order when editing overlapping selectors. Splitting the stylesheet does not change its output.

## User-Facing Wording

ArchUpdater is meant for everyday Linux users, not packaging experts. Security advisories,
Flatpak permissions, AUR build file review and the AUR release delay follow the same rule: say
in plain words what changed and what to do, and keep technical details (diffs, permission names,
advisory ids, timestamps) in a collapsed "Technical details" section. The plain wording lives in
`presentation/package_notices.py`; the facts behind it are domain types that know nothing about
their wording.

## Security Advisories

`ArchSecurityService` reads `https://security.archlinux.org/issues/all.json`, the feed used by
`arch-audit` (`/all.json` only redirects there), with an injectable `open_url` like
`ArchNewsService`. Groups without a fixed version or marked "Not affected" are ignored.
`UpdateCheckCoordinator` reads the feed only when the check found system updates and attaches to
each package the advisories its new version fixes: `installed < fixed <= new`, compared with
`domain/versions.py`, a port of libalpm's `alpm_pkg_vercmp` that tests compare with the real
`vercmp` when it is installed.

- **List**: a "Security fix" badge. High and critical advisories add one line in the note above
  the list: "Some updates fix security problems. Updating soon is recommended."
- **Details**: one plain sentence in the package details; group ids, severity, CVE and ASA ids
  and links are in the collapsed "Security: Technical Details" section.
- **Failure** to read the feed is a check warning and never blocks a check or an update.

## Flatpak Permission Changes

For app updates, `FlatpakUpdateService` reads `flatpak info --show-metadata` for the installed
version and `flatpak remote-info --show-commit --show-metadata` for the new one, in the same installation.
The full commit travels with the plan. For each app, the batch starts `flatpak_transaction.py`
under the unprivileged system Python with PyGObject. The worker asks libflatpak to resolve a
normal update in the selected installation. Requesting an explicit commit would require root
for system apps. The `ready` handler checks the full commit on that same transaction before
deployment. Only the reviewed app update and runtime dependencies may proceed. A different
transaction requires a fresh review. The batch also checks the full installed hash afterward.
Standalone runtime updates remain grouped by installation.
`services/flatpak_permissions.py` compares the `[Context]` lists and the bus policies. Only added
permissions are reported: a read-only path that becomes read-write, or a bus name that goes from
`see` to `talk` or `own`, counts as added; removals and downgrades do not. Metadata that cannot be
read or parsed locks that app out of the plan with a warning. A removed filesystem
exclusion under a remaining grant is reported as an added permission.

- **Wording**: `package_notices.permission_sentence` turns known permissions into sentences, for
  example "It will be able to read and change the files in your home folder". Others are listed by
  their technical name under "Other new permissions".
- **Where**: a "New permissions" badge, a notice in the details and, before the update starts,
  `FlatpakPermissionsDialog`, which lists the affected apps. Clearing an app removes it from the
  plan and keeps the other updates; cancelling the dialog cancels the update.

## AUR Build File Review

The review dialog no longer asks users to read the build files to the end. It shows an outcome
computed in the batch process by `services/aur_review_checks.py` from the reviewed files and the
files of the installed version:

- **Routine update**: only `pkgver`, `pkgrel`, `epoch` and checksums changed (in `.SRCINFO`,
  source lines that differ only by the version count as unchanged). "Update" is the default.
- **Worth a look**: new dependencies, a changed install script, other build changes, or files
  added or removed, with no risk signal. Each change is listed in plain words.
- **Caution**: at least one risk signal. "Skip" is the default button and "Update" needs the
  "I understand the risks" checkbox.

| Risk signal | How it is detected |
| --- | --- |
| The program is now downloaded from a different site | a source host in `.SRCINFO` that the installed version did not use |
| The downloaded file is not verified | a remote, non-VCS source whose checksums are all `SKIP`, unless the installed version already downloaded it that way |
| During installation it downloads and runs more code from the Internet | a new non-comment line piping `curl`/`wget` into a shell or interpreter |
| Someone else has recently taken over this package | the AUR maintainer changed in the last 30 days |
| There is no previous version to compare with | the installed version was not found |

**Previous version.** The reviewed checkout stays a shallow clone. `AurReviewManager` makes a
separate bare clone with the history, never used for building, and looks for the commit whose
`.SRCINFO` declares the installed `epoch:pkgver-pkgrel`. Development packages, whose installed
version never appears in `.SRCINFO`, use the AUR commit recorded at their last installation by
ArchUpdater. Receipts include the version verified after installation. Unversioned
receipts and those for a different version are ignored. A failed clone or search means
"no previous version". Only complete literal version or checksum assignments qualify as
routine changes in a PKGBUILD. Ambiguous changes require review.

**Maintainer changes.** The AUR keeps no maintainer history, so `AurReviewStateStore`
(`$XDG_STATE_HOME/archupdater/aur-review.json`) records the maintainer seen at each check and
review, and the AUR commit installed for each package. The first observation of a package never
reports a change.

**Technical details**, collapsed: a colored diff against the installed version and the full
files. Selecting a signal opens the file at its line. The question payload carries the
assessment and the previous files; the GUI validates both (cited lines must exist, and only
Caution may have findings). Previous files are left out of the payload when, together with the
reviewed files, they exceed 16 MiB; the outcome is unaffected.

## AUR Release Age Delay

AUR updates whose package base was modified on the AUR less than a configurable time ago are held
back, so that harmful uploads have time to be noticed and removed before they are built.

- **Setting**: "Wait before installing newly published AUR updates": do not wait, or 1 to 5
  days, **3 days by default** (`updates/aur_release_delay_hours`).
- **Timestamp**: the raw AUR RPC `LastModified` is kept in
  `AurPackageMetadata.last_modified_timestamp`. Any push restarts the delay. A missing or invalid
  timestamp holds the update with its own message.
- **Rule**: `domain.aur_release_age.aur_release_hold` returns the hold for a timestamp, a delay
  and the current time. `application.aur_release_holds.apply_release_holds` applies it when the
  list is built and again when the update is confirmed, because a window left open can cross the
  deadline. Development packages (`dynamic_version`) are exempt.
- **UI**: held packages stay in the list unselected, with a "Waiting" badge and a details notice
  ("Published recently: for safety, ArchUpdater waits until <date> before installing it").
  Selecting one, or "Install Now" in the details, asks for confirmation. "Select All" skips them.
  The AUR counter shows how many are waiting.
- **Batch recheck**: the plan carries `aur_last_modified` and `aur_release_delay_hours` (`None`
  when exempt or disabled, `0` after "Install Now"). Before preparing the review checkout,
  `AurBackend` fetches `LastModified` again: a package changed since the check, or still within
  the delay, is skipped with its reason, like a declined review.
- **Independent of helpers**: the helper is used only for `-Qua`, so this works the same with
  paru, yay and pikaur.

## First-Run Setup

The first foreground launch of each user opens `FirstRunSetupDialog` before the main window is
created. `SettingsService.setup_required()` checks `setup/completed`; when the key is missing but
other settings exist (an upgrade from 1.2.x or earlier), it writes the key without showing the
window. Starting hidden at login never opens it.

- **Pages**, each with "Use Default Settings": Language (`SYSTEM_LANGUAGE` by default); Sources
  (AUR on or off with a plain explanation, then the shared "Installing Updates" card with the
  release delay, Flatpak cleanup and add-on restart); Behavior (the shared "Startup and
  Background" card).
- **Defaults of this window only**: start on login and automatic checks every 24 hours, because
  checks run inside ArchUpdater. The stored defaults stay off, so upgrades keep their behavior.
- **Language applies immediately**: the translator is installed and the window is rebuilt,
  keeping the other choices.
- **Finishing** saves the settings (which also records the Flatpak cleanup preference) and the
  autostart entry. **Closing** keeps the stored defaults. Both mark setup as completed.
- **Shared cards**: `presentation/preference_cards.py` (`LanguageCard`, `StartupCard`,
  `UpdatesCard`) is used by Preferences and the setup window, so a new option appears in both.

## Restart Now After a Language Change

After a language change, Preferences offers "Restart Now" and "Later". "Restart Now" is disabled
during an update session, with a tooltip saying when it becomes available.
`app.restart_application` releases the `SingleInstanceGuard`, starts the new process and quits;
if starting fails, it reacquires the guard and the user is told to restart manually. Before
quitting it calls `MainWindow.prepare_exit_for_restart()`: `QApplication.quit()` honors an
ignored close event, so without it a window hidden in the tray (or still marked busy by a
finished self-update) would keep the old instance running next to the new one. Check results
are not cached; the new instance runs the check that a fresh foreground launch requests.

## Planned: Assistant Integration

This section describes a planned, optional integration with a ChatGPT plan ("Sign in with
ChatGPT", in preview at the time of writing). Nothing here is implemented yet; verify the
official OpenAI developer documentation before building the provider. ArchUpdater must keep
working exactly as it does today when the integration is absent, disconnected or failing.

Two features use it: **Ask ArchUpdater**, a summary of the available updates that points out
urgent ones and can expand on release notes, and a **second opinion** during AUR build file
review. The second opinion never approves a package: the existing review remains the only gate.

### Three parts with separate lifetimes

1. **Facts** are deterministic and useful without the assistant: Arch security advisories,
   Flatpak permission changes between installed and new versions, the diff of AUR build files
   against the last built version, and red-flag checks on them (changed source domains, `SKIP`
   checksums on non-VCS sources, piped downloads into a shell, maintainer changes). They know
   nothing about the assistant.
2. **Transport** is the provider: the only code that knows ChatGPT, OAuth and the Responses API.
3. **Features** are use cases that combine facts with a provider-neutral port.

Changing the provider only touches the transport; removing the assistant leaves the facts.

### Placement

```text
domain/
  security_advisories.py     advisories and affected packages
  assistant.py               AssistantRequest, UntrustedText, AssistantEvent,
                             UpdateBriefing, ReviewFinding, ReviewOutcome
services/
  arch_security.py           same pattern as ArchNewsService, injectable open_url
  flatpak.py                 permission changes
  aur_review_checks.py       build file diff and deterministic checks
  assistant_chatgpt.py       the only module that talks to OpenAI
infrastructure/
  assistant_credentials.py   tokens in the Secret Service, never in QSettings
application/assistant/
  provider.py                AssistantProvider protocol
  prompts.py                 instructions and JSON schemas, versioned
  briefing.py                update summary use case
  pkgbuild_review.py         second opinion use case and outcome classification
presentation/
  assistant_coordinator.py   same role as ArchNewsCoordinator
container.py                 assistant: AssistantProvider | None
```

The provider receives its token as a callable from the container, so `services` keeps depending
only on `domain`. Assistant code runs only in the unprivileged GUI process.

### Rules

- **Small port, streaming from the start**, because adding it later changes every caller:

  ```python
  class AssistantProvider(Protocol):
      def is_connected(self) -> bool: ...
      def run(self, request: AssistantRequest) -> Iterator[AssistantEvent]: ...
  ```

  Events are domain types (`TextDelta`, `StructuredResult`, `AssistantError(kind)`). OpenAI
  objects never leave `assistant_chatgpt.py`.
- **Untrusted data has its own type.** `AssistantRequest` separates `instructions: str` from
  `payloads: list[UntrustedText]`. Only the provider serializes payloads, delimited, into the
  user message; build files, release notes and package metadata are always payloads.
- **Structured output only.** Each use case owns its JSON schema in `prompts.py` and returns
  domain types; the UI never sees raw JSON. Review schemas contain findings with line numbers
  and no approval field. `pkgbuild_review.py` checks that cited lines exist and derives the
  outcome (no findings, to check, suspicious) from findings and deterministic checks. Text in
  build files addressed to a reviewer or an AI is itself reported as a finding.
- **The provider gets no tools**: no shell, network or MCP access in these requests.
- **The second opinion stays parallel to the review gate.** The PKGBUILD review dialog takes
  one optional `ask_second_opinion` callable; with `None` its button is absent and the dialog
  behaves as today.
- **One connection state.** The coordinator exposes whether an account is connected through a
  signal; every assistant button is enabled from there.
- **Off the GUI thread**, with the same worker pattern as update checks. Errors and timeouts
  become `AssistantError` and never block an update.
- **Explicit opt-in.** Sending the update list reveals installed software, so connecting shows
  what is sent before enabling it.

### Guardrails to add

Extend `tests/test_architecture_boundaries.py` when the first module lands:

- only `services/assistant_chatgpt.py` imports the OpenAI client or calls its endpoints;
- `helper` and `batch` import nothing from the assistant modules;
- `presentation` does not import `assistant_chatgpt` and goes through the container.

Tests use a fake provider; one real provider is enough, with no provider registry.

### Order

1. Facts: advisories, Flatpak permission changes, build file diff and checks.
2. Port, domain types, fake provider and boundary tests.
3. `assistant_chatgpt.py` and credentials, after checking the official documentation.
4. Use cases and UI.

## Test Collaborators

Reusable collaborators live in `tests/support/`: `FakeCommandRunner` consumes explicit
responses and rejects unexpected commands, `FakePreflightEnvironment` supplies command
availability and disk capacity without probing the host, and the network fakes supply Qt
signals and responses without network access. Prefer these injected collaborators to
patching global process, filesystem, or network functions in service tests.

Filesystem behavior itself is tested in temporary directories. The fixtures in
`tests/support/aur.py` deliberately use real local Git repositories to verify review integrity
and checkout cleanup; these integration tests require Git and never clone from the Internet.
The real `vercmp` test requires Arch's executable. Both kinds declare their prerequisites and
skip when absent; CI's Arch job supplies them. Tests for privileged actions substitute process
execution and do not perform real package updates.

## Translation Maintenance

Run `scripts/build_translations.sh` after source-message changes, complete the five TS
catalogs in `i18n/ts`, then run the script again to compile the QM resources. Validate with
`ARCHUPDATER_TRANSLATION_STRICT=1 scripts/check_translations.sh`; CI uses this strict mode
so missing, obsolete, or unfinished messages fail validation.

Qt contexts must match at extraction and runtime. Dialog helpers use an explicit
`QCoreApplication.translate` context instead of calling `tr` on a variable whose class
lupdate cannot infer. The composition root injects translations into preflight and update
checking services, keeping Qt out of the application layer.

Strings translated through callbacks are registered with `QT_TRANSLATE_NOOP` in
`batch/translations.py` and `i18n/markers.py`. Keep those markers aligned with their call
sites. `test_translation_catalogs.py` checks callback coverage, Python/Qt placeholders,
compiled catalog contents, and translated GUI/service behavior in all four target languages.

## Illustration Maintenance

The empty-state illustrations in `src/archupdater/resources/img/illustrations` are rendered
from code. `artwork/illustrations/build_scenes.py` builds the Blender scenes and
`artwork/illustrations/render_illustrations.py` renders them with Cycles and writes
`ready.webp`, `checking.webp`, `waiting_network.webp` and `up_to_date.png`. It needs
Blender 5.2 or newer, ImageMagick and ffmpeg with libwebp; `--save-blend` keeps the scenes
for editing in Blender. Scene animation uses simple driver expressions only, so it renders
without enabling Python auto-execution.

## Development Gates

Before considering an architectural change complete, run:

```bash
ruff check src tests scripts
env QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```

For dead-code checks, use:

```bash
python -m vulture src tests --min-confidence 80
```
