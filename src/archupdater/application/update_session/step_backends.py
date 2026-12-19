from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from archupdater.domain.enums import UpdateSource
from archupdater.domain.flatpak_permissions import flatpak_update_groups
from archupdater.flatpak_transaction import REVIEW_CHANGED, app_update_command
from archupdater.domain.aur import AurInstallTarget, AurPkgbuildReview
from archupdater.domain.aur_release_age import aur_release_hold
from archupdater.domain.update_plan import UpdatePlan, UpdatePlanItem
from archupdater.application.helper_protocol import HelperAction, HelperRequest
from archupdater.application.update_session.protocol import BatchOutcome
from archupdater.application.update_session.errors import BatchCancelled
from archupdater.application.update_session.backend import (
    BackendRunContext,
    BackendRunResult,
    CommandRunResult,
)


class PacmanBackend:
    step_key = "system"
    exit_code = 2
    outcome = BatchOutcome.SYSTEM_TRANSACTION_FAILED.value

    def should_run(self, plan: UpdatePlan) -> bool:
        return bool(plan.target_ids(UpdateSource.SYSTEM))

    def label(self, context: BackendRunContext) -> str:
        return context.translate("Pacman")

    def start_message(self, context: BackendRunContext) -> str:
        return context.translate("Now running a full system upgrade with pacman.")

    def run(self, context: BackendRunContext) -> BackendRunResult:
        system_items = context.plan.update_items(UpdateSource.SYSTEM)
        system_targets = [item.target_id for item in system_items]
        if system_targets:
            reviewed = context.plan_inspector.summarize_items(system_targets)
            message = context.translate(
                "Detected system updates: {packages}. Pacman will perform a full system upgrade."
            )
            context.print_line(message.format(packages=reviewed))

        expected_versions = _expected_versions(system_items)
        # The helper checks the final pacman summary against the original plan.
        command_result = context.run_privileged(
            HelperRequest(
                action=HelperAction.RUN_SYSTEM_UPDATE,
                expected_versions=expected_versions,
            ),
            failure_message=context.translate("System update failed."),
        )
        changed = _privileged_transaction_changed(command_result)
        return BackendRunResult(
            command_result.success,
            command_result.message,
            changed=changed,
            incomplete=not command_result.success and changed,
        )


