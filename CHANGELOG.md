# Changelog

## [1.3.0] - 2026-12-19

**Added**
- First-run setup lets you choose your language, startup behavior, check schedule and update preferences. Existing users keep their settings.
- Security advisories highlight system updates that fix known vulnerabilities. Updates remain available if the advisory service is offline.
- AUR reviews compare build files with the installed version and flag recent maintainer changes. If the previous version is unavailable, ArchUpdater recommends skipping the update.
- The Flatpak permissions dialog shows new permissions and lets you skip individual apps.

**Security**
- AUR updates wait 72 hours after publication by default. You can change the delay or approve an update early. Development packages that track upstream commits are exempt.
- Flatpak checks the exact app revision before installation. If the revision changes, ArchUpdater asks for a fresh review. Apps whose permissions cannot be checked stay unselected.

**Changed**
- Pacman confirmations show package changes, new dependencies and the additional disk space required when available.
- Pacman checks reuse a private repository cache and rebuild it if damaged or incompatible. Installation skips a second preview download and still asks for confirmation if the final transaction changes.
- You can restart ArchUpdater after changing the language in Preferences. Italian, German, French and Spanish translations have been updated.

**Fixed**
- Failed or cancelled system updates trigger a fresh check to avoid incorrectly reporting that the system is up to date.
- AUR reviews ignore saved commits for other installed versions and flag extra build instructions on version or checksum lines.
- Starting external commands from the desktop app avoids a possible hang in multithreaded processes.

**Upgrade note**
- Run `sudo ./install.sh` once from the 1.3.0 source directory to update the launchers for Python minor upgrades and install missing system dependencies, including `python-gobject` for Flatpak. An in-app update alone does not replace older launchers.

## [1.2.1] - 2026-11-15

**Security**
- The privileged helper no longer loads Qt. It reports its messages in English together with their translation key, and ArchUpdater translates them as your user.
- Self-updates and rollbacks check that the release starts as the unprivileged `nobody` account instead of as administrator. Self-updates now require this account, which Arch Linux provides by default.

**Changed**
- During update sessions, messages from privileged steps follow the language chosen in ArchUpdater instead of the system language.

## [1.2.0] - 2026-10-25

**Added**
- **Update History** replaces Last Update and keeps the last five update sessions, newest first. Expand a session to see each source and package with its versions and outcome (updated, skipped, not updated, not executed, or check the log when a step changed the system only in part). The log of any session can be viewed and exported. Your previous last update result becomes the first history entry.
- While ArchUpdater waits, the updates area shows a looping illustration: a rocket on the launch pad before the first check, a scanning satellite while checking or waiting for authentication, and a satellite searching for a signal while waiting for the network. The illustrations scale to the screen's pixel density and pause while the window is hidden.

**Changed**
- Operation status appears in the updates area instead of the action bar. Before the first check, the area shows "Ready to check for updates". Check warnings found alongside available updates appear in a note above the list. Messages that only repeated what is already on screen were removed.
- The waiting-for-network message says when the check will start.
- The up-to-date illustration has been redrawn to match the animated states and is sharp on HiDPI displays.
- Exported logs list the packages with their outcome.
- The installer now also requires `qt6-imageformats`.

**Fixed**
- Clicking a source counter while waiting for the network no longer replaces the waiting message with the ready message.

## [1.1.1] - 2026-10-21

**Fixed**
- Update checks no longer stall for minutes when the firmware metadata server (LVFS) does not respond: metadata is downloaded at most once a day, and a stuck download is abandoned after 60 seconds instead of 180.

## [1.1.0] - 2026-10-20

**Added**
- **Pacman download timeouts**: if they are disabled, ArchUpdater offers once per session to enable them, so an unresponsive mirror cannot stall the update check. With administrator authentication it comments out `DisableDownloadTimeout` in `/etc/pacman.conf`, only if the effective configuration (including included files) confirms the change.

