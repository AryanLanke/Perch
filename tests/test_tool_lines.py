"""The one call's short tool lines (red/tool_lines.py, docs/archive/plan-v1.md A2c3 step 7)."""

from __future__ import annotations

from red.router import Router
from red.tool_lines import BRIEF, FALLBACK_CHARS, brief, lines, short_args
from red.tools import default_registry
from red.tools.base import Tool, ToolRegistry
from red.understand import context_size


def every_tool():
    return default_registry(google=True, plugins=True)


def test_every_tool_red_ships_has_its_own_short_line():
    names = {t.name for t in every_tool()}
    assert names - set(BRIEF) == set(), "give the new tool a line in red/tool_lines.py BRIEF"
    assert set(BRIEF) - names == set(), "a BRIEF for a tool that's gone"


def test_the_short_lines_are_well_under_half_the_routers():
    registry = every_tool()
    short, long = lines(registry), Router(registry, None).tool_lines
    assert len(short) < 0.45 * len(long)
    assert len(short) < 7_000          # about 1,850 tokens with Google's tools, read cold after every unload
    assert all(len(b) <= 180 for b in BRIEF.values())


def test_arguments_keep_their_names_choices_and_ranges_but_not_their_prose():
    schema = {"type": "object", "required": ["minutes"], "properties": {
        "minutes": {"type": "integer", "minimum": 0, "maximum": 1440, "description": "Delay in minutes."},
        "browser": {"type": "string", "enum": ["chrome", "edge"]},
        "others": {"type": "array", "items": {"type": "string"}},
        "url": {"type": "string", "pattern": "^https?://", "description": "The address."}}}
    assert short_args(schema) == "minutes* (0-1440), browser (chrome|edge), others (list), url"
    assert short_args({"type": "object", "properties": {}}) == "none"


def test_a_users_own_plugin_tool_gets_the_first_sentence_of_its_description():
    class Mine(Tool):
        name = "feed_cat"
        description = "Feed the cat through the smart feeder. Only when asked. Never at night."
        args_schema = {"type": "object", "properties": {"grams": {"type": "integer"}}}

        def run(self, **kwargs):
            return "Fed."
    assert brief(Mine()) == "Feed the cat through the smart feeder."
    assert lines(ToolRegistry([Mine()])) == "- feed_cat: Feed the cat through the smart feeder. args: grams (number)"

    class Wordy(Mine):
        name = "wordy"
        description = "x" * 400
    assert len(brief(Wordy())) == FALLBACK_CHARS


def test_the_context_drops_to_6144_with_the_short_lines():
    """The router's prompt (4,150 tokens) and the one call's (3,800) both fit 6,144: 64 MiB less KV cache
    than 8,192. Signed in to Google, the router's lines grow and the context with them."""
    assert context_size(default_registry(google=False, plugins=False)) == 6144
    assert context_size(every_tool()) in (6144, 8192)
