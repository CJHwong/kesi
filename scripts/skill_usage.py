#!/usr/bin/env python3
"""Check the kesi plugins against the use rule in AGENTS.md.

Usage: skill_usage.py

The rule: a plugin is on when one of its skills was used in the last 30 days.
A plugin that is on should not carry a skill idle for 90 days. The report
prints each plugin's state in ~/.claude/settings.json next to the state the
rule gives, then each idle skill inside a plugin that is on.

A use is a Skill tool call or a slash command in a Claude Code transcript,
read from every ~/.claude*/projects home. Codex logs do not count: every Codex
session lists every skill path, so a path in a Codex log is not a use.
"""
import datetime
import json
import pathlib

ON_DAYS = 30
SCAN_DAYS = 90
REPO = pathlib.Path(__file__).resolve().parent.parent
NOW = datetime.datetime.now(datetime.timezone.utc)


def recent_transcripts():
    cutoff = (NOW - datetime.timedelta(days=SCAN_DAYS)).timestamp()
    for home in pathlib.Path.home().glob(".claude*/projects"):
        for path in home.rglob("*.jsonl"):
            if path.stat().st_mtime >= cutoff:
                yield path


def skill_names(entry):
    """Skill names one transcript entry invokes, without the plugin prefix."""
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        if entry.get("type") == "user" and "<command-name>/" in content:
            yield content.split("<command-name>/")[1].split("<")[0].split(":")[-1]
        return
    for block in content or []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
            yield str(block.get("input", {}).get("skill", "")).split(":")[-1]


def entries(path):
    with path.open(errors="replace") as lines:
        for line in lines:
            if '"Skill"' not in line and "<command-name>" not in line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def last_uses():
    last = {}
    for path in recent_transcripts():
        for entry in entries(path):
            stamp = entry.get("timestamp")
            if not stamp:
                continue
            when = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            for name in skill_names(entry):
                last[name] = max(last.get(name, when), when)
    return last


def kesi_plugins():
    plugins = {}
    for skill in sorted(REPO.glob("plugins/*/skills/*/SKILL.md")):
        plugins.setdefault(skill.parts[-4], []).append(skill.parts[-2])
    return plugins


def enabled_now():
    settings = pathlib.Path.home() / ".claude/settings.json"
    if not settings.exists():
        return {}
    enabled = json.loads(settings.read_text()).get("enabledPlugins", {})
    return {key.split("@")[0]: value for key, value in enabled.items() if key.endswith("@kesi")}


def days_since(when):
    return (NOW - when).days if when else None


def describe(when):
    return when.date().isoformat() if when else f">{SCAN_DAYS} days"


def main():
    last, now = last_uses(), enabled_now()
    idle = []
    print(f"{'plugin':12} {'last use':12} {'now':4} rule")
    for plugin, skills in kesi_plugins().items():
        newest = max((last[s] for s in skills if s in last), default=None)
        age = days_since(newest)
        rule = "on" if age is not None and age <= ON_DAYS else "off"
        state = {True: "on", False: "off"}.get(now.get(plugin), "-")
        # A plugin that is not installed does not load, so "-" counts as off.
        mark = "" if state.replace("-", "off") == rule else f"  turn {rule}"
        print(f"{plugin:12} {describe(newest):12} {state:4} {rule}{mark}")
        if rule == "on":
            idle += [(skill, plugin) for skill in skills if skill not in last]
    if idle:
        print(f"\nIdle for {SCAN_DAYS} days inside a plugin that is on. Move each to an off plugin of a close type, if one exists:")
        for skill, plugin in idle:
            print(f"  {plugin}:{skill}")


if __name__ == "__main__":
    main()