**Security**
- AUR packages are built in an isolated temporary system account, not as your user: other programs you run cannot alter the reviewed files or replace the package before installation, and builds cannot access your home directory.
- Development (`-git`) packages: the approved Git commit is verified after download and before any upstream code runs, and exactly that commit is built.
- The update authentication prompt now states that it installs system packages, reviewed AUR packages, system Flatpaks and firmware.
- The single-instance socket lives in your private runtime directory, so other local users cannot block ArchUpdater from starting.

**Changed**
- AUR builds use the system `makepkg.conf`; from yours only `MAKEFLAGS` (`-j`, `-l`) and `PACKAGER` apply. Build caches such as ccache and files in your home are not available.
- AUR updates require systemd (`systemd-run`).
- Self-updates keep only the current and previous release.

**Fixed**
- Periodic checks run on time after resuming from suspend.
- Reviewed AUR build files up to the documented size limit are accepted; oversized requests are reported clearly.
- Uninstalling also removes leftover AUR build state.

## [1.0.5] - 2026-10-08

**Added**
- **Last Update**: reopen the latest update result (completion date, summary, exportable log), even after a restart. Manually reopened results stay open until closed.

**Changed**
- A new foreground instance checks for updates automatically; reopening from the tray does not, and hidden startup at login follows the periodic check settings.
- **Close automatically if all updates succeed** is remembered across restarts.

**Fixed**
- Action buttons stay readable: the window's minimum width adapts to translated labels and update counts.
- Partial results are reported consistently in the progress window and exported logs; cancelled sessions are no longer shown as failures.
- Update results are validated before replacing the saved session; invalid data keeps the previous result.
- Translated progress summaries and follow-up instructions are restored.

## [1.0.3] - 2026-09-27

**Fixed**
- Reviewed AUR build scripts keep their executable permissions, so valid packages build correctly.
- AUR updates that make no changes, partially fail or cannot be verified are reported correctly.
- `--purge-user-data` also removes saved AUR development state, including custom XDG directories.

## [1.0.2] - 2026-09-18

**Fixed**
- A disconnected update interface can no longer interrupt critical package and firmware operations.
- Incomplete or unreadable update events report a failure instead of leaving the window waiting.
- System updates that make no changes, and failures after packages have changed, are reported correctly.
- Installed Flatpak commits are verified before updates are reported as completed.
- Confirmation dialogs no longer reject accepted choices; the final Pacman transaction is shown when it changes after review.
- Start on login and the system tray work correctly, including after an ArchUpdater update.
- The interface stays responsive while checking firmware support.
- One failing KDE Store entry no longer stops other Plasma add-on checks; malformed local metadata is ignored.
- Incomplete update results stay open, with warnings for failed or incomplete checks.

**Changed**
- Automatic checks resume from the last successful check across restarts and respect the disabled setting.
- Clearer warning before running community-maintained AUR build scripts.

## [1.0.1] - 2026-09-12

**Added**
- Update ArchUpdater from the green **Update** button: review the release notes and choose **Update and Restart**.
- A GitHub release workflow that runs CI and publishes packages and checksums.

**Fixed**
- Untranslated Plasma restart choices and Save/Cancel buttons in Preferences.

**Changed**
- More regression tests for release handling, installation and the update dialog.

## [1.0.0]

Initial public stable release: one desktop interface for system packages, optional AUR and Flatpak updates, firmware and Plasma add-ons, with Arch News, system tray integration and five interface languages.

[1.3.0]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.3.0
[1.2.1]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.2.1
[1.2.0]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.2.0
[1.1.1]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.1.1
[1.1.0]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.1.0
[1.0.5]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.0.5
[1.0.3]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.0.3
[1.0.2]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.0.2
[1.0.1]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.0.1
[1.0.0]: https://github.com/Darayavaush-84/ArchUpdater/releases/tag/v1.0.0
