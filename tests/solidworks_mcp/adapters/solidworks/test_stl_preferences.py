"""Application settings must survive partial updates and failed saves."""

import asyncio
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from solidworks_mcp.adapters.solidworks import stl_mesh
from solidworks_mcp.adapters.solidworks import stl_preferences as prefs

#: One file for an assembly, and no message after the save.
ONE_FILE = {72: True, 70: False}

CUSTOM = {
    "quality": "custom",
    "units": "in",
    "binary": True,
    "deviation_mm": 0.02,
    "angle_deg": 5,
}


class App:
    def __init__(self):
        self.values = {211: 0, 69: False, 78: 1, 2: 0.001, 3: 0.3}
        self.values |= {70: True, 72: False}
        self.before = self.values.copy()

    def get(self, key):
        return self.values[key]

    def set(self, key, value):
        self.values[key] = value
        return True

    GetUserPreferenceIntegerValue = get
    GetUserPreferenceDoubleValue = get
    GetUserPreferenceToggle = get
    SetUserPreferenceIntegerValue = set
    SetUserPreferenceDoubleValue = set
    SetUserPreferenceToggle = set


@pytest.mark.parametrize(("preset", "code"), [("fine", 2), ("coarse", 1)])
def test_preset_restores_custom_values(preset, code):
    app = App()
    app.values[78] = 3
    saved = app.values.copy()
    with prefs.temporary(app, {"quality": preset, "binary": True, "units": "cm"}):
        assert app.values == {**saved, **ONE_FILE, 211: 1, 69: True, 78: code}
        app.values[2] = 0.05
    assert app.values == saved


def test_save_failure():
    app = App()
    with pytest.raises(OSError), prefs.temporary(app, CUSTOM):
        assert app.values == ONE_FILE | {
            211: 3,
            69: True,
            78: 3,
            2: 0.00002,
            3: math.radians(5),
        }
        raise OSError
    assert app.values == app.before


def test_partial_set():
    app = App()
    app.SetUserPreferenceToggle = lambda *_: True
    with pytest.raises(RuntimeError, match="rejected"), prefs.temporary(app, CUSTOM):
        pytest.fail()
    assert app.values == app.before
    app.values[2] = None
    with (
        pytest.raises(RuntimeError, match="could not be read"),
        prefs.temporary(app, CUSTOM),
    ):
        pytest.fail()


def test_restore_continues_after_failure():
    app = App()
    app.SetUserPreferenceToggle = lambda k, v: app.set(k, v) if v or k == 70 else False
    with (
        pytest.raises(RuntimeError, match="restore failed"),
        prefs.temporary(app, CUSTOM),
    ):
        pass
    assert app.values == {**app.before, 69: True, 72: True}


def test_export(monkeypatch, tmp_path):
    from tests.solidworks_mcp.adapters.solidworks.test_io import _build_adapter

    adapter = _build_adapter(monkeypatch)
    app = adapter.swApp = App()
    path = tmp_path / "a.stl"

    def save(target, version, options):
        assert app.values[78] == 3 and app.values[72] is True
        stl_mesh.write_box(Path(target), "in", True)
        return 0

    ext = SimpleNamespace(CreateMassProperty2=lambda: SimpleNamespace(Volume=0.000024))
    doc = adapter.currentModel = SimpleNamespace(
        Extension=ext,
        SaveAs3=save,
        ClearSelection2=lambda all_marks: None,
        SelectionManager=SimpleNamespace(GetSelectedObjectCount2=lambda mark: 0),
    )
    result = asyncio.run(adapter.export_file(str(path), "stl", stl_options=CUSTOM))
    assert result.is_success, result.error
    assert result.data["volume_error_pct"] < 0.001
    assert app.values == app.before
    doc.GetBodies2 = lambda *_: [
        SimpleNamespace(GetMassProperties=lambda density: [0, 0, 0, 1e-6])
    ]
    assert prefs.model_volume(adapter, doc) == 1000


def test_one_file_without_options():
    """A conversion passes no mesh settings: an assembly is still one file."""
    app = App()
    with prefs.temporary(app, None):
        assert app.values == {**app.before, **ONE_FILE}
    assert app.values == app.before


def test_a_failed_restore_keeps_the_first_error():
    app = App()
    app.SetUserPreferenceToggle = lambda k, v: app.set(k, v) if v or k == 70 else False
    with (
        pytest.raises(RuntimeError, match=r"disk full.*restore failed: .*72") as caught,
        prefs.temporary(app, None),
    ):
        raise OSError("disk full")
    assert isinstance(caught.value.__cause__, OSError)
    assert app.values[70] is True