class AurBackend:
    step_key = "aur"
    exit_code = 3
    outcome = BatchOutcome.FAILED.value

    def should_run(self, plan: UpdatePlan) -> bool:
        return bool(plan.target_ids(UpdateSource.AUR))

    def label(self, context: BackendRunContext) -> str:
        return context.translate("AUR")

    def start_message(self, context: BackendRunContext) -> str:
        return context.translate("Now installing the selected AUR updates with {helper}.").format(
            helper="makepkg"
        )

    def run(self, context: BackendRunContext) -> BackendRunResult:
        if not context.command_available("makepkg"):
            return BackendRunResult(
                False,
                context.translate("makepkg is not available."),
            )
        aur_items = context.plan.update_items(UpdateSource.AUR)
        if aur_items:
            reviewed = context.plan_inspector.summarize_items(
                [item.target_id for item in aur_items]
            )
            context.print_line(
                context.translate("Packages: {packages}").format(packages=reviewed)
            )

        changed = False
        skipped: list[str] = []
        for group in self._group_by_package_base(aur_items):
            item = group[0]
            package_name = self._package_name(item)
            targets = [
                AurInstallTarget(
                    package_name=self._package_name(candidate),
                    package_base=candidate.package_base or "",
                    version=(candidate.expected_version or "").strip(),
                    current_version=(candidate.current_version or "").strip(),
                    dynamic_version=candidate.dynamic_version,
                )
                for candidate in group
            ]
            if any(not target.version for target in targets):
                return BackendRunResult(
                    False,
                    context.translate(
                        "The AUR update plan has no expected version for {package}."
                    ).format(package=package_name),
                    changed=changed,
                    incomplete=changed,
                )
            hold_reason = self._release_hold_reason(context, item, package_name)
            if hold_reason is not None:
                skipped.extend(target.package_name for target in targets)
                for candidate in group:
                    self._emit_skipped(context, candidate, reason=hold_reason)
                context.print_line(
                    context.translate("Skipped {package}: {reason}").format(
                        package=package_name,
                        reason=hold_reason,
                    )
                )
                continue
            try:
                if any(target.dynamic_version for target in targets):
                    review = context.service.aur_pkgbuild_review(
                        package_name,
                        item.package_base,
                        lock_vcs_sources=True,
                        installed_version=targets[0].current_version,
                    )
                else:
                    review = context.service.aur_pkgbuild_review(
                        package_name,
                        item.package_base,
                        installed_version=targets[0].current_version,
                    )
            except Exception as exc:
                return self._failure(context, package_name, exc, changed=changed)

            try:
                try:
                    review_confirmed = self._confirm_pkgbuild_review(context, review)
                except BatchCancelled as exc:
                    raise BatchCancelled(
                        str(exc),
                        changed=changed or exc.changed,
                    ) from exc
                if not review_confirmed:
                    skipped.extend(target.package_name for target in targets)
                    for candidate in group:
                        self._emit_skipped(
                            context,
                            candidate,
                            reason=context.translate("PKGBUILD review was cancelled."),
                        )
                    context.print_line(
                        context.translate(
                            "Skipped {package}: PKGBUILD review was cancelled."
                        ).format(package=package_name)
                    )
                    continue

                try:
                    missing_dependencies = (
                        context.service.aur_missing_build_dependencies(review)
                    )
                except Exception as exc:
                    return self._failure(context, package_name, exc, changed=changed)
                if missing_dependencies:
                    missing = context.summarize_items(missing_dependencies)
                    return BackendRunResult(
                        False,
                        context.translate(
                            "Missing build dependencies for {package}: {dependencies}. "
                            "Install them explicitly before retrying."
                        ).format(package=package_name, dependencies=missing),
                        changed=changed,
                        incomplete=changed,
                    )

                install_result = context.run_privileged(
                    HelperRequest(
                        action=(
                            HelperAction.INSTALL_REVIEWED_AUR_GROUP
                            if len(targets) > 1
                            else HelperAction.INSTALL_REVIEWED_AUR
                        ),
                        aur_review=review,
                        expected_version=targets[0].version if len(targets) == 1 else None,
                        aur_targets=targets if len(targets) > 1 else None,
                    ),
                    failure_message=context.translate(
                        "Could not build and install the reviewed AUR package."
                    ),
                )
                payload = install_result.payload or {}
                changed = changed or payload.get("changed", install_result.success) is True
                if not install_result.success:
                    return BackendRunResult(
                        False,
                        install_result.message,
                        changed=changed,
                        incomplete=changed or payload.get("reason") == "postcondition_failed",
                    )
                actual_versions = payload.get("actual_versions")
                if isinstance(actual_versions, dict) and payload.get("changed") is True:
                    for target in targets:
                        installed = actual_versions.get(target.package_name)
                        if not isinstance(installed, str) or not installed:
                            continue
                        try:
                            context.service.record_aur_installed_commit(
                                target.package_name, review.commit, installed
                            )
                        except OSError as exc:
                            context.emit_log(str(exc))
                if any(target.dynamic_version for target in targets):
                    if not isinstance(actual_versions, dict):
                        return BackendRunResult(
                            False,
                            context.translate(
                                "The AUR helper did not report the installed development version."
                            ),
                            changed=changed,
                            incomplete=changed,
                        )
                    for target in targets:
                        if not target.dynamic_version:
                            continue
                        actual_version = actual_versions.get(target.package_name)
                        if not isinstance(actual_version, str) or not actual_version:
                            return BackendRunResult(
                                False,
                                context.translate(
                                    "The AUR helper reported an invalid development version."
                                ),
                                changed=changed,
                                incomplete=changed,
                            )
                        try:
                            context.service.record_aur_vcs_install(
                                target.package_name,
                                actual_version,
                                review.vcs_sources,
                            )
                        except Exception as exc:
                            context.emit_log(
                                context.translate(
                                    "Could not record AUR development state for {package}: {error}"
                                ).format(
                                    package=target.package_name,
                                    error=str(exc).strip() or context.translate("unknown error"),
                                )
                            )
            finally:
                context.service.discard_aur_pkgbuild_review(review)

        if skipped:
            context.print_line(
                context.translate("Skipped AUR updates: {packages}.").format(
                    packages=context.summarize_items(skipped)
                )
            )
        if not changed and skipped:
            return BackendRunResult(
                True,
                context.translate("AUR updates were skipped after PKGBUILD review."),
                changed=False,
                incomplete=True,
            )
        if skipped:
            return BackendRunResult(
                True,
                context.translate("AUR update completed with skipped packages."),
                changed=True,
                incomplete=True,
            )
        return BackendRunResult(
            True,
            (
                context.translate("AUR update completed successfully.")
                if changed else context.translate("No selected updates were installed.")
            ),
            changed=changed,
        )

    def _release_hold_reason(
        self,
        context: BackendRunContext,
        item: UpdatePlanItem,
        package_name: str,
    ) -> str | None:
        delay_hours = item.aur_release_delay_hours
        if delay_hours is None:
            return None
        try:
            current = context.service.aur_last_modified(package_name)
        except Exception:
            current = None
        if current is None:
            if delay_hours == 0:
                return None
            return context.translate(
                "ArchUpdater could not confirm when this AUR update was published."
            )
        if item.aur_last_modified is not None and current != item.aur_last_modified:
            return context.translate(
                "The package changed on the AUR after the last check. Check for updates again."
            )
        hold = aur_release_hold(current, delay_hours=delay_hours, now=datetime.now(timezone.utc))
        if hold is None or hold.held_until is None:
            return None
        return context.translate(
            "It was published recently; ArchUpdater waits until {date} before installing it."
        ).format(date=hold.held_until.astimezone().strftime("%Y-%m-%d %H:%M"))

    def _confirm_pkgbuild_review(
        self,
        context: BackendRunContext,
        review: AurPkgbuildReview,
    ) -> bool:
        response = context.request_question(
            {
                "question_type": "aur_pkgbuild_review",
                "title": context.translate("Review AUR PKGBUILD"),
                "package_name": review.package_name,
                "package_base": review.package_base,
                "pkgbuild": review.pkgbuild,
                "commit": review.commit,
                "digest": review.digest,
                "vcs_sources": [
                    {
                        "name": source.name,
                        "url": source.url,
                        "branch": source.branch,
                        "commit": source.commit,
                    }
                    for source in review.vcs_sources
                ],
                "files": [
                    {
                        "path": reviewed_file.path,
                        "sha256": reviewed_file.sha256,
                        "size": reviewed_file.size,
                        "content": reviewed_file.content,
                        "executable": reviewed_file.executable,
                    }
                    for reviewed_file in review.files
                ],
                "previous_commit": review.previous_commit,
                "previous_files": [
                    {"path": previous.path, "content": previous.content}
                    for previous in _previous_files_for_payload(review)
                ],
                "assessment": _assessment_payload(review),
            }
        )
        return response is True

    def _failure(
        self,
        context: BackendRunContext,
        package_name: str,
        error: Exception,
        *,
        changed: bool,
    ) -> BackendRunResult:
        details = str(error).strip() or context.translate("unknown error")
        message = context.translate(
            "AUR preparation failed for {package}: {error}"
        ).format(package=package_name, error=details)
        context.print_line(message)
        return BackendRunResult(False, message, changed=changed, incomplete=changed)

    def _emit_skipped(
        self,
        context: BackendRunContext,
        item: UpdatePlanItem,
        *,
        reason: str,
    ) -> None:
        context.emit_progress(
            {
                "kind": "aur_pkgbuild_review_skipped",
                "target_id": item.target_id,
                "package_name": self._package_name(item),
                "reason": reason,
            }
        )

    def _package_name(self, item: UpdatePlanItem) -> str:
        return item.package_name or item.target_id

    def _group_by_package_base(
        self,
        items: list[UpdatePlanItem],
    ) -> list[list[UpdatePlanItem]]:
        groups: dict[str, list[UpdatePlanItem]] = {}
        for item in items:
            groups.setdefault(item.package_base or self._package_name(item), []).append(item)
        return list(groups.values())


