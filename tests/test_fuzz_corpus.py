"""Deterministic corpus and regression tests for fuzz/fuzz_facet.py."""
from __future__ import annotations

import json
import os
import random
import sys

import pytest

from conftest import REPO

_FUZZ = os.path.join(str(REPO), "fuzz")
_TOOLS = os.path.join(str(REPO), "tools")
for _p in (_FUZZ, _TOOLS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import canon_gate  # noqa: E402
import canon_worksheet  # noqa: E402
import fuzz_facet  # noqa: E402
import pipeline_stack_audit  # noqa: E402
import subject_profile  # noqa: E402


def _payload(selector: int, obj) -> bytes:
    body = obj if isinstance(obj, str) else json.dumps(obj)
    return bytes([selector]) + body.encode("utf-8")


def test_fuzz_corpus_valid_and_edge_inputs():
    seeds = [
        b"",
        _payload(0, "subject"),
        _payload(0, "view:0"),
        _payload(0, "stroke:s1"),
        _payload(0, "unknown:scope"),
        _payload(1, {
            "subject": "X",
            "kind": "prop",
            "schema": 2,
            "legal_clauses": [
                {"id": "bg", "phrase": "plain grey background", "class": "style"},
            ],
            "surfaces": [
                {
                    "id": "blade",
                    "occupant": {
                        "id": "P1",
                        "phrase": "a steel blade",
                        "provenance": "prompt",
                    },
                },
            ],
            "joints": [{"id": "j1", "a": "blade", "b": "blade", "phrase": None}],
        }),
        _payload(2, {
            "type": "worksheet",
            "schema": 1,
            "subject": "X",
            "kind": "prop",
            "surfaces": [
                {
                    "id": "blade",
                    "name": "blade",
                    "occupant": {
                        "id": "P1",
                        "phrase": "a steel blade",
                        "provenance": "prompt",
                    },
                },
            ],
            "joints": [],
            "scopes": {"views": {"0": {"surfaces": ["blade"]}}, "strokes": {}},
        }),
        _payload(3, {
            "name": "fuzz_subject",
            "tools": {
                "fuzz_tool.py": {
                    "tag": {"value": "ok", "why": "measured", "from": "E01"},
                },
            },
        }),
        _payload(4, {"CLAUDE.md": "abc", "README.md": "def"}),
        _payload(5, {
            "schema_version": "1.0.0",
            "updated_at": "2026-12-24T00:00:00Z",
            "owner_policy": {
                "allowed_spdx": ["MIT", "Apache-2.0"],
                "conditional_tracked_spdx": [],
                "denied_spdx": ["CC-BY-NC-4.0"],
                "territorial_exclusions": ["EU"],
                "require_separate_code_and_weights_audit": True,
                "gpl_isolation_mode": "os_subprocess_only",
            },
            "hf_checkpoints": [{
                "id": "demo_hf",
                "status": "active",
                "revision": "a" * 40,
                "license_code": "MIT",
                "license_weights": "MIT",
                "commercial_ok": True,
                "files": [{"path": "m.safetensors", "sha256": "b" * 64}],
                "re_audit_due": "2099-01-01",
            }],
            "local_checkpoints": [{
                "id": "demo_local",
                "sha256": "c" * 64,
                "license_weights": "Apache-2.0",
                "commercial_ok": True,
                "re_audit_due": "2099-01-01",
            }],
            "research_repos": [{
                "id": "demo_repo",
                "spdx": "MIT",
                "isolation": "in_process",
                "head_sha": "d" * 40,
                "re_audit_due": "2099-01-01",
            }],
            "toolchains": [],
            "dependabot_sync": {"repos": []},
            "audit_gates": {"on_expired_reaudit": "warn_bridge_task"},
            "dogfood_findings": [],
        }),
        bytes([16]) + (
            "## NAMED\n| N1 | **a steel blade** |\n## NOTES\n"
            "[leg 1] determinism\n[leg 2] counts\n[leg 3] pointers\n"
            "[leg 4] the seeded question set\n"
            "[corpus] ruling documents discovered\n"
            "determinism leg that held: byte-identity\n"
            "VERIFY PASSED - all four legs\n"
        ).encode("utf-8"),
    ]
    for seed in seeds:
        fuzz_facet.TestOneInput(seed)


def test_fuzz_malformed_canon_schemas_refuse_without_unhandled_crash(tmp_path):
    malformed_docs = [
        {"schema": 2, "surfaces": [{"id": ["unhashable"]}]},
        {"schema": 2, "surfaces": [{"id": 123}]},
        {"schema": 2, "surfaces": [{"id": "a"}], "joints": 42},
        {"schema": 2, "surfaces": [{"id": "a"}], "joints": ["not-an-object"]},
        {"schema": 2, "surfaces": [{"id": "a"}], "blocked_additions": 99},
        {"schema": 2, "surfaces": [{"id": "a"}], "blocked_additions": ["bad"]},
        {
            "schema": 2,
            "surfaces": [{
                "id": "a",
                "occupant": {"id": "N1", "phrase": 999, "provenance": "prompt"},
            }],
        },
        {
            "schema": 2,
            "surfaces": [{
                "id": "a",
                "occupant": {
                    "id": "N1",
                    "phrase": "a blade",
                    "provenance": "prompt",
                    "forbidden": "sleeve",
                },
            }],
        },
        {
            "schema": 2,
            "surfaces": [{
                "id": "a",
                "occupant": {
                    "id": "N1",
                    "phrase": "a blade",
                    "provenance": "prompt",
                    "forbidden": [""],
                },
            }],
        },
        {
            "schema": 2,
            "legal_clauses": [{"id": "c1", "phrase": 123}],
            "surfaces": [{"id": "a", "occupant": None}],
        },
    ]
    for idx, bad in enumerate(malformed_docs):
        fuzz_facet.TestOneInput(_payload(1, bad))
        p = tmp_path / ("bad_%d.surfaces.json" % idx)
        p.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(canon_gate.Andon):
            canon_gate.load_canon(str(p))

    valid_path = tmp_path / "valid.surfaces.json"
    valid_path.write_text(json.dumps({
        "schema": 2,
        "legal_clauses": [{"id": "bg", "phrase": "plain grey", "class": "style"}],
        "surfaces": [{
            "id": "blade",
            "occupant": {"id": "P1", "phrase": "a blade", "provenance": "prompt"},
        }],
    }), encoding="utf-8")
    valid_doc = canon_gate.load_canon(str(valid_path))
    with pytest.raises(canon_gate.Andon):
        canon_gate.check_prompt(valid_doc, 12345)


def test_fuzz_malformed_subject_profiles_refuse_without_type_error(tmp_path):
    import argparse

    malformed_profiles = [
        None,
        42,
        "name and tools",
        ["name", "tools"],
        {"name": "x", "tools": ["not-a-dict"]},
        {"name": "x", "tools": {"fuzz_tool.py": ["not-a-dict"]}},
    ]
    for idx, bad in enumerate(malformed_profiles):
        fuzz_facet.TestOneInput(_payload(3, bad))
        p = tmp_path / ("bad_profile_%d.json" % idx)
        p.write_text(json.dumps(bad), encoding="utf-8")
        subject_profile._LOADED.clear()
        ap = argparse.ArgumentParser(prog="fuzz_tool", add_help=False)
        ap.add_argument("--seed", type=int, default=1)
        ap.add_argument("--tag", default="default")
        try:
            with pytest.raises(AssertionError, match=r"^ANDON:"):
                subject_profile.bind(ap, "fuzz_tool.py", ["--profile", str(p)])
        finally:
            subject_profile._LOADED.clear()

    malformed_worksheets = [
        {"type": "worksheet", "kind": 123, "surfaces": []},
        {"type": "worksheet", "surfaces": "not-a-list"},
        {"type": "worksheet", "surfaces": [{"id": "a"}], "joints": "bad"},
        {"type": "worksheet", "surfaces": [{"id": "a"}], "joints": ["bad"]},
        {"type": "worksheet", "surfaces": [{"id": "a"}], "scopes": ["bad"]},
        {
            "type": "worksheet",
            "surfaces": [{"id": "a"}],
            "scopes": {"views": ["bad"], "strokes": {}},
        },
    ]
    for idx, bad_ws in enumerate(malformed_worksheets):
        fuzz_facet.TestOneInput(_payload(2, bad_ws))
        wp = tmp_path / ("bad_ws_%d.json" % idx)
        wp.write_text(json.dumps(bad_ws), encoding="utf-8")
        with pytest.raises(canon_worksheet.Andon):
            ws = canon_worksheet.load_worksheet(str(wp))
            canon_worksheet.to_surfaces(ws)


def test_fuzz_deterministic_pseudo_random_bytes():
    rng = random.Random(20261208)
    alphabet = b'{}[]:,"0123456789abcdefghijklmnopqrstuvwxyz_-\n\xff\xfe\x00'
    for length in range(1, 129):
        buf = bytes(rng.choice(alphabet) for _ in range(length))
        fuzz_facet.TestOneInput(buf)
        fuzz_facet.TestOneInput(bytes([length % 6]) + buf)


def test_fuzz_malformed_pipeline_stack_manifests_refuse_with_exit_4(monkeypatch):
    base = {
        "schema_version": "1.0.0",
        "updated_at": "2026-12-24T00:00:00Z",
        "owner_policy": {
            "allowed_spdx": ["MIT"],
            "conditional_tracked_spdx": [],
            "denied_spdx": ["CC-BY-NC-4.0"],
            "territorial_exclusions": ["EU"],
            "require_separate_code_and_weights_audit": True,
            "gpl_isolation_mode": "os_subprocess_only",
        },
        "hf_checkpoints": [],
        "local_checkpoints": [],
        "research_repos": [],
        "toolchains": [],
        "dependabot_sync": {"repos": []},
        "audit_gates": {},
        "dogfood_findings": [],
    }
    assert pipeline_stack_audit.validate_manifest(base)["ok"] is True
    fuzz_facet.TestOneInput(_payload(5, base))

    malformed_manifests = [
        None,
        42,
        "manifest",
        ["not-a-dict"],
        {},
        dict(base, schema_version="2.0.0"),
        dict(base, owner_policy="not-a-dict"),
        dict(base, hf_checkpoints="not-a-list"),
        dict(base, local_checkpoints=123),
        dict(base, research_repos={"bad": True}),
        dict(base, toolchains="bad"),
        dict(base, dogfood_findings="bad"),
        dict(base, audit_gates=["bad"]),
        dict(base, dependabot_sync=["bad"]),
        dict(base, hf_checkpoints=["not-a-dict"]),
        dict(base, local_checkpoints=["not-a-dict"]),
        dict(base, research_repos=["not-a-dict"]),
        dict(base, dependabot_sync={"repos": ["not-a-dict"]}),
        dict(base, owner_policy=dict(base["owner_policy"], allowed_spdx="MIT")),
        dict(
            base,
            hf_checkpoints=[{
                "id": "bad_rev",
                "revision": "not-40-hex",
                "license_code": "MIT",
                "license_weights": "MIT",
                "commercial_ok": True,
                "files": [],
            }],
        ),
        dict(
            base,
            hf_checkpoints=[{
                "id": "bad_files_item",
                "revision": "a" * 40,
                "license_code": "MIT",
                "license_weights": "MIT",
                "commercial_ok": True,
                "files": ["not-a-dict"],
                "re_audit_due": "2099-01-01",
            }],
        ),
        dict(
            base,
            research_repos=[{
                "id": "gpl_inproc",
                "spdx": "MIT",
                "isolation": "in_process",
                "dependency_flags": ["gpl3-subtree:x"],
                "head_sha": "a" * 40,
            }],
        ),
    ]
    for bad in malformed_manifests:
        fuzz_facet.TestOneInput(_payload(5, bad))
        with pytest.raises(SystemExit) as exc:
            pipeline_stack_audit.validate_manifest(bad)
        assert exc.value.code == 4

    # Can-fail proof: selector 5 must NOT swallow unexpected exceptions or non-4 exits.
    def _raise_type_error(_doc):
        raise TypeError("simulated unexpected bug")

    monkeypatch.setattr(pipeline_stack_audit, "validate_manifest", _raise_type_error)
    with pytest.raises(TypeError, match="simulated unexpected bug"):
        fuzz_facet.TestOneInput(_payload(5, base))

    def _raise_exit_2(_doc):
        raise SystemExit(2)

    monkeypatch.setattr(pipeline_stack_audit, "validate_manifest", _raise_exit_2)
    with pytest.raises(SystemExit) as e2:
        fuzz_facet.TestOneInput(_payload(5, base))
    assert e2.value.code == 2
