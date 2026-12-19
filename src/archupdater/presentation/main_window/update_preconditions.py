from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from archupdater.domain.enums import UpdateSource
from archupdater.domain.update_plan import (
    UpdatePlan,
    UpdatePlanAction,
    UpdatePlanItem,
)
from archupdater.presentation.flatpak_permissions_dialog import confirm_flatpak_permissions
from archupdater.presentation.preflight_dialogs import ask_flatpak_cleanup_scopes
from archupdater.presentation.main_window.state import MainWindowState
from archupdater.application.aur_release_holds import apply_release_holds
from archupdater.application.package_selection import selected_packages_for_plan
from archupdater.presentation.main_window.logic import build_update_plan


class MainWindowUpdatePreconditions:
    def __init__(self, window: Any, state: MainWindowState) -> None:
        self._window = window
        self._state = state

    def confirm(self, plan: UpdatePlan) -> UpdatePlan | None:
        plan = self._with_current_release_holds(plan)
        confirmed_plan = UpdatePlan(items=list(plan.items))
        if not self._window._arch_news_coordinator.confirm_before_update(
            self._state.arch_news,
            check_state=self._state.arch_news_state,
        ):
            return None
        if not self._window._preflight_coordinator.confirm(confirmed_plan):
            return None
        confirmed_plan = self._confirm_flatpak_permissions(confirmed_plan)
        if confirmed_plan is None or not confirmed_plan.has_any:
            return None

        cleanup_items = [
            UpdatePlanItem(
                UpdateSource.FLATPAK,
                scope,
                action=UpdatePlanAction.CLEANUP,
                installation_scope=scope,
            )
            for scope in self._flatpak_cleanup_scopes(confirmed_plan)
        ]
        confirmed_plan.items = [*confirmed_plan.items, *cleanup_items]
        self._state.active_update_packages = selected_packages_for_plan(
            confirmed_plan,
            self._state.packages,
        )
        return confirmed_plan

    def _with_current_release_holds(self, plan: UpdatePlan) -> UpdatePlan:
        """Evaluate AUR holds again: a window left open can cross a hold deadline."""
        settings = self._window._background_behavior.load_app_settings()
        apply_release_holds(
            self._state.packages,
            delay_hours=settings.aur_release_delay_hours,
            now=datetime.now(timezone.utc),
            deselect_held=False,
        )
        refreshed = {
            item.target_id: item
            for item in build_update_plan(self._state.packages).items
            if item.source is UpdateSource.AUR
        }
        return UpdatePlan(
            items=[
                refreshed.get(item.target_id, item) if item.source is UpdateSource.AUR else item
                for item in plan.items
            ]
        )

    def _confirm_flatpak_permissions(self, plan: UpdatePlan) -> UpdatePlan | None:
        packages = [
            package
            for package in selected_packages_for_plan(plan, self._state.packages)
            if package.source is UpdateSource.FLATPAK and package.added_permissions
        ]
        if not packages:
            return plan
        skipped_ids = confirm_flatpak_permissions(self._window, packages)
        if skipped_ids is None:
            return None
        if not skipped_ids:
            return plan
        skipped = [package for package in packages if package.id in skipped_ids]
        skipped_refs = {
            (package.target_id, package.identity.installation_scope or "system")
            for package in skipped
        }
        for package in skipped:
            package.selected = False
        self._window._refresh_package_updates_view()
        self._window._update_selection_actions()
        return UpdatePlan(
            items=[
                item
                for item in plan.items
                if not (
                    item.source is UpdateSource.FLATPAK
                    and item.action is UpdatePlanAction.UPDATE
                    and (item.target_id, item.installation_scope or "system") in skipped_refs
                )
            ]
        )

    def _flatpak_cleanup_scopes(self, plan: UpdatePlan) -> list[str]:
        settings = self._window._background_behavior.load_app_settings()
        return ask_flatpak_cleanup_scopes(
            self._window,
            plan,
            cleanup_enabled=settings.cleanup_unused_flatpak_runtimes,
            cleanup_preference_set=(
                self._window._settings.has_cleanup_unused_flatpak_runtimes_preference()
            ),
            save_cleanup_preference=self._save_flatpak_cleanup_preference,
        )

    def _save_flatpak_cleanup_preference(self, enabled: bool) -> None:
        current_settings = self._window._background_behavior.load_app_settings()
        self._window._settings.save_app_settings(
            replace(current_settings, cleanup_unused_flatpak_runtimes=enabled)
        )
