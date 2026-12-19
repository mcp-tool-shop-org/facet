"""T103 - every MCP tool parameter carries a JSON schema description (E19 Want 9 / AUD-03).

WHY THIS FILE EXISTS. Shipcheck Gate C requires every MCP tool to document its
parameters, and E19 Ruling 5 recorded Want 9: the docstrings described each
parameter for humans reading `--print-tools`, while the wire JSON inputSchema
emitted bare `{"title": ..., "type": ...}` entries with no `description` key.
MCP clients that bind `tools/list` schemas saw parameter names and types without
ranges, units, or mutual-exclusion contracts.

Both MCP servers (`record_mcp` = 6 tools, `measure_mcp` = 8 tools) now carry
`Annotated[..., Field(description=...)]` on every parameter. This test pins
100% parameter description coverage on both live `MCPServer` registries, plus
an inverse can-fail leg proving an undescribed parameter is caught.

Pure ASCII bytes (the repo's law).
"""
import importlib.util
import sys
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from conftest import TOOLS


def _load_server_module(mod_name: str, filename: str):
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(mod_name, str(TOOLS / filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _missing_param_descriptions(srv: MCPServer) -> list[str]:
    """Return 'tool.param' for any parameter lacking a non-empty description."""
    missing = []
    for tool in srv._tool_manager.list_tools():
        props = (tool.parameters or {}).get("properties") or {}
        for param_name, schema in sorted(props.items()):
            desc = (schema.get("description") or "").strip()
            if len(desc) < 8:
                missing.append("%s.%s" % (tool.name, param_name))
            try:
                desc.encode("ascii")
            except UnicodeEncodeError:
                missing.append("%s.%s(non-ascii)" % (tool.name, param_name))
    return missing


def test_t103_the_description_scanner_can_fail():
    """Can-fail leg: an undescribed parameter must be reported, while an
    Annotated Field(description=...) parameter passes."""
    probe = MCPServer(name="probe")

    @probe.tool()
    def bad_tool(
        ok_arg: Annotated[str, Field(description="Described parameter with unit.")],
        bare_arg: int = 1,
    ) -> dict:
        return {"ok": ok_arg, "n": bare_arg}

    assert _missing_param_descriptions(probe) == ["bad_tool.bare_arg"]


def test_t103_record_mcp_exposes_six_tools_and_describes_every_parameter():
    mod = _load_server_module("record_mcp_t103", "record_mcp.py")
    tools = {t.name: t for t in mod.srv._tool_manager.list_tools()}
    assert tuple(sorted(tools)) == tuple(sorted(mod.TOOL_ORDER))
    assert len(tools) == 6
    assert _missing_param_descriptions(mod.srv) == []
    # Verify non-vacuous parameter counts on the two parameterized tools.
    assert set(tools["record_query"].parameters["properties"]) == {
        "query", "limit", "table", "arc",
    }
    assert set(tools["record_get"].parameters["properties"]) == {
        "file", "anchor", "locator", "max_lines",
    }


def test_t103_measure_mcp_exposes_eight_tools_and_describes_every_parameter():
    mod = _load_server_module("measure_mcp_t103", "measure_mcp.py")
    tools = {t.name: t for t in mod.srv._tool_manager.list_tools()}
    assert tuple(sorted(tools)) == tuple(sorted(mod.TOOL_ORDER))
    assert len(tools) == 8
    assert _missing_param_descriptions(mod.srv) == []
    total_params = sum(
        len((t.parameters or {}).get("properties") or {}) for t in tools.values()
    )
    assert total_params >= 50, (
        "expected >=50 described parameters across the 8 measurement tools, got %d"
        % total_params
    )
