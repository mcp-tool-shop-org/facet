"""T35 - the measurement server's surface and its identity envelope (E27).

Source: docs/specs/measurement-mcp-spec.md - the tool table (eight names, the
contract), the instrument-identity law (every payload carries the server
version and a hash of the measurement configuration), and the
diagnostics-are-not-gates law (every metric labelled).

The surface is tested through Client(server) - the SDK's own dispatch - plus
one spawn of the entry point, because an in-process client cannot prove
`python tools/measure_mcp.py` runs at all (T22's reasoning, inherited).
"""
import os
import re
import subprocess
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from conftest import REPO, TOOLS
from measure_support import (MESHES, call, list_tools, measure_mcp, payload)

EIGHT = ("mesh_stats", "mesh_topology", "reach_ceiling", "thin_extent_curve",
         "offsurface_rate", "texel_provenance", "anchor_check",
         "measure_report")


# The four hints every tool on this surface must declare, and the only values
# that MATCH its behaviour. Every tool runs an instrument as a subprocess
# (run_instrument -> subprocess.run) and writes a scratch JSON / sheet PNG /
# claim.npy, so readOnlyHint is FALSE; the asset itself is never modified, so
# destructive is False; same args reproduce the same derived output with temps
# cleaned up, so idempotent is True; the interaction is local, so openWorld is
# False. (readOnly, destructive, idempotent, openWorld)
MEASURE_HINTS = (False, False, True, False)


def test_t35_the_surface_is_exactly_the_specs_eight_tools():
    """Spec 2's eight names, and all four annotation hints on each - declared
    explicitly and matching the handler (M8ven's two checks, as one test).

    THE CORRECTION this pins. The spec's "read-only on every asset" is a claim
    about the SUBJECT: no mesh, bake or recorded tree is modified. MCP's
    `readOnlyHint` is a claim about the ENVIRONMENT, and EVERY tool here execs an
    instrument as a subprocess and writes a derived output, so readOnlyHint is
    FALSE. The old `readOnlyHint=True` was exactly the "annotations do not match
    behaviour" finding; it is corrected here, and the other three hints are
    required to be present rather than left to a client default.
    """
    tools = {t.name: t for t in list_tools().tools}
    assert set(tools) == set(EIGHT), (
        "the tool surface drifted from spec 2's table: %s"
        % sorted(set(tools) ^ set(EIGHT)))
    for name, t in tools.items():
        ann = t.annotations
        assert ann is not None, "%s carries no annotations" % name
        got = (ann.read_only_hint, ann.destructive_hint,
               ann.idempotent_hint, ann.open_world_hint)
        assert all(isinstance(v, bool) for v in got), (
            "%s leaves a hint unset (None); all four must be explicit booleans "
            "so the client never falls back to a default the behaviour "
            "contradicts: %r" % (name, got))
        assert got == MEASURE_HINTS, (
            "%s annotations do not match behaviour - this server execs a "
            "subprocess and writes derived outputs, so it is NOT read-only. "
            "got (readOnly, destructive, idempotent, openWorld)=%r, want %r"
            % (name, got, MEASURE_HINTS))


def test_t35_print_tools_runs_under_the_exit_contract():
    p = subprocess.run(
        [sys.executable, str(TOOLS / "measure_mcp.py"), "--print-tools"],
        cwd=str(REPO), capture_output=True, timeout=600)
    out = p.stdout.decode("ascii", errors="replace")
    assert p.returncode == 0, out + p.stderr.decode("ascii", errors="replace")
    for name in EIGHT:
        assert name in out, "--print-tools does not list %s" % name
    # Moved deliberately at E28 2c (the pin's second move, with T40's): the
    # line used to assert the refusal marker was PRESENT, because four tools
    # refused. Since Ruling 10's eighth wrap every name serves, so the
    # printable surface must carry a real instrument per line and no refusal
    # marker anywhere.
    assert "REFUSES" not in out, (
        "--print-tools shows a refusal marker; since E28 2c all eight serve")
    assert out.count("wraps: tools/") == 8, (
        "every one of the eight lines names its instrument")


def test_t35_envelope_carries_version_instrument_hash_and_config_hash():
    doc = payload(call("mesh_stats",
                       {"glb": os.path.join(MESHES, "cube.glb")}))
    env = doc["measure"]
    assert env["server"] == {"name": "facet-measure",
                             "version": measure_mcp.MEASURE_VERSION}
    assert env["tool"] == "mesh_stats"
    inst = env["instrument"]
    assert inst["path"] == "tools/verify/mesh_stats.py"
    live = measure_mcp._sha256_file(
        os.path.join(str(REPO), "tools", "verify", "mesh_stats.py"))
    assert inst["sha256"] == live, (
        "the envelope's instrument hash is not the file on disk - identity "
        "would be decorative")
    assert re.fullmatch(r"[0-9a-f]{64}", env["config_hash"])
    assert env["metrics_label"] == "diagnostic"


