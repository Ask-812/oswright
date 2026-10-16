"""
The agent skill in `skills/oswright/SKILL.md` restates tool names and a server
flag. Those are duplicates of the code, and duplicates drift silently: a renamed
tool leaves the skill telling agents to call something that no longer exists.
These tests make that drift fail locally instead.
"""

import asyncio
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "oswright" / "SKILL.md"


def _skill_text() -> str:
    if not SKILL.exists():
        pytest.skip("skills/ only exists in a source checkout")
    return SKILL.read_text(encoding="utf-8")


def _frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        if line and not line.startswith(" ") and ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


class TestSkillFrontmatter:
    """The Agent Skills spec rejects a skill whose metadata breaks these rules."""

    def test_name_follows_the_spec_and_matches_its_directory(self):
        name = _frontmatter(_skill_text()).get("name", "")
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) and len(name) <= 64
        assert name == SKILL.parent.name

    def test_description_is_within_the_limit(self):
        description = _frontmatter(_skill_text()).get("description", "")
        assert 0 < len(description) <= 1024

    def test_compatibility_is_within_the_limit(self):
        compatibility = _frontmatter(_skill_text()).get("compatibility")
        if compatibility is not None:
            assert 0 < len(compatibility) <= 500


class TestSkillMatchesTheServer:

    def test_every_tool_it_names_exists(self):
        """
        Any backticked snake_case identifier, or a call like `observe(...)`,
        is a tool name. Each one has to be a tool the server actually exposes.
        """
        from oswright.mcp_server import mcp

        tools = {tool.name for tool in asyncio.run(mcp.list_tools())}
        named = set()
        for token in re.findall(r"`([^`\n]+)`", _skill_text()):
            call = re.match(r"([a-z_]+)\(", token)
            if call:
                named.add(call.group(1))
            elif re.fullmatch(r"[a-z]+(_[a-z]+)+", token):
                named.add(token)

        assert named, "found no tool names; the extraction is broken"
        assert named - tools == set()

    def test_setup_flags_are_ones_the_server_accepts(self):
        """
        The setup snippet is what makes the skill cheap: without
        `--observation-mode delta` every action returns a full screenshot.
        """
        block = re.search(r"```json\n(.*?)\n```", _skill_text(), re.DOTALL)
        assert block, "SKILL.md has no JSON setup block"
        args = json.loads(block.group(1))["mcpServers"]["oswright"]["args"]

        source = (ROOT / "oswright" / "mcp_server.py").read_text(encoding="utf-8")
        for i, arg in enumerate(args):
            if not arg.startswith("--"):
                continue
            declared = source.find(f'"{arg}"')
            assert declared != -1, f"{arg} is not a server flag"
            if i + 1 < len(args) and not args[i + 1].startswith("--"):
                choices = re.search(r"choices=\[([^\]]*)\]", source[declared:declared + 300])
                if choices:
                    assert f'"{args[i + 1]}"' in choices.group(1)