MAX_REVIEW_PAYLOAD_FILE_BYTES = 16 * 1024 * 1024


def _previous_files_for_payload(review: AurPkgbuildReview) -> tuple:
    """The previous files only feed the diff view; drop them before the event gets too large.

    The assessment was already computed from them in this process.
    """
    total = sum(len(item.content.encode("utf-8")) for item in review.files)
    total += sum(len(item.content.encode("utf-8")) for item in review.previous_files)
    return review.previous_files if total <= MAX_REVIEW_PAYLOAD_FILE_BYTES else ()


def _assessment_payload(review: AurPkgbuildReview) -> dict[str, object] | None:
    assessment = review.assessment
    if assessment is None:
        return None
    return {
        "outcome": assessment.outcome.value,
        "findings": [
            {
                "signal": finding.signal.value,
                "path": finding.path,
                "line": finding.line,
                "detail": finding.detail,
            }
            for finding in assessment.findings
        ],
        "changes": [change.value for change in assessment.changes],
        "new_dependencies": list(assessment.new_dependencies),
    }


class FlatpakBackend:
    step_key = "flatpak"
    exit_code = 4
    outcome = BatchOutcome.FAILED.value

    def should_run(self, plan: UpdatePlan) -> bool:
        return bool(
            plan.update_items(UpdateSource.FLATPAK)
            or plan.cleanup_items(UpdateSource.FLATPAK)
        )

    def label(self, context: BackendRunContext) -> str:
        return context.translate("Flatpak")

    def start_message(self, context: BackendRunContext) -> str:
        return context.translate("Now installing the selected Flatpak updates.")

    def run(self, context: BackendRunContext) -> BackendRunResult:
        changed = False
        incomplete = False
        flatpak_items = context.plan.update_items(UpdateSource.FLATPAK)
        for scope in ("system", "user"):
            items = [
                item
                for item in flatpak_items
                if (item.installation_scope or "system") == scope
            ]
            refs = [item.target_id for item in items]
            if not refs:
                continue
            context.print_line(
                context.translate("{scope} refs: {refs}").format(
                    scope=scope.capitalize(),
                    refs=context.summarize_items(refs),
                )
            )
            expected_versions = _expected_versions(items)
            preview_result = context.run_command(
                [
                    "flatpak",
                    "remote-ls",
                    f"--{scope}",
                    "--updates",
                    "--json",
                    "--columns=ref,version,branch,commit",
                ],
                failure_message=context.translate("Could not prepare the Flatpak transaction."),
            )
            if not preview_result.success:
                return BackendRunResult(
                    False,
                    preview_result.message,
                    changed=changed,
                    incomplete=changed,
                )
            available_updates = _parse_flatpak_transaction_output(
                str((preview_result.payload or {}).get("output") or "")
            )
            if available_updates is None:
                return BackendRunResult(
                    False,
                    context.translate(
                        "Flatpak returned an invalid transaction preview."
                    ),
                    changed=changed,
                    incomplete=changed,
                )
            actual_versions = {
                ref: available_updates[ref][0]
                for ref in refs
                if ref in available_updates
            }
            pins: dict[str, str] = {}
            for item in items:
                ref = item.target_id
                if ref.startswith("runtime/") or ref not in actual_versions:
                    continue
                commit = item.flatpak_commit or ""
                if (
                    not re.fullmatch(r"[0-9a-f]{64}", commit)
                    or not commit.startswith(available_updates[ref][1])
                    or actual_versions[ref] != expected_versions[ref]
                ):
                    return BackendRunResult(
                        False,
                        context.translate("A Flatpak app changed. Check for updates again to review its permissions."),
                        changed=changed,
                        incomplete=changed,
                    )
                pins[ref] = commit
            approved_refs = refs
            if actual_versions != expected_versions:
                if not actual_versions:
                    approved_refs = []
                elif _confirm_plan_change(
                    context,
                    title=context.translate("Flatpak Update Changed"),
                    actual_versions=actual_versions,
                ):
                    approved_refs = list(actual_versions)
                else:
                    return BackendRunResult(
                        False,
                        context.translate("The changed Flatpak transaction was not approved."),
                        changed=changed,
                        incomplete=changed,
                    )
            for group in flatpak_update_groups(approved_refs):
                pin = pins.get(group[0])
                command = (
                    app_update_command(scope, group[0], pin)
                    if pin
                    else [
                        "flatpak",
                        "update",
                        f"--{scope}",
                        "--assumeyes",
                        "--noninteractive",
                        "--",
                        *group,
                    ]
                )
                command_result = context.run_command(
                    command,
                    failure_message=context.translate("Flatpak update failed."),
                )
                if pin and (command_result.payload or {}).get("return_code") == REVIEW_CHANGED:
                    return BackendRunResult(
                        False,
                        context.translate("A Flatpak app changed. Check for updates again to review its permissions."),
                        changed=changed,
                        incomplete=changed,
                    )
                completed_refs: set[str] = set()
                for ref in group:
                    verify_result = context.run_command(
                        ["flatpak", "info", f"--{scope}", "--show-commit", "--", ref],
                        failure_message=context.translate(
                            "Could not verify the Flatpak transaction."
                        ),
                    )
                    installed_commit = str(
                        (verify_result.payload or {}).get("output") or ""
                    ).strip()
                    # Apps have a full reviewed hash, runtimes a remote-ls prefix.
                    expected = pin or available_updates[ref][1]
                    if (
                        verify_result.success
                        and re.fullmatch(r"[0-9a-f]{64}", installed_commit)
                        and installed_commit.startswith(expected)
                    ):
                        completed_refs.add(ref)
                remaining_refs = set(group).difference(completed_refs)
                if completed_refs:
                    changed = True
                if not command_result.success:
                    if remaining_refs:
                        return BackendRunResult(
                            False,
                            command_result.message,
                            changed=changed,
                            incomplete=changed,
                        )
                    incomplete = True
                    context.print_line(
                        context.translate(
                            "All selected Flatpak refs were deployed, but Flatpak reported a follow-up error."
                        )
                    )
                if remaining_refs:
                    return BackendRunResult(
                        False,
                        context.translate(
                            "Flatpak finished without installing all selected updates."
                        ),
                        changed=changed,
                        incomplete=True,
                    )

        for scope in context.plan.cleanup_scopes(UpdateSource.FLATPAK):
            if scope not in {"system", "user"}:
                continue
            command_result = context.run_command(
                [
                    "flatpak",
                    "uninstall",
                    f"--{scope}",
                    "--unused",
                    "--assumeyes",
                    "--noninteractive",
                ],
                failure_message=context.translate("Flatpak cleanup failed."),
            )
            if not command_result.success:
                return BackendRunResult(
                    False,
                    command_result.message,
                    changed=changed,
                    incomplete=changed or incomplete,
                )
            changed = True

        return BackendRunResult(
            True,
            (
                context.translate(
                    "Selected Flatpak updates were installed, but Flatpak reported a follow-up error."
                )
                if incomplete
                else context.translate("Flatpak update completed successfully.")
            ),
            changed=changed,
            incomplete=incomplete,
        )


