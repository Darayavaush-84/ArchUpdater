"""Deterministic checks of AUR build files against the installed version."""

from __future__ import annotations

import difflib
import re
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass

from archupdater.domain.aur import (
    AurPreviousFile,
    AurReviewAssessment,
    AurReviewChange,
    AurReviewFile,
    AurReviewFinding,
    AurReviewOutcome,
    AurRiskSignal,
)


_SRCINFO_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*=\s*(.*?)\s*$")
_VERSION_KEYS = frozenset({"pkgver", "pkgrel", "epoch"})
_CHECKSUM_KEY_RE = re.compile(r"^(?:md5|sha1|sha224|sha256|sha384|sha512|b2|ck)sums(?:_[A-Za-z0-9_]+)?$")
_SOURCE_KEY_RE = re.compile(r"^source(?:_[A-Za-z0-9_]+)?$")
_DEPENDENCY_KEY_RE = re.compile(r"^(?:make|check)?depends(?:_[A-Za-z0-9_]+)?$")
_PKGBUILD_VERSION_RE = re.compile(
    r"""\s*(?:pkgver|pkgrel|epoch)=(['"]?)[A-Za-z0-9._+~]+\1\s*"""
)
_CHECKSUM_LITERAL = r"""(?:[0-9a-fA-F]{8,128}|SKIP)"""
_CHECKSUM_TOKEN = rf"""(?:{_CHECKSUM_LITERAL}|'{_CHECKSUM_LITERAL}'|"{_CHECKSUM_LITERAL}")"""
_PKGBUILD_CHECKSUM_RE = re.compile(
    r"\s*(?:md5|sha1|sha224|sha256|sha384|sha512|b2|ck)sums(?:_[A-Za-z0-9_]+)?="
    rf"\(\s*{_CHECKSUM_TOKEN}(?:\s+{_CHECKSUM_TOKEN})*\s*\)\s*"
)
_PIPED_DOWNLOAD_RE = re.compile(
    r"""(?:\b(?:curl|wget|fetch)\b[^|\n]*\|\s*(?:sudo\s+)?(?:env\s+)?(?:ba|z|da|k|fi)?sh\b)"""
    r"""|(?:\b(?:ba|z|da|k)?sh\s+(?:-c\s+)?["']?\$\(\s*(?:curl|wget)\b)"""
    r"""|(?:\b(?:ba|z|da|k)?sh\s+<\(\s*(?:curl|wget)\b)"""
    r"""|(?:\b(?:curl|wget)\b[^|\n]*\|\s*(?:python[0-9.]*|perl|ruby|node)\b)"""
)
_VCS_PREFIXES = ("git+", "git://", "svn+", "svn://", "hg+", "bzr+", "fossil+")


@dataclass(frozen=True, slots=True)
class _Srcinfo:
    entries: tuple[tuple[str, str, int], ...]

    def values(self, key_re: re.Pattern[str]) -> list[tuple[str, str, int]]:
        return [entry for entry in self.entries if key_re.fullmatch(entry[0])]

    def first(self, key: str) -> str:
        return next((value for entry_key, value, _line in self.entries if entry_key == key), "")


