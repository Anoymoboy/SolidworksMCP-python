"""Application preferences and installed add-ins on the connected STA."""

import math
from typing import Any

from ..base import AdapterResult, AdapterResultStatus
from .addin_registry import AddinRegistry
from .com_utils import flag
from .document_identity import active_document

# SolidWorks.Interop.swconst.dll (2025). IDs are scoped to each enum.
OPTIONS = {
    "verification_on_rebuild": ("Toggle", 102),  # swPerformanceVerifyOnRebuild
    "large_assembly_mode": ("Toggle", 297),  # swLargeAsmModeEnabled
    "large_assembly_threshold": ("IntegerValue", 194),  # swLargeAsmModeThreshold
    "lightweight_loading": ("Toggle", 25),  # swAutoLoadPartsLightweight
    "shaded_deviation": ("DoubleValue", 32),  # swImageQualityShadedDeviation
    "transparency_quality": ("Toggle", 125),  # swTransparencyHighQualityDynamic
    "automatic_drawing_rebuild": ("Toggle", 152),  # swAutomaticDrawingViewUpdateDefault
    "backup_copies": ("IntegerValue", 87),  # swBackupCopiesPerDocument
    "auto_recover_interval": ("IntegerValue", 3),  # swAutoSaveInterval
}
#: Measured live (SOLIDWORKS 2025): image quality is a document property;
#: asked of the application it reads 0. It is read and set on the active
#: document (swUserPreferenceOption_Default = 0).
DOCUMENT_OPTIONS = {"shaded_deviation"}


def _document(doc: Any, key: str) -> Any:
    if doc is None:
        raise ValueError(
            f"{key} is a document setting: open the part or assembly first"
        )
    return doc.Extension


def _read(app: Any, key: str, doc: Any, quiet: bool = False) -> Any:
    kind, index = OPTIONS[key]
    if key in DOCUMENT_OPTIONS:
        if quiet and doc is None:
            return None
        value = _document(doc, key).GetUserPreferenceDouble(index, 0)
    else:
        value = getattr(app, "GetUserPreference" + kind)(index)
    if value is None:
        raise ValueError(f"SolidWorks option {key} returned no value")
    if key == "transparency_quality":
        return "high" if value else "normal"
    return value


def _change(app: Any, options: dict[str, Any], doc: Any) -> dict[str, Any]:
    before, after = {}, {}
    for key, value in options.items():
        try:
            before[key] = _read(app, key, doc)
            kind, index = OPTIONS[key]
            raw = value == "high" if key == "transparency_quality" else value
            accepted = (
                _document(doc, key).SetUserPreferenceDouble(index, 0, raw)
                if key in DOCUMENT_OPTIONS
                else getattr(app, "SetUserPreference" + kind)(index, raw)
            )
            actual = after[key] = _read(app, key, doc)
            # SOLIDWORKS snaps image quality to its slider's steps (asked
            # 0.00028125 m, it kept 0.000284): within 2 % is taken.
            matches = (
                math.isclose(
                    actual,
                    value,
                    rel_tol=0.02 if key in DOCUMENT_OPTIONS else 1e-9,
                )
                if kind == "DoubleValue"
                else actual == value
            )
            if accepted is False or not matches:
                raise ValueError(f"requested {value}, read back {actual}")
        except Exception as exc:
            raise RuntimeError(
                f"SolidWorks option {key} failed ({exc}). Earlier changes remain set: {list(before)[:-1] if key in before else list(before)}"
            ) from exc
    return {"before": before, "after": after}


def _addin(
    app: Any, registry: AddinRegistry, cid: str, entry: tuple[str, str]
) -> dict[str, Any]:
    title, path = entry
    return {
        "name": title,
        "clsid": cid,
        "loaded": app.GetAddInObject(cid) is not None,
        "load_at_startup": registry.startup(cid, path),
    }


def _set_addin(
    app: Any,
    registry: AddinRegistry,
    cid: str,
    loaded: bool | None,
    startup: bool | None,
) -> dict[str, Any]:
    entry = registry.installed().get(cid)
    if not entry:
        raise ValueError(f"Add-in {cid} is not registered")
    before = _addin(app, registry, cid, entry)
    if loaded is not None and loaded != before["loaded"]:
        dll = registry.dll(cid, entry[1])
        code = app.LoadAddIn(dll) if loaded else app.UnloadAddIn(dll)
        if (app.GetAddInObject(cid) is not None) != loaded:
            raise RuntimeError(
                f"Add-in {cid} did not reach loaded={loaded} (code {code})"
            )
    if startup is not None:
        registry.set_startup(cid, startup)
    after = _addin(app, registry, cid, entry)
    if (startup is not None and after["load_at_startup"] != startup) or (
        loaded is not None and after["loaded"] != loaded
    ):
        raise RuntimeError(
            f"Add-in {cid} read-back failed. Earlier changes remain set."
        )
    return {"before": before, "after": after}


class AppPreferencesMixin:
    """Run every read and write through the adapter's COM boundary."""

    swApp: Any
    _handle_com_operation: Any
    is_connected: Any

    def _application_call(self, name: str, fn: Any) -> AdapterResult[dict[str, Any]]:
        if not self.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )
        return self._handle_com_operation(name, lambda: fn(self.swApp))

    def _addin_registry(self, app: Any) -> AddinRegistry:
        flag(self, app, "RevisionNumber", "GetExecutablePath")
        year = 1992 + int(app.RevisionNumber().split(".")[0])
        return AddinRegistry(year, app.GetExecutablePath())

    async def get_solidworks_options(self) -> AdapterResult[dict[str, Any]]:
        def read(app: Any) -> dict[str, Any]:
            doc = app.ActiveDoc
            return {"options": {key: _read(app, key, doc, True) for key in OPTIONS}}

        return self._application_call("get_solidworks_options", read)

    async def set_solidworks_options(
        self, options: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        def change(app: Any) -> dict[str, Any]:
            doc = active_document(self) if DOCUMENT_OPTIONS & options.keys() else None
            return _change(app, options, doc)

        return self._application_call("set_solidworks_options", change)

    async def list_addins(self) -> AdapterResult[dict[str, Any]]:
        def collect(app: Any) -> dict[str, Any]:
            registry = self._addin_registry(app)
            return {
                "addins": [
                    _addin(app, registry, cid, entry)
                    for cid, entry in registry.installed().items()
                ]
            }

        return self._application_call("list_addins", collect)

    async def set_addin(
        self, clsid: str, loaded: bool | None, load_at_startup: bool | None
    ) -> AdapterResult[dict[str, Any]]:
        return self._application_call(
            "set_addin",
            lambda app: _set_addin(
                app, self._addin_registry(app), clsid.upper(), loaded, load_at_startup
            ),
        )