class FirmwareBackend:
    step_key = "firmware"
    exit_code = 5
    outcome = BatchOutcome.FAILED.value

    def should_run(self, plan: UpdatePlan) -> bool:
        return bool(plan.target_ids(UpdateSource.FIRMWARE))

    def label(self, context: BackendRunContext) -> str:
        return context.translate("Firmware")

    def start_message(self, context: BackendRunContext) -> str:
        return context.translate("Now installing the selected firmware updates.")

    def run(self, context: BackendRunContext) -> BackendRunResult:
        firmware_items = context.plan.update_items(UpdateSource.FIRMWARE)
        firmware_targets = [item.target_id for item in firmware_items]
        context.print_line(
            context.translate("Devices: {count}").format(
                count=len(firmware_targets)
            )
        )
        updated_devices: list[str] = []
        failed_devices: list[tuple[str, str]] = []
        for item in firmware_items:
            device_id = item.target_id
            command_result = context.run_privileged(
                HelperRequest(
                    action=HelperAction.RUN_FIRMWARE_UPDATE,
                    device_id=device_id,
                    expected_version=item.expected_version,
                ),
                failure_message=context.translate("Firmware update failed."),
            )
            if not command_result.success:
                failed_devices.append((device_id, command_result.message))
                context.print_line(
                    context.translate("Firmware device failed: {device}").format(
                        device=device_id
                    )
                )
                continue
            updated_devices.append(device_id)

        if failed_devices:
            failed_names = ", ".join(device for device, _message in failed_devices[:4])
            if len(failed_devices) > 4:
                failed_names = context.translate("{visible} (+{remaining} more)").format(
                    visible=failed_names,
                    remaining=len(failed_devices) - 4,
                )
            if updated_devices:
                message = context.translate(
                    "Updated {updated} firmware device(s). Failed: {failed}."
                ).format(updated=len(updated_devices), failed=failed_names)
            else:
                message = failed_devices[0][1]
            return BackendRunResult(
                False,
                message,
                changed=bool(updated_devices),
                incomplete=bool(updated_devices),
            )

        return BackendRunResult(
            True,
            context.translate("Firmware update completed successfully."),
            changed=bool(updated_devices),
        )


