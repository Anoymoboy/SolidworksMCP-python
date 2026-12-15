"""Exercise both COM preference families and add-in state transitions."""

from unittest.mock import Mock

import pytest

from solidworks_mcp.adapters.solidworks import app_preferences as prefs


class Harness(prefs.AppPreferencesMixin):
    def __init__(self):
        self.swApp = Mock()
        self.is_connected = Mock(return_value=True)

    def _handle_com_operation(self, name, fn):
        return fn()

    def _attempt(self, fn, default):
        return default


@pytest.mark.asyncio
async def test_preferences():
    adapter = Harness()
    app = adapter.swApp
    values = {
        102: False,
        297: True,
        25: True,
        125: False,
        152: False,
        194: 500,
        87: 3,
        3: 10,
        32: 0.001,
    }
    for kind in ("Toggle", "IntegerValue", "DoubleValue"):
        getattr(app, "GetUserPreference" + kind).side_effect = values.get
        getattr(app, "SetUserPreference" + kind).side_effect = values.__setitem__
    ext = app.ActiveDoc.Extension
    ext.GetUserPreferenceDouble.side_effect = lambda i, _opt: values[i]
    ext.SetUserPreferenceDouble.side_effect = lambda i, _opt, v: (
        values.__setitem__(i, v) or True
    )
    before = (await adapter.get_solidworks_options())["options"]
    assert list(before.values()) == [
        False,
        True,
        500,
        True,
        0.001,
        "normal",
        False,
        3,
        10,
    ]
    updates = {
        "verification_on_rebuild": True,
        "transparency_quality": "high",
        "backup_copies": 4,
        "shaded_deviation": 0.0001,
    }
    result = await adapter.set_solidworks_options(updates)
    assert result == {"before": {k: before[k] for k in updates}, "after": updates}
    assert values[125] is True
    app.SetUserPreferenceIntegerValue.side_effect = lambda i, v: True
    with pytest.raises(
        RuntimeError,
        match="backup_copies.*Earlier changes remain set.*verification_on_rebuild",
    ):
        await adapter.set_solidworks_options(
            {"verification_on_rebuild": False, "backup_copies": 2}
        )
    assert values[102] is False
    snapped = await adapter.set_solidworks_options({"shaded_deviation": 0.000102})
    assert snapped["after"] == {"shaded_deviation": 0.000102}
    ext.SetUserPreferenceDouble.side_effect = lambda i, _opt, v: (
        values.__setitem__(i, v * 1.01) or True
    )
    nudged = await adapter.set_solidworks_options({"shaded_deviation": 0.0002})
    assert nudged["after"]["shaded_deviation"] == pytest.approx(0.000202)
    app.ActiveDoc = None
    assert (await adapter.get_solidworks_options())["options"][
        "shaded_deviation"
    ] is None
    with pytest.raises(RuntimeError, match="document setting: open the part"):
        await adapter.set_solidworks_options({"shaded_deviation": 0.002})
    values[102] = None
    with pytest.raises(ValueError, match="returned no value"):
        await adapter.get_solidworks_options()
    adapter.is_connected.return_value = False
    assert not (await adapter.list_addins()).is_success


@pytest.mark.asyncio
async def test_addins(monkeypatch):
    adapter = Harness()
    app = adapter.swApp
    app.RevisionNumber.return_value = "33.1"
    app.GetExecutablePath.return_value = "folder"
    reg = Mock()
    constructor = Mock(return_value=reg)
    monkeypatch.setattr(prefs, "AddinRegistry", constructor)
    reg.installed.return_value = {"ABC": ("Tool", "key")}
    reg.dll.return_value = "tool.dll"
    reg.startup.return_value = False
    app.GetAddInObject.return_value = None
    row = (await adapter.list_addins())["addins"][0]
    constructor.assert_called_once_with(2025, "folder")
    assert row == {
        "clsid": "ABC",
        "name": "Tool",
        "loaded": False,
        "load_at_startup": False,
    }
    with pytest.raises(ValueError, match="not registered"):
        await adapter.set_addin("bad", True, None)
    with pytest.raises(RuntimeError, match="did not reach"):
        await adapter.set_addin("abc", True, True)
    reg.set_startup.assert_not_called()
    app.GetAddInObject.side_effect = [None, app, app, app, None, None]
    assert (await adapter.set_addin("abc", True, None))["after"]["loaded"]
    app.LoadAddIn.assert_called_with("tool.dll")
    assert not (await adapter.set_addin("abc", False, None))["after"]["loaded"]
    app.UnloadAddIn.assert_called_once_with("tool.dll")
    app.GetAddInObject.side_effect = None
    with pytest.raises(RuntimeError, match="read-back failed"):
        await adapter.set_addin("abc", None, True)
    reg.startup.side_effect = [False, True]
    assert (await adapter.set_addin("abc", False, True))["after"]["load_at_startup"]
