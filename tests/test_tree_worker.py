"""No desktop or Windows dependency required."""

import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

from oswright import _tree_worker as worker
from oswright import accessibility, mcp_server


@pytest.fixture
def auto(monkeypatch):
    api = Mock()
    monkeypatch.setattr(accessibility, "auto", api, raising=False)
    return api


def test_named_pane_is_resolved_once(auto, monkeypatch):
    node = Mock(control_type="PaneControl")
    node.to_dict.return_value = {"automation_id": "42"}
    walk = Mock(side_effect=lambda root, nodes, start, depth: nodes.append(node))
    monkeypatch.setattr(accessibility, "_walk_tree", walk)
    result = worker._read_tree("SAI", 8)
    auto.Control.assert_called_once_with(searchDepth=1, SubName="SAI")
    auto.Control.return_value.Exists.assert_called_once_with(maxSearchSeconds=0)
    assert walk.call_args.args[0] is auto.Control.return_value
    assert result["warning"] == "uia_panes_only"
    assert result["elements"] == [{"automation_id": "42"}]
    assert "warning" not in worker._read_tree("SAI", 0)


def test_missing_window_skips_lazy_property_access(auto, monkeypatch):
    auto.Control.return_value.Exists.return_value = False
    walk = Mock()
    monkeypatch.setattr(accessibility, "_walk_tree", walk)
    assert worker._read_tree("missing", 8)["error"] == "window_not_found"
    walk.assert_not_called()


def test_empty_focused_tree(auto, monkeypatch):
    monkeypatch.setattr(accessibility, "_walk_tree", Mock())
    result = worker._read_tree(None, 3)
    auto.GetForegroundControl.assert_called_once_with()
    assert result["warning"] == "uia_empty"
    assert result["elements"] == []


def test_timeout_then_success(monkeypatch):
    monkeypatch.setattr(accessibility, "is_available", lambda: True)
    real_run = subprocess.run
    calls = []

    def run(args, **kwargs):
        calls.append(json.loads(kwargs["input"]))
        if len(calls) == 1:
            return real_run([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
        return subprocess.CompletedProcess(args, 0, b'{"element_count":1,"elements":[{"name":"OK"}]}')

    monkeypatch.setattr(worker, "_TIMEOUT", 0.2)
    monkeypatch.setattr(subprocess, "run", run)
    assert json.loads(mcp_server.get_ui_tree("slow"))["error"] == "uia_timeout"
    assert json.loads(mcp_server.get_ui_tree("normal", 2)) == {
        "window": "normal", "element_count": 1, "elements": [{"name": "OK"}],
    }
    assert calls == [["slow", 8], ["normal", 2]]


@pytest.mark.parametrize("failure", [OSError(), subprocess.CalledProcessError(1, "worker")])
def test_worker_failure(monkeypatch, failure):
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=failure))
    result = json.loads(worker.inspect_tree(None, 8))
    assert result["error"] == "uia_worker_failed"
    assert result["window"] == "focused"
