"""Keep a wedged Windows UIA provider out of the MCP process."""

import contextlib
import json
import subprocess
import sys
from typing import Optional

_TIMEOUT = 5
_FALLBACK = "Use screenshot or read_screen_text instead of retrying the tree."


def _read_tree(title: Optional[str], depth: int) -> dict:
    from oswright.accessibility import _walk_tree, auto

    if title:
        # SAI2 exposes a top-level PaneControl. A lazy WindowControl lookup
        # retries for ten seconds on both BoundingRectangle and GetChildren.
        root = auto.Control(searchDepth=1, SubName=title)
        if not root.Exists(maxSearchSeconds=0):
            return {"error": "window_not_found", "hint": "Check the title with list_windows."}
    else:
        root = auto.GetForegroundControl()
        if root is None:
            return {"error": "window_not_found", "hint": "Focus the target window."}

    nodes = []
    _walk_tree(root, nodes, 0, depth)
    result = {"element_count": len(nodes), "elements": [node.to_dict() for node in nodes]}
    # Panes can still carry useful names and IDs. Keep them for callers
    # that know the application, even when no standard controls are exposed.
    if not nodes:
        result.update(warning="uia_empty", hint=_FALLBACK)
    elif depth > 0 and all(node.control_type == "PaneControl" for node in nodes):
        result.update(warning="uia_panes_only", hint=_FALLBACK)
    return result


def inspect_tree(title: Optional[str], depth: int) -> str:
    # A Python thread timeout leaves the native COM call alive. run() kills
    # and reaps this read-only worker on timeout. Keep window titles off argv.
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-m", "oswright._tree_worker"],
            input=json.dumps([title, depth]).encode("ascii"),
            capture_output=True, check=True, timeout=_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result = json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        result = {"error": "uia_timeout", "timeout_seconds": _TIMEOUT, "hint": _FALLBACK}
    except (OSError, subprocess.CalledProcessError, ValueError):
        result = {"error": "uia_worker_failed", "hint": _FALLBACK}

    return json.dumps({"window": title or "focused", "element_count": 0, "elements": [], **result})


if __name__ == "__main__":
    # UIA diagnostics on stdout would corrupt the JSON response.
    with contextlib.redirect_stdout(sys.stderr):
        response = _read_tree(*json.load(sys.stdin.buffer))
    sys.stdout.buffer.write(json.dumps(response).encode("ascii"))
