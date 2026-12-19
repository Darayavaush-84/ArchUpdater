from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from archupdater.application.aur_release_holds import apply_release_holds
from archupdater.application.update_session.protocol import (
    deserialize_update_plan_payload,
    serialize_update_plan,
)
from archupdater.application.update_session.step_backends import AurBackend
from archupdater.domain.aur_release_age import AurReleaseHoldReason, aur_release_hold
from archupdater.domain.enums import UpdateSource
from archupdater.domain.package_metadata import AurPackageMetadata
from archupdater.domain.packages import PackageUpdate, package_counter_snapshot
from archupdater.domain.update_plan import UpdatePlan, UpdatePlanItem


NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def _timestamp(hours_ago: float) -> int:
    return int((NOW - timedelta(hours=hours_ago)).timestamp())


def _aur_package(
    *,
    last_modified: int | None,
    dynamic: bool = False,
    name: str = "foo",
) -> PackageUpdate:
    return PackageUpdate(
        name=name,
        current_version="1-1",
        new_version="latest-commit" if dynamic else "2-1",
        source=UpdateSource.AUR,
        source_metadata=AurPackageMetadata(
            package_base=name,
            last_modified_timestamp=last_modified,
            dynamic_version=dynamic,
        ),
    )


class ReleaseHoldRuleTests(unittest.TestCase):
    def test_holds_updates_modified_within_the_delay(self) -> None:
        hold = aur_release_hold(_timestamp(10), delay_hours=72, now=NOW)

        self.assertIsNotNone(hold)
        self.assertIs(hold.reason, AurReleaseHoldReason.RECENTLY_PUBLISHED)
        self.assertEqual(hold.held_until, NOW + timedelta(hours=62))

    def test_releases_updates_older_than_the_delay(self) -> None:
        self.assertIsNone(aur_release_hold(_timestamp(72), delay_hours=72, now=NOW))
        self.assertIsNone(aur_release_hold(_timestamp(1), delay_hours=0, now=NOW))

    def test_missing_timestamp_is_held_with_its_own_reason(self) -> None:
        for value in (None, 0, -5):
            with self.subTest(value=value):
                hold = aur_release_hold(value, delay_hours=24, now=NOW)
                self.assertIs(hold.reason, AurReleaseHoldReason.UNKNOWN_PUBLICATION_TIME)
                self.assertIsNone(hold.held_until)


class ApplyReleaseHoldsTests(unittest.TestCase):
    def test_held_packages_stay_listed_but_are_not_selected(self) -> None:
        recent = _aur_package(last_modified=_timestamp(2), name="recent")
        old = _aur_package(last_modified=_timestamp(200), name="old")
        development = _aur_package(last_modified=_timestamp(1), dynamic=True, name="dev-git")

        apply_release_holds([recent, old, development], delay_hours=72, now=NOW, deselect_held=True)

        self.assertTrue(recent.held_back)
        self.assertFalse(recent.selected)
        self.assertIsNone(old.release_hold)
        self.assertTrue(old.selected)
        self.assertIsNone(development.release_hold)
        self.assertTrue(development.selected)
        self.assertEqual(package_counter_snapshot([recent, old, development]).aur_waiting, 1)

    def test_crossing_the_deadline_clears_the_hold(self) -> None:
        package = _aur_package(last_modified=_timestamp(70))
        apply_release_holds([package], delay_hours=72, now=NOW, deselect_held=True)
        self.assertTrue(package.held_back)

        apply_release_holds(
            [package], delay_hours=72, now=NOW + timedelta(hours=3), deselect_held=False
        )

        self.assertFalse(package.held_back)

    def test_override_is_kept_in_the_plan_as_zero_delay(self) -> None:
        held = _aur_package(last_modified=_timestamp(2))
        apply_release_holds([held], delay_hours=72, now=NOW, deselect_held=True)
        held.release_hold_overridden = True

        item = UpdatePlanItem.from_package(held)

        self.assertEqual(item.aur_release_delay_hours, 0)
        self.assertEqual(item.aur_last_modified, _timestamp(2))
        self.assertFalse(held.held_back)

    def test_disabled_delay_and_development_packages_are_not_enforced(self) -> None:
        package = _aur_package(last_modified=_timestamp(2))
        development = _aur_package(last_modified=_timestamp(2), dynamic=True, name="dev-git")
        apply_release_holds([package, development], delay_hours=0, now=NOW, deselect_held=True)

        for candidate in (package, development):
            item = UpdatePlanItem.from_package(candidate)
            self.assertIsNone(item.aur_release_delay_hours)
            self.assertIsNone(item.aur_last_modified)


class ReleaseAgePlanProtocolTests(unittest.TestCase):
    def test_round_trips_release_age_fields(self) -> None:
        package = _aur_package(last_modified=_timestamp(100))
        apply_release_holds([package], delay_hours=72, now=NOW, deselect_held=True)
        plan = UpdatePlan([UpdatePlanItem.from_package(package)])

        restored = deserialize_update_plan_payload(serialize_update_plan(plan))

        self.assertEqual(restored.items[0].aur_release_delay_hours, 72)
        self.assertEqual(restored.items[0].aur_last_modified, _timestamp(100))

    def test_rejects_release_age_fields_outside_aur_items(self) -> None:
        payload = serialize_update_plan(
            UpdatePlan(
                [UpdatePlanItem(UpdateSource.SYSTEM, "linux", expected_version="6.0-1")]
            )
        )
        payload["items"][0]["aur_release_delay_hours"] = 72
        with self.assertRaises(ValueError):
            deserialize_update_plan_payload(payload)


class BatchReleaseRecheckTests(unittest.TestCase):
    def _reason(self, item: UpdatePlanItem, current: int | None) -> str | None:
        context = SimpleNamespace(
            service=SimpleNamespace(aur_last_modified=lambda _name: current),
            translate=lambda text: text,
        )
        return AurBackend()._release_hold_reason(context, item, "foo")

    def _item(self, *, last_modified: int | None, delay: int | None) -> UpdatePlanItem:
        return UpdatePlanItem(
            UpdateSource.AUR,
            "foo",
            package_name="foo",
            package_base="foo",
            expected_version="2-1",
            current_version="1-1",
            aur_last_modified=last_modified,
            aur_release_delay_hours=delay,
        )

    def test_package_changed_since_the_check_is_held(self) -> None:
        old = int((datetime.now(timezone.utc) - timedelta(days=10)).timestamp())
        reason = self._reason(self._item(last_modified=old, delay=72), old + 60)

        self.assertIn("changed on the AUR after the last check", reason or "")

    def test_unchanged_old_package_proceeds(self) -> None:
        old = int((datetime.now(timezone.utc) - timedelta(days=10)).timestamp())

        self.assertIsNone(self._reason(self._item(last_modified=old, delay=72), old))

    def test_recent_package_is_held_again_and_override_installs(self) -> None:
        recent = int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp())

        held = self._reason(self._item(last_modified=recent, delay=72), recent)
        overridden = self._reason(self._item(last_modified=recent, delay=0), recent)

        self.assertIn("published recently", held or "")
        self.assertIsNone(overridden)

    def test_unknown_publication_time_holds_unless_overridden(self) -> None:
        self.assertIsNotNone(self._reason(self._item(last_modified=None, delay=72), None))
        self.assertIsNone(self._reason(self._item(last_modified=None, delay=0), None))
        self.assertIsNone(self._reason(self._item(last_modified=None, delay=None), None))


if __name__ == "__main__":
    unittest.main()
