"""Probe layer-shell focus in a fresh AT-SPI client without reading terminal text."""
import sys

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi


def focused_terminal(node):
    states = node.get_state_set()
    if not states.contains(Atspi.StateType.SHOWING):
        return False
    if node.get_role() == Atspi.Role.TERMINAL:
        return states.contains(Atspi.StateType.FOCUSED)
    return any(focused_terminal(child) for child in node)


def waybar_terminal_focused():
    for app in Atspi.get_desktop(0):
        if app.get_name() == "claude-waybar":
            for frame in app:
                if frame.get_state_set().contains(Atspi.StateType.ACTIVE) and focused_terminal(frame):
                    return True
    return False


if __name__ == "__main__":
    sys.exit(0 if waybar_terminal_focused() else 1)
