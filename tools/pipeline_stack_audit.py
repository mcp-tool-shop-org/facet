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
import json
from pathlib import Path
import re
import sys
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


def _andon(msg: str) -> None:
    sys.stderr.write(f"ANDON: {msg}\n")
    raise SystemExit(4)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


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


def validate_manifest(
    doc: dict[str, Any],
    *,
    as_of: date | None = None,
    verify_disk: bool = False,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    """Audit a parsed PIPELINE_STACK manifest dictionary; halts via exit 4 on policy breach."""
    if not isinstance(doc, dict):
        _andon("manifest root must be a JSON object")
    missing = [k for k in REQUIRED_TOP_KEYS if k not in doc]
    if missing:
        _andon(f"manifest missing required keys: {', '.join(missing)}")
    if doc["schema_version"] != "1.0.0":
        _andon(f"unsupported schema_version={doc['schema_version']!r} (expected '1.0.0')")

    now_date = as_of or datetime.now(timezone.utc).date()
    policy = doc["owner_policy"]
    if not isinstance(policy, dict):
        _andon("owner_policy must be a JSON object")

    manifest_allowed = set(policy.get("allowed_spdx") or [])
    manifest_conditional = set(policy.get("conditional_tracked_spdx") or [])
    manifest_denied = set(policy.get("denied_spdx") or [])
    denied_territories = set(policy.get("territorial_exclusions") or [])

    bad_policy_allow = [
        s
        for s in (manifest_allowed | manifest_conditional)
        if _is_non_commercial_or_denied(str(s), manifest_denied)
        or str(s) not in (COMMERCIAL_CLEAN_SPDX | CONDITIONAL_TRACKED_SPDX)
    ]
    if bad_policy_allow:
        _andon(
            f"owner_policy allowlist includes non-clean or unapproved SPDX: "
            f"{sorted(bad_policy_allow)}"
        )

    effective_allowed = (
        (manifest_allowed & COMMERCIAL_CLEAN_SPDX)
        if manifest_allowed
        else set(COMMERCIAL_CLEAN_SPDX)
    )
    effective_conditional = manifest_conditional & CONDITIONAL_TRACKED_SPDX

    if policy.get("require_separate_code_and_weights_audit") is not True:
        _andon("owner_policy.require_separate_code_and_weights_audit must be true")
    gpl_mode = policy.get("gpl_isolation_mode")
    if gpl_mode not in ("os_subprocess_only", "banned"):
        _andon("owner_policy.gpl_isolation_mode must be 'os_subprocess_only' or 'banned'")

    gates = doc["audit_gates"] if isinstance(doc["audit_gates"], dict) else {}
    warnings: list[str] = []

    def _check_active_spdx(label: str, spdx: str, commercial_ok: bool) -> None:
        if _is_non_commercial_or_denied(spdx, manifest_denied):
            _andon(
                f"{label} carries non-commercial or denied SPDX {spdx!r} "
                f"without isolation='blocked' / status='blocked'"
            )
        if not commercial_ok:
            _andon(f"{label} is active without commercial_ok=true (spdx={spdx!r})")
        if spdx not in effective_allowed and spdx not in effective_conditional:
            _andon(
                f"{label} uses unapproved SPDX {spdx!r} "
                f"(not in commercial-clean allowlist)"
            )

    def _check_reaudit(label: str, due_str: str) -> None:
        try:
            due = date.fromisoformat(due_str)
        except ValueError:
            _andon(f"{label} has invalid ISO date re_audit_due={due_str!r}")
            return
        if due < now_date:
            msg = f"{label} re_audit_due={due_str} expired before {now_date.isoformat()}"
            if gates.get("on_expired_reaudit") == "exit_4_andon":
                _andon(msg)
            warnings.append(msg)

    active_hf = 0
    blocked_hf = 0
    for item in doc["hf_checkpoints"]:
        cid = str(item.get("id", "<unnamed>"))
        rev = str(item.get("revision", ""))
        if not HEX40_RE.match(rev):
            _andon(f"hf_checkpoints[{cid}] revision={rev!r} is not a 40-hex commit SHA")
        comm_ok = bool(item.get("commercial_ok"))
        status = str(item.get("status", "active"))
        isolation = str(item.get("isolation", "os_subprocess_only"))
        flags = [str(f) for f in (item.get("dependency_flags") or [])]

        if status == "blocked" or isolation == "blocked":
            blocked_hf += 1
            if comm_ok:
                _andon(f"hf_checkpoints[{cid}] blocked entry cannot set commercial_ok=true")
            continue

        if _has_gpl_marker(str(item.get("license_code", "")), flags) and isolation == "in_process":
            _andon(
                f"hf_checkpoints[{cid}] carries GPL lineage {flags} "
                f"and MUST NOT run in_process"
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
        t_flags = set(item.get("territorial_flags") or [])
        overlap = t_flags & denied_territories
        if overlap:
            _andon(
                f"hf_checkpoints[{cid}] has prohibited territorial exclusions: "
                f"{sorted(overlap)}"
            )
        files = item.get("files") or []
        if not files:
            _andon(f"hf_checkpoints[{cid}] must pin at least one file SHA-256")
        for fobj in files:
            digest = str(fobj.get("sha256", ""))
            if not HEX64_RE.match(digest):
                _andon(f"hf_checkpoints[{cid}] file {fobj.get('path')!r} missing 64-hex sha256")
            disk_path = fobj.get("local_path")
            if (verify_disk or verify_hashes) and disk_path:
                p = Path(disk_path)
                if not p.is_file():
                    _andon(f"hf_checkpoints[{cid}] missing local file: {p}")
                if verify_hashes:
                    got = _sha256_file(p)
                    if got != digest:
                        _andon(f"hf_checkpoints[{cid}] sha256 mismatch on {p}: {got} != {digest}")
        _check_reaudit(f"hf_checkpoints[{cid}]", str(item.get("re_audit_due", "")))

    active_local = 0
    blocked_local = 0
    for lckpt in doc["local_checkpoints"]:
        lid = str(lckpt.get("id", "<unnamed>"))
        status = str(lckpt.get("status", "active"))
        isolation = str(lckpt.get("isolation", "os_subprocess_only"))
        comm_ok = bool(lckpt.get("commercial_ok"))
        if status == "blocked" or isolation == "blocked":
            blocked_local += 1
            if comm_ok:
                _andon(f"local_checkpoints[{lid}] blocked entry cannot set commercial_ok=true")
            continue
        active_local += 1
        digest = str(lckpt.get("sha256", ""))
        if not HEX64_RE.match(digest):
            _andon(f"local_checkpoints[{lid}] sha256={digest!r} is not 64-hex")
        _check_active_spdx(
            f"local_checkpoints[{lid}].license_weights",
            str(lckpt.get("license_weights", "")),
            comm_ok,
        )
        _check_reaudit(f"local_checkpoints[{lid}]", str(lckpt.get("re_audit_due", "")))
        if (verify_disk or verify_hashes) and lckpt.get("local_path"):
            p = Path(lckpt["local_path"])
            if not p.is_file():
                _andon(f"local_checkpoints[{lid}] missing local file: {p}")
            if verify_hashes:
                got = _sha256_file(p)
                if got != digest:
                    _andon(f"local_checkpoints[{lid}] sha256 mismatch on {p}: {got} != {digest}")

    for repo in doc["research_repos"]:
        rid = str(repo.get("id", "<unnamed>"))
        isolation = str(repo.get("isolation", ""))
        if isolation not in VALID_ISOLATIONS:
            _andon(f"research_repos[{rid}] invalid isolation={isolation!r}")

        spdx = str(repo.get("spdx", ""))
        flags = [str(f) for f in (repo.get("dependency_flags") or [])]

        if isolation == "blocked":
            if repo.get("re_audit_due"):
                _check_reaudit(f"research_repos[{rid}]", str(repo["re_audit_due"]))
            continue

        has_gpl = _has_gpl_marker(spdx, flags)
        if has_gpl:
            if gpl_mode == "banned":
                _andon(
                    f"research_repos[{rid}] carries GPL lineage ({spdx!r}, {flags}) "
                    f"while gpl_isolation_mode='banned'"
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
                f"(not in commercial-clean allowlist)"
            )

        if isolation != "eval_candidate":
            sha = str(repo.get("head_sha", ""))
            if not HEX40_RE.match(sha):
                _andon(f"research_repos[{rid}] head_sha={sha!r} is not a 40-hex commit SHA")

        if repo.get("re_audit_due"):
            _check_reaudit(f"research_repos[{rid}]", str(repo["re_audit_due"]))
        if verify_disk and repo.get("local_repo"):
            rp = Path(repo["local_repo"])
            if not rp.is_dir():
                _andon(f"research_repos[{rid}] missing local_repo dir: {rp}")

    dep_sync = doc["dependabot_sync"] if isinstance(doc["dependabot_sync"], dict) else {}
    for drepo in dep_sync.get("repos") or []:
        slug = str(drepo.get("slug", "<unnamed>"))
        if verify_disk and drepo.get("local_root") and drepo.get("config_path"):
            cfg_p = Path(drepo["local_root"]) / str(drepo["config_path"])
            if not cfg_p.is_file():
                _andon(f"dependabot_sync[{slug}] missing {cfg_p}")

    return {
        "ok": True,
        "schema_version": doc["schema_version"],
        "as_of": now_date.isoformat(),
        "active_hf_checkpoints": active_hf,
        "blocked_hf_checkpoints": blocked_hf,
        "local_checkpoints": active_local,
        "blocked_local_checkpoints": blocked_local,
        "research_repos": len(doc["research_repos"]),
        "toolchains": len(doc["toolchains"]),
        "dependabot_repos": len(dep_sync.get("repos") or []),
        "dogfood_findings": len(doc["dogfood_findings"]),
        "warnings": warnings,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Audit a Living Pipeline Stack JSON manifest for commercial license and pin hygiene."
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
    ap.add_argument("--json", action="store_true", help="Print JSON audit summary to stdout.")
    ap.add_argument("--json-out", default=None, help="Optional path to write JSON audit summary.")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    mpath = Path(args.manifest)
    if not mpath.is_file():
        _andon(f"manifest not found: {mpath}")
    try:
        doc = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as exc:
        _andon(f"failed to parse {mpath}: {exc}")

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
    )
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="ascii")

    if args.json:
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
