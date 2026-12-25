#!/usr/bin/env python
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 mcp-tool-shop
"""Atheris fuzz target for facet's CPU-only schema, profile, worksheet, scope,
and verification-transcript parsers."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TOOLS = os.path.join(_ROOT, "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

try:
    import atheris
except ImportError:  # pragma: no cover - Windows / non-libFuzzer pytest fallback
    class _AtherisShim:
        @staticmethod
        def instrument_imports():
            return contextlib.nullcontext()

        @staticmethod
        def Setup(argv, callback):
            return argv

        @staticmethod
        def Fuzz():
            raise RuntimeError("atheris native extension is required for Fuzz()")

    atheris = _AtherisShim()  # type: ignore[assignment]

with atheris.instrument_imports():
    import canon_gate
    import canon_worksheet
    import pipeline_stack_audit
    import record_mcp
    import subject_profile


def _write_temp_json(tmpdir: str, name: str, raw: str) -> str:
    path = os.path.join(tmpdir, name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(raw)
    return path


def TestOneInput(data: bytes) -> None:
    if not data:
        return

    selector = data[0] % 6
    text = data[1:].decode("utf-8", errors="replace")

    # Always exercise verification transcript and markdown table parsers.
    rc = (data[0] >> 4) & 0x07
    parsed_verify = record_mcp.parse_verify(rc, text)
    assert parsed_verify["state"] in ("PASSED", "FAILED")

    canon_gate.parse_named_table(text)

    if selector == 0:
        with contextlib.suppress(canon_gate.Andon):
            canon_gate.parse_scope(text)
        return

    if selector == 4:
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            return
        if isinstance(obj, dict):
            old_m = {
                str(k): str(v)
                for k, v in list(obj.items())[:32]
                if isinstance(v, (str, int, float, bool))
            }
            new_m = dict(old_m)
            new_m["README.md"] = "changed"
            diff = record_mcp._corpus_diff(old_m, new_m)
            assert diff["moved_total"] >= 0
        return

    if selector == 5:
        try:
            obj = json.loads(text)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                summary = pipeline_stack_audit.validate_manifest(obj)
            assert summary["ok"] is True
        except SystemExit as exc:
            if exc.code != 4:
                raise
        return

    with tempfile.TemporaryDirectory(prefix="facet_fuzz_") as tmpdir:
        if selector == 1:
            cpath = _write_temp_json(tmpdir, "fuzz.surfaces.json", text)
            try:
                doc = canon_gate.load_canon(cpath)
                canon_gate.coverage(doc)
                canon_gate.occupancy(doc)
                canon_gate.check_prompt(doc, text, scope="subject")
                ws = canon_worksheet.from_surfaces(doc)
                canon_worksheet.to_surfaces(ws)
            except (json.JSONDecodeError, canon_gate.Andon, canon_worksheet.Andon):
                pass
        elif selector == 2:
            wpath = _write_temp_json(tmpdir, "fuzz.worksheet.json", text)
            try:
                ws = canon_worksheet.load_worksheet(wpath)
                surf = canon_worksheet.to_surfaces(ws)
                spath = _write_temp_json(
                    tmpdir, "emitted.surfaces.json", json.dumps(surf)
                )
                canon_gate.load_canon(spath)
                canon_worksheet.bind_regions(ws, {"views": {}})
            except (json.JSONDecodeError, canon_gate.Andon, canon_worksheet.Andon):
                pass
        elif selector == 3:
            ppath = _write_temp_json(tmpdir, "fuzz.profile.json", text)
            subject_profile._LOADED.clear()
            ap = argparse.ArgumentParser(prog="fuzz_tool", add_help=False)
            ap.add_argument("--seed", type=int, default=1)
            ap.add_argument("--tag", default="default")
            try:
                with open(os.devnull, "w", encoding="utf-8") as sink, \
                        contextlib.redirect_stdout(sink):
                    subject_profile.bind(
                        ap, "fuzz_tool.py", ["--profile", ppath]
                    )
            except json.JSONDecodeError:
                pass
            except AssertionError as exc:
                if not str(exc).startswith("ANDON:"):
                    raise
            finally:
                subject_profile._LOADED.clear()


def main() -> None:
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
