"""scripts/export_chats.py: Milo's logs to chat JSONL. No real logs, no network."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("export_chats", ROOT / "scripts" / "export_chats.py")
export_chats = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(export_chats)


def _line(**row):
    return json.dumps(row) + "\n"


def test_commands_keep_the_real_replies_and_drop_stock_ones(tmp_path):
    log = tmp_path / "commands.jsonl"
    log.write_text(
        _line(command="What are you doing?", result="Nothing much. Thinking about dinner.") + "\n" +
        _line(command="hi", result="I'm here to help you! What can I do for you today?") + "\n" +
        _line(command="  ", result="something") + "\n" +
        "{not json}\n",
        encoding="utf-8")
    turns = export_chats.from_commands(log)
    assert turns == [("What are you doing?", "Nothing much. Thinking about dinner.")]


def test_a_command_with_an_args_reply_counts(tmp_path):
    log = tmp_path / "commands.jsonl"
    log.write_text(_line(command="make a note", tool="todo", args={"reply": "Added it."},
                         result=""), encoding="utf-8")
    assert export_chats.from_commands(log) == [("make a note", "Added it.")]


def test_sim_turns_prefer_what_was_meant_and_skip_empty_replies(tmp_path):
    path = tmp_path / "results.jsonl"
    path.write_text(json.dumps({"turns": [
        {"meant": "I had a rough day", "heard": "I had a rough day", "reply": "Yeah? Tell me."},
        {"meant": "and then?", "heard": "and then", "reply": "I'm here to help!"},
        {"meant": "hello", "heard": "hello", "reply": ""},
    ]}) + "\n", encoding="utf-8")
    assert export_chats.from_sims([path]) == [("I had a rough day", "Yeah? Tell me.")]
    assert export_chats.from_sims([tmp_path / "missing.jsonl"]) == []


def test_main_writes_one_jsonl_line_per_unique_turn(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "logs").mkdir(parents=True)
    (home / "logs" / "commands.jsonl").write_text(
        _line(command="What's up?", result="Not much. You?") + "\n" +
        _line(command="What's up?", result="not much. you?") + "\n",
        encoding="utf-8")
    out = tmp_path / "data" / "chats.jsonl"
    monkeypatch.setattr(export_chats, "system_prompt", lambda companion: "you are Milo")
    assert export_chats.main(["--home", str(home), "--out", str(out)]) == 0
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 1
    assert [m["role"] for m in lines[0]["messages"]] == ["system", "user", "assistant"]
    assert lines[0]["messages"][0]["content"] == "you are Milo"


def test_main_refuses_a_home_with_nothing_to_learn_from(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(export_chats, "system_prompt", lambda companion: "x")
    assert export_chats.main(["--home", str(home), "--out", str(tmp_path / "out.jsonl")]) == 1
    assert "no usable turns" in capsys.readouterr().err


def test_main_needs_a_home(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("RED_HOME", raising=False)
    assert export_chats.main(["--out", str(tmp_path / "out.jsonl")]) == 2
    assert "--home" in capsys.readouterr().err
