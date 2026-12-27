"""Claude Code PreToolUse hook for mcp__godot-ai__project_run: marks the next game launch as Claude's.

Writes override.cfg in the project root. Godot reads it at startup on top of project.godot: the window is created
unfocusable, so it doesn't take focus from what the user is doing, and boomer/agent_run_at tells the game (see
GlobalVariables._check_agent_run) not to grab the mouse. The game deletes the file as soon as it starts, so a run the
user starts with Play is a normal one.
"""
import os
import time

root = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with open(os.path.join(root, "override.cfg"), "w", encoding="utf-8", newline="\n") as f:
    f.write("; Written by .claude/hooks/agent_run.py for a game run Claude starts. The game deletes it on startup.\n")
    f.write("[display]\nwindow/size/no_focus=true\n\n[boomer]\nagent_run_at=%.1f\n" % time.time())