class PlasmaWidgetBackend:
    step_key = "plasma_widget"
    exit_code = 6
    outcome = BatchOutcome.FAILED.value

    def should_run(self, plan: UpdatePlan) -> bool:
        return bool(plan.update_items(UpdateSource.PLASMA_WIDGET))

    def label(self, context: BackendRunContext) -> str:
        return context.translate("KDE Store Add-ons")

    def start_message(self, context: BackendRunContext) -> str:
        return context.translate(
            "Now installing the selected KDE Store add-on updates."
        )

    def run(self, context: BackendRunContext) -> BackendRunResult:
        plasma_widgets = context.plan.update_items(UpdateSource.PLASMA_WIDGET)
        widget_names = [target.package_name for target in plasma_widgets if target.package_name]
        if widget_names:
            context.print_line(
                context.translate("Add-ons: {addons}").format(
                    addons=context.summarize_items(widget_names)
                )
            )

        def log_callback(message: str) -> None:
            if not message:
                return
            context.print_line(message)
            context.emit_log(message)

        result = context.service.plasma_widgets_update_service.update_widgets(
            plasma_widgets,
            log_callback=log_callback,
        )
        return BackendRunResult(
            result.success,
            result.message,
            changed=result.changed,
            incomplete=result.incomplete,
        )