def _parse_srcinfo(content: str) -> _Srcinfo:
    entries: list[tuple[str, str, int]] = []
    for number, line in enumerate(content.splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        match = _SRCINFO_LINE_RE.match(line)
        if match:
            entries.append((match.group(1), match.group(2), number))
    return _Srcinfo(tuple(entries))


def _source_url(entry: str) -> str:
    url = entry.split("::", 1)[1] if "::" in entry else entry
    for prefix in ("git+", "svn+", "hg+", "bzr+", "fossil+"):
        if url.startswith(prefix):
            url = url[len(prefix):]
    return url.split("#", 1)[0]


def _source_host(entry: str) -> str | None:
    url = _source_url(entry)
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https", "ftp", "git", "ssh", "svn"} or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    return host[4:] if host.startswith("www.") else host


def _is_vcs_source(entry: str) -> bool:
    url = entry.split("::", 1)[1] if "::" in entry else entry
    return url.startswith(_VCS_PREFIXES)


def _is_download(entry: str) -> bool:
    return _source_host(entry) is not None


def _unverified_sources(srcinfo: _Srcinfo) -> dict[str, int]:
    """Remote, non-VCS sources whose every checksum is SKIP, with their line."""
    sources: dict[str, list[tuple[str, int]]] = {}
    for key, value, line in srcinfo.values(_SOURCE_KEY_RE):
        sources.setdefault(key.removeprefix("source"), []).append((value, line))
    checksums: dict[str, list[tuple[str, str]]] = {}
    for key, value, _line in srcinfo.values(_CHECKSUM_KEY_RE):
        algorithm, _separator, suffix = key.partition("sums")
        checksums.setdefault(suffix, []).append((algorithm, value))
    unverified: dict[str, int] = {}
    for suffix, entries in sources.items():
        values_by_algorithm: dict[str, list[str]] = {}
        for algorithm, value in checksums.get(suffix, []):
            values_by_algorithm.setdefault(algorithm, []).append(value)
        if not values_by_algorithm:
            continue
        for index, (source, line) in enumerate(entries):
            if _is_vcs_source(source) or not _is_download(source):
                continue
            sums = [
                values[index]
                for values in values_by_algorithm.values()
                if index < len(values)
            ]
            if sums and all(value == "SKIP" for value in sums):
                unverified[_source_url(source)] = line
    return unverified


def _file_map(files: Iterable[AurReviewFile | AurPreviousFile]) -> dict[str, str]:
    return {item.path: item.content for item in files}


def _added_lines(old: str, new: str) -> list[tuple[int, str]]:
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    added: list[tuple[int, str]] = []
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag in {"replace", "insert"}:
            added.extend((index + 1, new_lines[index]) for index in range(j1, j2))
    return added


def _changed_lines(old: str, new: str) -> tuple[list[str], list[str]]:
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    removed: list[str] = []
    added: list[str] = []
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        removed.extend(old_lines[i1:i2])
        added.extend(new_lines[j1:j2])
    return removed, added


def _is_routine_pkgbuild_line(line: str) -> bool:
    return bool(
        not line.strip()
        or _PKGBUILD_VERSION_RE.fullmatch(line)
        or _PKGBUILD_CHECKSUM_RE.fullmatch(line)
    )


def _normalize_versions(line: str, versions: Iterable[str]) -> str:
    for version in sorted({value for value in versions if value}, key=len, reverse=True):
        line = line.replace(version, "\0version\0")
    return line


def _routine_srcinfo_change(old: str, new: str, versions: Iterable[str]) -> bool:
    removed, added = _changed_lines(old, new)
    versions = tuple(versions)

    def significant(lines: list[str]) -> list[str]:
        kept: list[str] = []
        for line in lines:
            match = _SRCINFO_LINE_RE.match(line)
            key = match.group(1) if match else ""
            if key in _VERSION_KEYS or _CHECKSUM_KEY_RE.fullmatch(key) or not line.strip():
                continue
            kept.append(_normalize_versions(line, versions) if _SOURCE_KEY_RE.fullmatch(key) else line)
        return kept

    return significant(removed) == significant(added)


def _version_tokens(srcinfo: _Srcinfo) -> list[str]:
    pkgver = srcinfo.first("pkgver")
    tokens = [pkgver] if pkgver else []
    # Upstream file names often use another separator, such as 1_2_3 for 1.2.3.
    if pkgver and "." in pkgver:
        tokens.extend((pkgver.replace(".", "_"), pkgver.replace(".", "-")))
    return tokens


def assess_review(
    files: tuple[AurReviewFile, ...],
    previous_files: tuple[AurPreviousFile, ...] | None,
    *,
    maintainer_changed: bool = False,
    previous_maintainer: str = "",
) -> AurReviewAssessment:
    """Classify an AUR update; ``previous_files`` is ``None`` without a previous version."""
    new_files = _file_map(files)
    new_srcinfo_text = new_files.get(".SRCINFO", "")
    new_srcinfo = _parse_srcinfo(new_srcinfo_text)
    findings: list[AurReviewFinding] = []
    changes: list[AurReviewChange] = []
    new_dependencies: list[str] = []

    old_files = _file_map(previous_files) if previous_files is not None else None
    old_srcinfo = _parse_srcinfo(old_files.get(".SRCINFO", "")) if old_files is not None else None

    if old_files is None:
        findings.append(AurReviewFinding(AurRiskSignal.NO_PREVIOUS_VERSION))
    if maintainer_changed:
        findings.append(
            AurReviewFinding(AurRiskSignal.MAINTAINER_CHANGED, detail=previous_maintainer)
        )

    if old_srcinfo is not None:
        old_hosts = {
            host
            for _key, value, _line in old_srcinfo.values(_SOURCE_KEY_RE)
            if (host := _source_host(value))
        }
        reported_hosts: set[str] = set()
        for _key, value, line in new_srcinfo.values(_SOURCE_KEY_RE):
            host = _source_host(value)
            if host and old_hosts and host not in old_hosts and host not in reported_hosts:
                reported_hosts.add(host)
                findings.append(
                    AurReviewFinding(
                        AurRiskSignal.SOURCE_DOMAIN_CHANGED,
                        path=".SRCINFO",
                        line=line,
                        detail=host,
                    )
                )

    old_unverified = _unverified_sources(old_srcinfo) if old_srcinfo is not None else {}
    for url, line in _unverified_sources(new_srcinfo).items():
        if url not in old_unverified:
            findings.append(
                AurReviewFinding(
                    AurRiskSignal.UNVERIFIED_DOWNLOAD,
                    path=".SRCINFO",
                    line=line,
                    detail=url,
                )
            )

    for path, content in sorted(new_files.items()):
        old_content = old_files.get(path, "") if old_files is not None else ""
        candidate_lines = (
            _added_lines(old_content, content)
            if old_files is not None
            else list(enumerate(content.splitlines(), start=1))
        )
        for number, line in candidate_lines:
            if line.lstrip().startswith("#"):
                continue
            if _PIPED_DOWNLOAD_RE.search(line):
                findings.append(
                    AurReviewFinding(
                        AurRiskSignal.PIPED_DOWNLOAD,
                        path=path,
                        line=number,
                        detail=line.strip()[:200],
                    )
                )

    if old_files is not None and old_srcinfo is not None:
        old_dependencies = {value for _key, value, _line in old_srcinfo.values(_DEPENDENCY_KEY_RE)}
        for _key, value, _line in new_srcinfo.values(_DEPENDENCY_KEY_RE):
            if value not in old_dependencies and value not in new_dependencies:
                new_dependencies.append(value)
        if new_dependencies:
            changes.append(AurReviewChange.NEW_DEPENDENCIES)
        if set(old_files) != set(new_files):
            changes.append(AurReviewChange.FILES_ADDED_OR_REMOVED)
        install_files = {
            value
            for srcinfo in (new_srcinfo, old_srcinfo)
            for key, value, _line in srcinfo.entries
            if key == "install"
        }
        if any(old_files.get(name) != new_files.get(name) for name in install_files) or (
            new_srcinfo.first("install") != old_srcinfo.first("install")
        ):
            changes.append(AurReviewChange.INSTALL_SCRIPT_CHANGED)
        versions = [*_version_tokens(old_srcinfo), *_version_tokens(new_srcinfo)]
        build_changed = False
        for path in sorted(set(old_files) | set(new_files)):
            old_content = old_files.get(path, "")
            new_content = new_files.get(path, "")
            if old_content == new_content or path in install_files:
                continue
            if path == "PKGBUILD":
                removed, added = _changed_lines(old_content, new_content)
                if not all(_is_routine_pkgbuild_line(line) for line in (*removed, *added)):
                    build_changed = True
            elif path == ".SRCINFO":
                if not _routine_srcinfo_change(old_content, new_content, versions):
                    build_changed = True
            elif path in old_files and path in new_files:
                build_changed = True
        if build_changed:
            changes.append(AurReviewChange.BUILD_STEPS_CHANGED)

    if findings:
        outcome = AurReviewOutcome.CAUTION
    elif changes:
        outcome = AurReviewOutcome.WORTH_A_LOOK
    else:
        outcome = AurReviewOutcome.ROUTINE
    return AurReviewAssessment(
        outcome=outcome,
        findings=tuple(findings),
        changes=tuple(changes),
        new_dependencies=tuple(new_dependencies),
    )


def srcinfo_version(content: str) -> str:
    """The full ``epoch:pkgver-pkgrel`` version declared by a ``.SRCINFO`` file."""
    srcinfo = _parse_srcinfo(content)
    pkgver = srcinfo.first("pkgver")
    pkgrel = srcinfo.first("pkgrel")
    epoch = srcinfo.first("epoch")
    if not pkgver or not pkgrel:
        return ""
    version = f"{pkgver}-{pkgrel}"
    return f"{epoch}:{version}" if epoch and epoch != "0" else version