def test_t35_config_hash_is_deterministic_and_parameter_sensitive():
    a = payload(call("mesh_stats",
                     {"glb": os.path.join(MESHES, "cube.glb")}))
    b = payload(call("mesh_stats",
                     {"glb": os.path.join(MESHES, "cube.glb")}))
    c = payload(call("mesh_stats",
                     {"glb": os.path.join(MESHES, "cube.glb"), "grid": 128}))
    assert a["measure"]["config_hash"] == b["measure"]["config_hash"], (
        "same tool, same params, different hash - the identity contract "
        "cannot hold")
    assert a["measure"]["config_hash"] != c["measure"]["config_hash"], (
        "a changed parameter left the config hash unchanged - a mismatch "
        "this hash cannot see is a comparison it cannot refuse")


def test_t35_every_ratio_names_numerator_and_denominator():
    doc = payload(call("mesh_stats",
                       {"glb": os.path.join(MESHES, "cube.glb")}))
    ratios = doc["measure"]["ratios"]
    assert ratios, "mesh_stats returns ratios; the payload must name them"
    for key, pair in ratios.items():
        assert pair.get("numerator"), "%s names no numerator" % key
        assert pair.get("denominator"), "%s names no denominator" % key


def test_t35_instrument_json_guards_spawn_errors_and_print_tools_joining(
    tmp_path, monkeypatch, capsys
):
    # 1. _read_instrument_json rejects missing, empty, invalid, and non-dict JSON.
    missing_json = tmp_path / "does_not_exist.json"
    empty_json = tmp_path / "empty.json"
    empty_json.write_text("", encoding="utf-8")
    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{broken", encoding="utf-8")
    array_json = tmp_path / "array.json"
    array_json.write_text("[1, 2, 3]", encoding="utf-8")
    valid_json = tmp_path / "valid.json"
    valid_json.write_text('{"ok": 1}', encoding="utf-8")

    for bad_path, expected_msg in (
        (missing_json, "unreadable or invalid JSON"),
        (empty_json, "unreadable or invalid JSON"),
        (invalid_json, "unreadable or invalid JSON"),
        (array_json, "JSON root is not an object"),
    ):
        with pytest.raises(ToolError) as exc:
            measure_mcp._read_instrument_json(
                str(bad_path), "test_tool", "tools/verify/dummy.py"
            )
        text = str(exc.value)
        assert "INSTRUMENT_FAILED" in text
        assert expected_msg in text

    assert measure_mcp._read_instrument_json(
        str(valid_json), "test_tool", "tools/verify/dummy.py"
    ) == {"ok": 1}

    # 2. run_instrument silent non-zero exit produces the OOM/watchdog hint.
    silent_script = tmp_path / "silent_exit.py"
    silent_script.write_text("import sys\nsys.exit(7)\n", encoding="ascii")
    monkeypatch.setattr(measure_mcp, "tool_path", lambda _rel: str(silent_script))
    with pytest.raises(ToolError) as e_silent:
        measure_mcp.run_instrument("verify/silent_exit.py", [], timeout=30)
    silent_msg = str(e_silent.value)
    assert "INSTRUMENT_FAILED" in silent_msg
    assert "exited 7" in silent_msg
    assert "produced no stdout/stderr" in silent_msg
    assert "possible OOM kill" in silent_msg

    # 3. run_instrument negative signal exit includes signal number in hint.
    monkeypatch.setattr(
        measure_mcp.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(
            args=[], returncode=-9, stdout=b"", stderr=b""
        ),
    )
    with pytest.raises(ToolError) as e_sig:
        measure_mcp.run_instrument("verify/sig_exit.py", [], timeout=30)
    sig_msg = str(e_sig.value)
    assert "INSTRUMENT_FAILED" in sig_msg
    assert "terminated by signal 9" in sig_msg
    assert "produced no stdout/stderr" in sig_msg

    # 4. run_instrument spawn OSError raises structured INSTRUMENT_FAILED.
    def _raise_spawn_oserror(*_a, **_kw):
        raise OSError("cannot spawn interpreter")

    monkeypatch.setattr(measure_mcp.subprocess, "run", _raise_spawn_oserror)
    with pytest.raises(ToolError) as e_os:
        measure_mcp.run_instrument("verify/missing.py", [], timeout=30)
    os_msg = str(e_os.value)
    assert "INSTRUMENT_FAILED" in os_msg
    assert "could not execute" in os_msg
    assert "cannot spawn interpreter" in os_msg

    # 5. _print_tools() joins multi-line first-paragraph summaries into one line.
    rc = measure_mcp._print_tools()
    assert rc == 0
    printed = capsys.readouterr().out
    assert (
        "Where did this pixel's colour come from - projected, synthesised, or dilated?"
        in printed
    )
    assert (
        "Does this recorded output still reproduce from its recorded parameters? - the COMPARE half."
        in printed
    )