def _expected_versions(items: list[UpdatePlanItem]) -> dict[str, str]:
    return {item.target_id: (item.expected_version or "").strip() for item in items}


def _parse_flatpak_transaction_output(output: str) -> dict[str, tuple[str, str]] | None:
    if not output.strip():
        return {}
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, list):
        return None
    updates: dict[str, tuple[str, str]] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            return None
        ref = entry.get("ref")
        version = entry.get("version")
        branch = entry.get("branch", "")
        commit = entry.get("commit")
        if not isinstance(ref, str) or not ref:
            return None
        if not isinstance(version, str) or not isinstance(branch, str):
            return None
        if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{12,64}", commit):
            return None
        updates[ref] = (version.strip() or branch.strip(), commit)
    return updates


def _confirm_plan_change(
    context: BackendRunContext,
    *,
    title: str,
    actual_versions: dict[str, str],
) -> bool:
    response = context.request_question(
        {
            "question_type": "transaction_change",
            "title": title,
            "message": context.translate(
                "The available transaction changed after the original review. Review the new versions before continuing."
            ),
            "versions": actual_versions,
        }
    )
    return response is True


def _privileged_transaction_changed(result: CommandRunResult) -> bool:
    payload = result.payload or {}
    if isinstance(payload.get("changed"), bool):
        return payload["changed"]
    if result.success:
        return payload.get("changed") is not False
    return payload.get("reason") not in {"plan_changed", "preparation_failed"}
