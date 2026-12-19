from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True, slots=True)
class AurReviewFile:
    path: str
    sha256: str
    size: int
    content: str
    executable: bool = False


@dataclass(frozen=True, slots=True)
class AurVcsSource:
    name: str
    url: str
    branch: str | None
    commit: str


@dataclass(frozen=True, slots=True)
class AurPreviousFile:
    """A build file as it was in the commit of the installed version."""

    path: str
    content: str


class AurReviewOutcome(str, Enum):
    ROUTINE = "routine"
    WORTH_A_LOOK = "worth_a_look"
    CAUTION = "caution"


class AurRiskSignal(str, Enum):
    SOURCE_DOMAIN_CHANGED = "source_domain_changed"
    UNVERIFIED_DOWNLOAD = "unverified_download"
    PIPED_DOWNLOAD = "piped_download"
    MAINTAINER_CHANGED = "maintainer_changed"
    NO_PREVIOUS_VERSION = "no_previous_version"


class AurReviewChange(str, Enum):
    NEW_DEPENDENCIES = "new_dependencies"
    INSTALL_SCRIPT_CHANGED = "install_script_changed"
    BUILD_STEPS_CHANGED = "build_steps_changed"
    FILES_ADDED_OR_REMOVED = "files_added_or_removed"


@dataclass(frozen=True, slots=True)
class AurReviewFinding:
    signal: AurRiskSignal
    path: str = ""
    line: int = 0
    detail: str = ""


@dataclass(frozen=True, slots=True)
class AurReviewAssessment:
    outcome: AurReviewOutcome
    findings: tuple[AurReviewFinding, ...] = ()
    changes: tuple[AurReviewChange, ...] = ()
    new_dependencies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AurPkgbuildReview:
    package_name: str
    package_base: str
    pkgbuild: str
    commit: str = ""
    digest: str = ""
    files: tuple[AurReviewFile, ...] = ()
    vcs_sources: tuple[AurVcsSource, ...] = ()
    preparation_id: str = ""
    previous_commit: str = ""
    previous_files: tuple[AurPreviousFile, ...] = ()
    assessment: AurReviewAssessment | None = None

    def rendered_content(self) -> str:
        metadata = [
            f"Commit: {self.commit or '-'}",
            f"Reviewed tree SHA-256: {self.digest or '-'}",
            "",
            "Tracked file manifest:",
        ]
        for reviewed_file in self.files:
            metadata.append(
                f"- {json.dumps(reviewed_file.path, ensure_ascii=True)}  "
                f"{reviewed_file.sha256}  "
                f"{reviewed_file.size} bytes  UTF-8 text  "
                f"mode={'0700' if reviewed_file.executable else '0600'}"
            )
        if self.vcs_sources:
            metadata.extend(("", "Approved VCS source commits:"))
            for source in self.vcs_sources:
                ref = source.branch or "HEAD"
                metadata.append(f"- {source.name}: {source.url} ({ref}) @ {source.commit}")

        sections = ["\n".join(metadata)]
        for reviewed_file in self.files:
            sections.append(
                f"===== PATH {json.dumps(reviewed_file.path, ensure_ascii=True)} =====\n"
                f"{reviewed_file.content}"
            )
        if not self.files:
            sections.append(f"===== PKGBUILD =====\n{self.pkgbuild}")
        return "\n\n".join(sections)


@dataclass(frozen=True, slots=True)
class AurInstallTarget:
    package_name: str
    package_base: str
    version: str
    current_version: str = ""
    dynamic_version: bool = False
