#!/usr/bin/env python3
"""Audit a Living Pipeline Stack JSON manifest for commercial license and pin hygiene.

Pure Python standard library (argparse, datetime, hashlib, json, pathlib, re, sys).
All refusals exit 4 with ``ANDON: ...`` so checks survive ``python -O``:
- Enforces commercial-clean SPDX allowlist across code, weights, and research repos.
- Refuses non-commercial licenses (CC-BY-NC-4.0, SLEAP-Modified-BSD3-NonCommercial, etc.)
  unless explicitly quarantined under ``status="blocked"`` or ``isolation="blocked"``.
- Refuses any repo or checkpoint carrying GPL lineage (``gpl3-subtree:*``,
  ``gpl3-lineage:*``, ``GPL-*``) if marked ``isolation="in_process"`` instead of
  ``os_subprocess_only``, ``eval_candidate``, or ``blocked``.
- Enforces 40-char hex Hugging Face revision / git commit pins and 64-char hex SHA-256
  file digests, optional ``--verify-disk`` / ``--verify-hashes``, and ``re_audit_due``
  staleness checks (``--as-of YYYY-MM-DD``).
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

COMMERCIAL_CLEAN_SPDX = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CC0-1.0",
        "ISC",
        "CC-BY-4.0",
        "OpenRAIL++",
        "MIT-CMU",
        "Zlib",
    }
)

CONDITIONAL_TRACKED_SPDX = frozenset(
    {
        "Meta-DINOv3-License",
        "NVIDIA-Open-Model-License",
    }
)

DENIED_NON_COMMERCIAL_OR_COPYLEFT_SPDX = frozenset(
    {
        "CC-BY-NC-4.0",
        "CC-BY-NC-SA-4.0",
        "CC-BY-NC-3.0",
        "CC-BY-NC-2.0",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "GPL-2.0-only",
        "LGPL-3.0-only",
        "SLEAP-Modified-BSD3-NonCommercial",
        "stabilityai-ai-community",
        "tencent-hunyuan-community",
    }
)

REQUIRED_TOP_KEYS = (
    "schema_version",
    "updated_at",
    "owner_policy",
    "hf_checkpoints",
    "local_checkpoints",
    "research_repos",
    "toolchains",
    "dependabot_sync",
    "audit_gates",
    "dogfood_findings",
)

VALID_ISOLATIONS = ("in_process", "os_subprocess_only", "blocked", "eval_candidate")


class _AndonExit(SystemExit):
    """SystemExit(4) carrying refusal text and optional env drift details."""

    def __init__(self, msg: str, *, env_drift: list[dict[str, Any]] | None = None) -> None:
        super().__init__(4)
        self.andon_message = msg
        self.env_drift = list(env_drift or [])


def _andon(msg: str, *, env_drift: list[dict[str, Any]] | None = None) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise _AndonExit(msg, env_drift=env_drift)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _write_text_atomic(out_p: Path, text: str) -> None:
    tmp_path: str | None = None
    try:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="ascii",
            newline="\n",
            dir=str(out_p.parent),
            prefix=f".{out_p.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            fh.write(text)
            fh.flush()
        os.replace(tmp_path, out_p)
    except OSError as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        _andon(f"failed to write {out_p}: {exc}; check directory permissions and disk space")


def _require_list(val: Any, label: str) -> list[Any]:
    if not isinstance(val, list):
        _andon(f"{label} must be a JSON list; fix the manifest schema")
    return val


def _require_dict(val: Any, label: str) -> dict[str, Any]:
    if not isinstance(val, dict):
        _andon(f"{label} must be a JSON object; fix the manifest schema")
    return val


def _optional_list(val: Any, label: str) -> list[Any]:
    if val is None:
        return []
    if not isinstance(val, list):
        _andon(f"{label} must be a JSON list; fix the manifest schema")
    return val


def _optional_str_list(val: Any, label: str) -> list[str]:
    items = _optional_list(val, label)
    out: list[str] = []
    for item in items:
        if not isinstance(item, str):
            _andon(f"{label} items must be strings; fix the manifest schema")
        out.append(item)
    return out


def _is_non_commercial_or_denied(spdx: str, manifest_denied: set[str]) -> bool:
    if spdx in DENIED_NON_COMMERCIAL_OR_COPYLEFT_SPDX or spdx in manifest_denied:
        return True
    up = spdx.upper()
    if "NONCOMMERCIAL" in up or "-NC-" in up or up.endswith("-NC"):
        return True
    return False


def _has_gpl_marker(spdx: str, flags: list[str]) -> bool:
    up = spdx.upper()
    if "GPL" in up:
        return True
    return any("gpl" in str(fl).lower() for fl in flags)


def _probe_git_head(repo_dir: Path, timeout: int = 15) -> tuple[str | None, str | None]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        return None, err
    return proc.stdout.strip(), None


def _normalize_pin_version(pin: str) -> str:
    s = pin.strip()
    if s.startswith("=="):
        return s[2:].strip()
    return s


def validate_manifest(
    doc: dict[str, Any],
    *,
    as_of: date | None = None,
    verify_disk: bool = False,
    verify_hashes: bool = False,
    check_env: bool = False,
    strict_env: bool = False,
) -> dict[str, Any]:
    """Audit a parsed PIPELINE_STACK manifest dictionary; halts via exit 4 on policy breach."""
    if not isinstance(doc, dict):
        _andon("manifest root must be a JSON object; fix the JSON root in --manifest")
    missing = [k for k in REQUIRED_TOP_KEYS if k not in doc]
    if missing:
        _andon(
            f"manifest missing required keys: {', '.join(missing)}; "
            f"add the missing top-level sections to the manifest"
        )
    if doc["schema_version"] != "1.0.0":
        _andon(
            f"unsupported schema_version={doc['schema_version']!r} (expected '1.0.0'); "
            f"update schema_version to '1.0.0'"
        )

    now_date = as_of or datetime.now(timezone.utc).date()
    policy = _require_dict(doc["owner_policy"], "owner_policy")
    hf_checkpoints = _require_list(doc["hf_checkpoints"], "hf_checkpoints")
    local_checkpoints = _require_list(doc["local_checkpoints"], "local_checkpoints")
    research_repos = _require_list(doc["research_repos"], "research_repos")
    toolchains = _require_list(doc["toolchains"], "toolchains")
    dogfood_findings = _require_list(doc["dogfood_findings"], "dogfood_findings")
    gates = _require_dict(doc["audit_gates"], "audit_gates")
    dep_sync = _require_dict(doc["dependabot_sync"], "dependabot_sync")

    manifest_allowed = set(_optional_str_list(policy.get("allowed_spdx"), "owner_policy.allowed_spdx"))
    manifest_conditional = set(
        _optional_str_list(policy.get("conditional_tracked_spdx"), "owner_policy.conditional_tracked_spdx")
    )
    manifest_denied = set(_optional_str_list(policy.get("denied_spdx"), "owner_policy.denied_spdx"))
    denied_territories = set(
        _optional_str_list(policy.get("territorial_exclusions"), "owner_policy.territorial_exclusions")
    )

    bad_policy_allow = [
        s
        for s in (manifest_allowed | manifest_conditional)
        if _is_non_commercial_or_denied(str(s), manifest_denied)
        or str(s) not in (COMMERCIAL_CLEAN_SPDX | CONDITIONAL_TRACKED_SPDX)
    ]
    if bad_policy_allow:
        _andon(
            f"owner_policy allowlist includes non-clean or unapproved SPDX: "
            f"{sorted(bad_policy_allow)}; remove denied/unapproved SPDX IDs from owner_policy"
        )

    effective_allowed = (
        (manifest_allowed & COMMERCIAL_CLEAN_SPDX)
        if manifest_allowed
        else set(COMMERCIAL_CLEAN_SPDX)
    )
    effective_conditional = manifest_conditional & CONDITIONAL_TRACKED_SPDX

    if policy.get("require_separate_code_and_weights_audit") is not True:
        _andon(
            "owner_policy.require_separate_code_and_weights_audit must be true; "
            "set require_separate_code_and_weights_audit=true in owner_policy"
        )
    gpl_mode = policy.get("gpl_isolation_mode")
    if gpl_mode not in ("os_subprocess_only", "banned"):
        _andon(
            "owner_policy.gpl_isolation_mode must be 'os_subprocess_only' or 'banned'; "
            "set gpl_isolation_mode to 'os_subprocess_only' or 'banned'"
        )

    warnings: list[str] = []
    checked_disk_files = 0
    skipped_no_local_path = 0

    def _check_active_spdx(label: str, spdx: str, commercial_ok: bool) -> None:
        if _is_non_commercial_or_denied(spdx, manifest_denied):
            _andon(
                f"{label} carries non-commercial or denied SPDX {spdx!r} "
                f"without isolation='blocked' / status='blocked'; "
                f"set isolation='blocked' or status='blocked' and commercial_ok=false"
            )
        if not commercial_ok:
            _andon(
                f"{label} is active without commercial_ok=true (spdx={spdx!r}); "
                f"set commercial_ok=true after license review or quarantine with status='blocked'"
            )
        if spdx not in effective_allowed and spdx not in effective_conditional:
            _andon(
                f"{label} uses unapproved SPDX {spdx!r} "
                f"(not in commercial-clean allowlist); "
                f"replace with an approved license or set isolation='blocked'"
            )

    def _check_reaudit(label: str, due_str: str) -> None:
        try:
            due = date.fromisoformat(due_str)
        except ValueError:
            _andon(f"{label} has invalid ISO date re_audit_due={due_str!r}; use YYYY-MM-DD")
            return
        if due < now_date:
            msg = (
                f"{label} re_audit_due={due_str} expired before {now_date.isoformat()}; "
                f"re-audit entry and bump re_audit_due (or pass --as-of YYYY-MM-DD)"
            )
            if gates.get("on_expired_reaudit") == "exit_4_andon":
                _andon(msg)
            warnings.append(msg)

    active_hf = 0
    blocked_hf = 0
    for idx, item in enumerate(hf_checkpoints):
        _require_dict(item, f"hf_checkpoints[{idx}]")
        cid = str(item.get("id", "<unnamed>"))
        rev = str(item.get("revision", ""))
        if not HEX40_RE.match(rev):
            _andon(
                f"hf_checkpoints[{cid}] revision={rev!r} is not a 40-hex commit SHA; "
                f"pin the full 40-char commit hash"
            )
        comm_ok = bool(item.get("commercial_ok"))
        status = str(item.get("status", "active"))
        isolation = str(item.get("isolation", "os_subprocess_only"))
        flags = _optional_str_list(
            item.get("dependency_flags"), f"hf_checkpoints[{cid}].dependency_flags"
        )

        if status == "blocked" or isolation == "blocked":
            blocked_hf += 1
            if comm_ok:
                _andon(
                    f"hf_checkpoints[{cid}] blocked entry cannot set commercial_ok=true; "
                    f"set commercial_ok=false"
                )
            continue

        if _has_gpl_marker(str(item.get("license_code", "")), flags) and isolation == "in_process":
            _andon(
                f"hf_checkpoints[{cid}] carries GPL lineage {flags} "
                f"and MUST NOT run in_process; set isolation='os_subprocess_only' or 'blocked'"
            )

        active_hf += 1
        _check_active_spdx(
            f"hf_checkpoints[{cid}].license_code",
            str(item.get("license_code", "")),
            comm_ok,
        )
        _check_active_spdx(
            f"hf_checkpoints[{cid}].license_weights",
            str(item.get("license_weights", "")),
            comm_ok,
        )
        t_flags = set(
            _optional_str_list(item.get("territorial_flags"), f"hf_checkpoints[{cid}].territorial_flags")
        )
        overlap = t_flags & denied_territories
        if overlap:
            _andon(
                f"hf_checkpoints[{cid}] has prohibited territorial exclusions: "
                f"{sorted(overlap)}; set status='blocked' or remove the checkpoint"
            )
        files = _optional_list(item.get("files"), f"hf_checkpoints[{cid}].files")
        if not files:
            _andon(
                f"hf_checkpoints[{cid}] must pin at least one file SHA-256; "
                f"add file entries with 64-hex sha256 digests"
            )
        for f_idx, fobj in enumerate(files):
            _require_dict(fobj, f"hf_checkpoints[{cid}].files[{f_idx}]")
            digest = str(fobj.get("sha256", ""))
            if not HEX64_RE.match(digest):
                _andon(
                    f"hf_checkpoints[{cid}] file {fobj.get('path')!r} missing 64-hex sha256; "
                    f"compute and pin its 64-hex SHA-256 digest"
                )
            disk_path = fobj.get("local_path")
            if verify_disk or verify_hashes:
                if not disk_path:
                    skipped_no_local_path += 1
                else:
                    p = Path(str(disk_path))
                    if not p.is_file():
                        _andon(
                            f"hf_checkpoints[{cid}] missing local file: {p}; "
                            f"download the pinned file or update local_path"
                        )
                    if verify_hashes:
                        try:
                            got = _sha256_file(p)
                        except OSError as exc:
                            _andon(
                                f"hf_checkpoints[{cid}] unreadable local file {p}: {exc}; "
                                f"check file permissions"
                            )
                        if got != digest:
                            _andon(
                                f"hf_checkpoints[{cid}] sha256 mismatch on {p}: {got} != {digest}; "
                                f"re-download from the pinned revision or update the digest after review"
                            )
                    checked_disk_files += 1
        _check_reaudit(f"hf_checkpoints[{cid}]", str(item.get("re_audit_due", "")))

    active_local = 0
    blocked_local = 0
    for idx, lckpt in enumerate(local_checkpoints):
        _require_dict(lckpt, f"local_checkpoints[{idx}]")
        lid = str(lckpt.get("id", "<unnamed>"))
        status = str(lckpt.get("status", "active"))
        isolation = str(lckpt.get("isolation", "os_subprocess_only"))
        comm_ok = bool(lckpt.get("commercial_ok"))
        if status == "blocked" or isolation == "blocked":
            blocked_local += 1
            if comm_ok:
                _andon(
                    f"local_checkpoints[{lid}] blocked entry cannot set commercial_ok=true; "
                    f"set commercial_ok=false"
                )
            continue
        active_local += 1
        digest = str(lckpt.get("sha256", ""))
        if not HEX64_RE.match(digest):
            _andon(
                f"local_checkpoints[{lid}] sha256={digest!r} is not 64-hex; "
                f"compute and pin its 64-hex SHA-256 digest"
            )
        _check_active_spdx(
            f"local_checkpoints[{lid}].license_weights",
            str(lckpt.get("license_weights", "")),
            comm_ok,
        )
        _check_reaudit(f"local_checkpoints[{lid}]", str(lckpt.get("re_audit_due", "")))
        if verify_disk or verify_hashes:
            lpath = lckpt.get("local_path")
            if not lpath:
                skipped_no_local_path += 1
            else:
                p = Path(str(lpath))
                if not p.is_file():
                    _andon(
                        f"local_checkpoints[{lid}] missing local file: {p}; "
                        f"restore the file or update local_path"
                    )
                if verify_hashes:
                    try:
                        got = _sha256_file(p)
                    except OSError as exc:
                        _andon(
                            f"local_checkpoints[{lid}] unreadable local file {p}: {exc}; "
                            f"check file permissions"
                        )
                    if got != digest:
                        _andon(
                            f"local_checkpoints[{lid}] sha256 mismatch on {p}: {got} != {digest}; "
                            f"re-download the artifact or update the digest after review"
                        )
                checked_disk_files += 1

    if (verify_disk or verify_hashes) and skipped_no_local_path > 0:
        warnings.append(
            f"{skipped_no_local_path} active checkpoint file(s) lacked local_path and were "
            f"skipped during disk/hash audit ({checked_disk_files} checked); "
            f"add local_path to cover all pinned files"
        )

    for idx, repo in enumerate(research_repos):
        _require_dict(repo, f"research_repos[{idx}]")
        rid = str(repo.get("id", "<unnamed>"))
        isolation = str(repo.get("isolation", ""))
        if isolation not in VALID_ISOLATIONS:
            _andon(
                f"research_repos[{rid}] invalid isolation={isolation!r}; "
                f"expected one of {', '.join(VALID_ISOLATIONS)}"
            )

        spdx = str(repo.get("spdx", ""))
        flags = [
            str(f)
            for f in _optional_list(repo.get("dependency_flags"), f"research_repos[{rid}].dependency_flags")
        ]

        if isolation == "blocked":
            if repo.get("re_audit_due"):
                _check_reaudit(f"research_repos[{rid}]", str(repo["re_audit_due"]))
            continue

        has_gpl = _has_gpl_marker(spdx, flags)
        if has_gpl:
            if gpl_mode == "banned":
                _andon(
                    f"research_repos[{rid}] carries GPL lineage ({spdx!r}, {flags}) "
                    f"while gpl_isolation_mode='banned'; set isolation='blocked' or "
                    f"allow gpl_isolation_mode='os_subprocess_only'"
                )
            if isolation == "in_process":
                _andon(
                    f"research_repos[{rid}] carries GPL lineage ({spdx!r}, {flags}) "
                    f"and MUST NOT run in_process (require os_subprocess_only, eval_candidate, or blocked)"
                )

        if _is_non_commercial_or_denied(spdx, manifest_denied):
            _andon(
                f"research_repos[{rid}] carries non-commercial or denied SPDX {spdx!r} "
                f"with isolation={isolation!r} (must be 'blocked')"
            )
        if spdx not in effective_allowed and spdx not in effective_conditional:
            _andon(
                f"research_repos[{rid}] uses unapproved SPDX {spdx!r} "
                f"(not in commercial-clean allowlist); replace with an approved SPDX or set isolation='blocked'"
            )

        if isolation != "eval_candidate":
            sha = str(repo.get("head_sha", ""))
            if not HEX40_RE.match(sha):
                _andon(
                    f"research_repos[{rid}] head_sha={sha!r} is not a 40-hex commit SHA; "
                    f"pin the full 40-char git commit hash"
                )

        if repo.get("re_audit_due"):
            _check_reaudit(f"research_repos[{rid}]", str(repo["re_audit_due"]))
        if verify_disk and repo.get("local_repo"):
            rp = Path(str(repo["local_repo"]))
            if not rp.is_dir():
                _andon(
                    f"research_repos[{rid}] missing local_repo dir: {rp}; "
                    f"clone the repository or update local_repo"
                )

    dep_repos = _optional_list(dep_sync.get("repos"), "dependabot_sync.repos")
    for idx, drepo in enumerate(dep_repos):
        _require_dict(drepo, f"dependabot_sync.repos[{idx}]")
        slug = str(drepo.get("slug", "<unnamed>"))
        if verify_disk and drepo.get("local_root") and drepo.get("config_path"):
            cfg_p = Path(str(drepo["local_root"])) / str(drepo["config_path"])
            if not cfg_p.is_file():
                _andon(
                    f"dependabot_sync[{slug}] missing {cfg_p}; "
                    f"restore the dependabot config or update local_root/config_path"
                )

    for idx, tc in enumerate(toolchains):
        _require_dict(tc, f"toolchains[{idx}]")
        raw_name = tc.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            _andon(
                f"toolchains[{idx}] missing non-empty string 'name'; "
                f"set a non-empty string name for every toolchain entry"
            )
        tname = raw_name.strip()
        raw_pin = tc.get("version_pin")
        if not isinstance(raw_pin, str) or not raw_pin.strip():
            _andon(
                f"toolchains[{tname}] missing non-empty string 'version_pin'; "
                f"pin an explicit version_pin string"
            )
        if "python_package" in tc and tc["python_package"] is not None:
            if not isinstance(tc["python_package"], str) or not tc["python_package"].strip():
                _andon(
                    f"toolchains[{tname}].python_package must be a non-empty string; "
                    f"fix or remove python_package"
                )
        if tc.get("spdx") is not None:
            tc_spdx = str(tc["spdx"]).strip()
            tc_status = str(tc.get("status", "active"))
            tc_iso = str(tc.get("isolation", "os_subprocess_only"))
            if tc_status != "blocked" and tc_iso != "blocked":
                _check_active_spdx(
                    f"toolchains[{tname}].spdx",
                    tc_spdx,
                    bool(tc.get("commercial_ok", True)),
                )
        if tc.get("re_audit_due"):
            _check_reaudit(f"toolchains[{tname}]", str(tc["re_audit_due"]))

    env_drift: list[dict[str, Any]] = []
    if check_env or strict_env:
        for repo in research_repos:
            rid = str(repo.get("id", "<unnamed>"))
            isolation = str(repo.get("isolation", ""))
            if isolation == "blocked":
                continue
            local_repo = repo.get("local_repo")
            expected_sha = str(repo.get("head_sha", "")).strip()
            if local_repo and Path(str(local_repo)).is_dir() and expected_sha:
                rp = Path(str(local_repo))
                actual_sha, git_err = _probe_git_head(rp)
                if git_err is not None:
                    env_drift.append(
                        {
                            "kind": "git_head",
                            "section": "research_repos",
                            "id": rid,
                            "local_repo": str(rp),
                            "expected": expected_sha,
                            "actual": None,
                            "status": "unreadable",
                            "detail": git_err,
                        }
                    )
                    warnings.append(
                        f"env_drift: research_repos[{rid}] git HEAD unreadable at {rp}: {git_err}"
                    )
                elif actual_sha != expected_sha:
                    env_drift.append(
                        {
                            "kind": "git_head",
                            "section": "research_repos",
                            "id": rid,
                            "local_repo": str(rp),
                            "expected": expected_sha,
                            "actual": actual_sha,
                            "status": "drifted",
                        }
                    )
                    warnings.append(
                        f"env_drift: research_repos[{rid}] HEAD {actual_sha} != pinned {expected_sha}"
                    )

        for tc in toolchains:
            tname = str(tc["name"]).strip()
            pin = str(tc["version_pin"]).strip()
            norm_pin = _normalize_pin_version(pin)
            explicit_pkg = tc.get("python_package")
            pkg_name = str(explicit_pkg).strip() if explicit_pkg else tname
            try:
                actual_ver = importlib.metadata.version(pkg_name)
            except importlib.metadata.PackageNotFoundError:
                if explicit_pkg:
                    env_drift.append(
                        {
                            "kind": "python_package",
                            "section": "toolchains",
                            "id": tname,
                            "package": pkg_name,
                            "expected": pin,
                            "actual": None,
                            "status": "missing",
                        }
                    )
                    warnings.append(
                        f"env_drift: toolchains[{tname}] python_package {pkg_name!r} "
                        f"not installed (pinned {pin})"
                    )
                continue
            if actual_ver != norm_pin:
                env_drift.append(
                    {
                        "kind": "python_package",
                        "section": "toolchains",
                        "id": tname,
                        "package": pkg_name,
                        "expected": pin,
                        "actual": actual_ver,
                        "status": "drifted",
                    }
                )
                warnings.append(
                    f"env_drift: toolchains[{tname}] package {pkg_name!r} "
                    f"version {actual_ver} != pinned {pin}"
                )

    if strict_env and env_drift:
        ids = ", ".join(str(d.get("id", "<unnamed>")) for d in env_drift[:6])
        _andon(
            f"env_drift detected ({len(env_drift)} item(s): {ids}) under --strict-env; "
            f"align local environment or update manifest pins",
            env_drift=env_drift,
        )

    return {
        "ok": True,
        "schema_version": doc["schema_version"],
        "as_of": now_date.isoformat(),
        "active_hf_checkpoints": active_hf,
        "blocked_hf_checkpoints": blocked_hf,
        "local_checkpoints": active_local,
        "blocked_local_checkpoints": blocked_local,
        "research_repos": len(research_repos),
        "toolchains": len(toolchains),
        "dependabot_repos": len(dep_repos),
        "dogfood_findings": len(dogfood_findings),
        "checked_disk_files": checked_disk_files,
        "skipped_no_local_path": skipped_no_local_path,
        "env_drift": env_drift,
        "warnings": warnings,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Audit a Living Pipeline Stack JSON manifest for commercial license and pin hygiene.",
        epilog="Exit codes: 0 (pass), 2 (CLI usage error), 4 (ANDON: policy refusal).",
    )
    ap.add_argument("--manifest", required=True, help="Path to PIPELINE_STACK.json manifest.")
    ap.add_argument(
        "--as-of",
        default=None,
        help="Optional YYYY-MM-DD reference date for re_audit_due staleness checks.",
    )
    ap.add_argument(
        "--verify-disk",
        action="store_true",
        help="Check that optional local_path / local_repo / dependabot paths exist on disk.",
    )
    ap.add_argument(
        "--verify-hashes",
        action="store_true",
        help="Re-compute SHA-256 digests for pinned files present on disk.",
    )
    ap.add_argument(
        "--check-env",
        action="store_true",
        help="Check installed python package versions and local git HEAD SHAs against manifest pins.",
    )
    ap.add_argument(
        "--strict-env",
        action="store_true",
        help="Refuse with exit 4 ANDON when --check-env detects environment drift.",
    )
    ap.add_argument("--json", action="store_true", help="Print JSON audit summary to stdout.")
    ap.add_argument("--json-out", default=None, help="Optional path to write JSON audit summary.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    try:
        mpath = Path(args.manifest)
        if not mpath.is_file():
            _andon(f"manifest not found: {mpath}; pass a valid path via --manifest")
        try:
            doc = json.loads(mpath.read_text(encoding="utf-8"))
        except Exception as exc:
            _andon(f"failed to parse {mpath}: {exc}; fix JSON syntax and re-run")

        as_of_date: date | None = None
        if args.as_of is not None:
            try:
                as_of_date = date.fromisoformat(str(args.as_of))
            except ValueError:
                _andon(f"invalid --as-of ISO date: {args.as_of!r} (expected YYYY-MM-DD)")

        summary = validate_manifest(
            doc,
            as_of=as_of_date,
            verify_disk=args.verify_disk,
            verify_hashes=args.verify_hashes,
            check_env=args.check_env,
            strict_env=args.strict_env,
        )
    except _AndonExit as exc:
        if args.json or args.json_out:
            refusal = {
                "ok": False,
                "exit_code": 4,
                "error": exc.andon_message,
                "violations": [{"code": "ANDON", "message": exc.andon_message}],
                "env_drift": exc.env_drift,
            }
            payload_text = json.dumps(refusal, indent=2, sort_keys=True) + "\n"
            if args.json_out:
                try:
                    _write_text_atomic(Path(args.json_out), payload_text)
                except _AndonExit:
                    pass
            if args.json:
                sys.stdout.write(payload_text)
        raise SystemExit(4) from None

    if args.json_out:
        _write_text_atomic(Path(args.json_out), json.dumps(summary, indent=2, sort_keys=True) + "\n")

    if args.json:
        if summary["skipped_no_local_path"] > 0:
            for w in summary["warnings"]:
                if "lacked local_path" in w:
                    sys.stderr.write(f"[warn] {w}\n")
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        for w in summary["warnings"]:
            sys.stderr.write(f"[warn] {w}\n")
        print(
            f"PIPELINE_STACK_OK active_hf={summary['active_hf_checkpoints']} "
            f"blocked_hf={summary['blocked_hf_checkpoints']} "
            f"local_ckpts={summary['local_checkpoints']} "
            f"repos={summary['research_repos']} "
            f"dependabot={summary['dependabot_repos']} "
            f"findings={summary['dogfood_findings']} "
            f"warnings={len(summary['warnings'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
