"""Custom materials in a library this server owns (add-create-material).

Measured live on SOLIDWORKS 2025 (``spikes/materials/probe_custom_material.py``;
``com-api-pitfalls.md`` #105): no API creates a material, so the material is
written as a ``<material>`` element into a ``.sldmat`` library (UTF-16 XML,
SI values). ``SetMaterialPropertyName2`` finds a library by name only among
the configured material folders (a full path is reduced to its file name),
so the library goes into the first configured folder that is not the
built-in ``sldmaterials``. A new library there was found without a restart,
and SolidWorks re-read it after every rewrite: a 40 x 30 x 20 mm block read
48 g at 2000 kg/m^3, then 96 g once the file said 4000.

Only files carrying :data:`MARKER` are ever written: the user's own
libraries and the built-in ones are left alone.
"""

from __future__ import annotations

import math
import os
from typing import Any, cast
from xml.sax.saxutils import escape, quoteattr

import defusedxml.ElementTree as ET
from defusedxml import DefusedXmlException

from ..base import AdapterResult, AdapterResultStatus
from .documentation import (
    _local_tag,
    find_library_material,
    library_files,
    material_library_folders,
)

#: The comment that marks a library file as written by this server.
MARKER = "written by the solidworks-mcp server; edit with create_material"
DEFAULT_LIBRARY = "MCP Materials"
DEFAULT_CLASSIFICATION = "Custom"
#: (field, .sldmat tag, display name, factor from the field's unit to SI).
PROPERTIES: tuple[tuple[str, str, str, float], ...] = (
    ("density_kg_m3", "DENS", "Mass density", 1.0),
    ("elastic_modulus_mpa", "EX", "Elastic modulus", 1e6),
    ("poisson_ratio", "NUXY", "Poisson's ratio", 1.0),
    ("shear_modulus_mpa", "GXY", "Shear modulus", 1e6),
    ("yield_strength_mpa", "SIGYLD", "Yield strength", 1e6),
    ("tensile_strength_mpa", "SIGXT", "Tensile strength", 1e6),
    ("thermal_conductivity_w_mk", "KX", "Thermal conductivity", 1.0),
    ("specific_heat_j_kgk", "C", "Specific heat", 1.0),
    ("thermal_expansion_per_k", "ALPX", "Thermal expansion coefficient", 1.0),
)
FIELDS = tuple(p[0] for p in PROPERTIES)
_BY_FIELD = {p[0]: p for p in PROPERTIES}
_BY_TAG = {p[1]: p for p in PROPERTIES}
_BAD_NAME_CHARS = set('\\/:*?"<>|')
_MAX_NAME = 100

_HEAD = (
    '<?xml version="1.0" encoding="utf-16"?>\n'
    f"<!-- {MARKER} -->\n"
    '<mstns:materials xmlns:mstns="http://www.solidworks.com/sldmaterials" '
    'xmlns:msdata="urn:schemas-microsoft-com:xml-msdata" '
    'xmlns:sldcolorswatch="http://www.solidworks.com/sldcolorswatch" '
    'version="2008.03">\n'
)

# ---- pure helpers ------------------------------------------------------------------


def _text_name(value: Any, what: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{what} is required.")
    if len(text) > _MAX_NAME:
        raise ValueError(f"{what} is longer than {_MAX_NAME} characters.")
    return text


def library_name(library: Any) -> str:
    """The checked library name (a file name without ``.sldmat``).

    Raises:
        ValueError: Empty, too long, or a character a file name cannot hold.
    """
    name = _text_name(DEFAULT_LIBRARY if library is None else library, "library")
    if name.lower().endswith(".sldmat"):
        name = name[: -len(".sldmat")].strip()
    if not name or _BAD_NAME_CHARS & set(name):
        raise ValueError(
            'library is a library name, not a path: leave out \\ / : * ? " < > |.'
        )
    return name


def _number(field: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f"{field} must be a number.")
    if field == "poisson_ratio":
        if not 0.0 < number < 0.5:
            raise ValueError("poisson_ratio must be between 0 and 0.5.")
    elif field != "thermal_expansion_per_k" and number <= 0:
        raise ValueError(f"{field} must be positive.")
    return number


def material_request(
    name: Any,
    properties: dict[str, Any] | None,
    classification: Any = None,
    based_on: Any = None,
) -> dict[str, Any]:
    """The checked name, classification, base material and SI properties.

    Raises:
        ValueError: A bad name or value, an unknown property, or no density
            without a base material.
    """
    given = {k: v for k, v in (properties or {}).items() if v is not None}
    unknown = sorted(set(given) - set(FIELDS))
    if unknown:
        raise ValueError(
            f"Unknown material propert(ies) {unknown}; use {', '.join(FIELDS)}."
        )
    base = None if based_on is None else _text_name(based_on, "based_on")
    if base is None and "density_kg_m3" not in given:
        raise ValueError(
            "density_kg_m3 is required unless based_on names a library material."
        )
    si = {
        _BY_FIELD[field][1]: _number(field, value) * _BY_FIELD[field][3]
        for field, value in given.items()
    }
    return {
        "name": _text_name(name, "name"),
        "classification": _text_name(
            DEFAULT_CLASSIFICATION if classification is None else classification,
            "classification",
        ),
        "based_on": base,
        "si": si,
    }


def user_units(si: dict[str, float]) -> dict[str, float]:
    """SI properties keyed by tag, as the tool's fields and units."""
    return {
        _BY_TAG[tag][0]: round(value / _BY_TAG[tag][3], 9)
        for tag, value in si.items()
        if tag in _BY_TAG
    }


def describe_properties(si: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """A material's properties in the tool's units, and the fields it lacks."""
    properties = user_units(si)
    return properties, [f for f in FIELDS if f not in properties]


def no_material() -> str:
    """The refusal for a part with no material."""
    return "The part has no material assigned; assign one with set_material."


def not_in_library(name: str, database: str | None, searched: list[str]) -> str:
    """The refusal for a material no configured library holds."""
    where = f" (library {database!r})" if database else ""
    return (
        f"Material {name!r}{where} is not in any configured material library; "
        f"searched: {'; '.join(searched) or 'no folders'}."
    )


def custom_folder(folders: list[str]) -> str:
    """The first configured material folder that is not the built-in one.

    Raises:
        LookupError: Only the built-in ``sldmaterials`` folder is configured.
    """
    for folder in folders:
        if os.path.basename(os.path.normpath(folder)).lower() != "sldmaterials":
            return folder
    raise LookupError(
        "No custom material folder is configured; add one in SOLIDWORKS under "
        "Options > File Locations > Material Databases."
    )


def _read_text(path: str) -> str:
    with open(path, "rb") as handle:
        raw = handle.read()
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    return raw.decode(encoding, errors="replace")


def is_owned(path: str) -> bool:
    """Whether the library file at ``path`` was written by this server."""
    try:
        return MARKER in _read_text(path)
    except OSError:
        return False


def _properties_of(material: Any) -> dict[str, float]:
    found: dict[str, float] = {}
    for group in material:
        if _local_tag(group) != "physicalproperties":
            continue
        for prop in group:
            try:
                found.setdefault(_local_tag(prop), float(prop.get("value", "")))
            except ValueError:
                continue
    return found


def physical_properties(path: str, name: str) -> dict[str, float]:
    """Every numeric physical property (SI, by tag) of ``name`` in a library."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError, DefusedXmlException):
        return {}
    for material in root.iter():
        if _local_tag(material) == "material" and material.get("name") == name:
            return _properties_of(material)
    return {}


def read_library(path: str) -> list[dict[str, Any]]:
    """The materials of a library file: name, classification, SI properties."""
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError, DefusedXmlException):
        return []
    materials = []
    for classification in root.iter():
        if _local_tag(classification) != "classification":
            continue
        for material in classification:
            if _local_tag(material) == "material" and material.get("name"):
                materials.append(
                    {
                        "name": material.get("name"),
                        "classification": classification.get("name", ""),
                        "si": _properties_of(material),
                    }
                )
    return materials


def _display(tag: str) -> str:
    return _BY_TAG[tag][2] if tag in _BY_TAG else tag


def render_library(materials: list[dict[str, Any]]) -> str:
    """A whole ``.sldmat`` library holding ``materials``, grouped by classification."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for material in materials:
        groups.setdefault(material["classification"], []).append(material)
    lines = [_HEAD]
    for classification, members in groups.items():
        lines.append(f"  <classification name={quoteattr(classification)}>\n")
        for material in members:
            lines.append(f"    <material name={quoteattr(material['name'])}>\n")
            lines.append("      <physicalproperties>\n")
            for tag, value in material["si"].items():
                lines.append(
                    f"        <{escape(tag)} displayname={quoteattr(_display(tag))} "
                    f'value="{float(value)!r}" />\n'
                )
            lines.append("      </physicalproperties>\n    </material>\n")
        lines.append("  </classification>\n")
    lines.append("</mstns:materials>\n")
    return "".join(lines)


def _write(path: str, materials: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-16") as handle:
        handle.write(render_library(materials))


def _index(materials: list[dict[str, Any]], name: str) -> int | None:
    wanted = name.casefold()
    for i, material in enumerate(materials):
        if str(material["name"]).casefold() == wanted:
            return i
    return None


def not_owned(library: str, path: str) -> str:
    """The refusal for a library file the server did not write."""
    return (
        f"The library {library!r} ({path}) was not written by this server, so it "
        "is left alone; name another library."
    )


# ---- mixin -------------------------------------------------------------------------


class SolidWorksMaterialLibraryMixin:
    """Create and delete custom materials in a server-owned library."""

    swApp: Any
    _attempt: Any
    _handle_com_operation: Any
    _require_doc_type: Any
    set_material: Any
    get_material: Any
    get_mass_properties: Any

    def _material_folder(self) -> str:
        app = getattr(self, "swApp", None)
        return custom_folder(material_library_folders(self, app))

    async def create_material(
        self,
        name: str,
        properties: dict[str, Any] | None = None,
        classification: str | None = None,
        library: str | None = None,
        based_on: str | None = None,
        apply: bool = True,
        replace: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Write a material to a server-owned library and, by default, assign it.

        Args:
            name: The material's name.
            properties: Field -> value in the tool's units (see :data:`FIELDS`).
            classification: The library folder the material is listed under.
            library: The library name; :data:`DEFAULT_LIBRARY` when omitted.
            based_on: A library material whose properties are copied first.
            apply: Assign the material to the active part and read it back.
            replace: Overwrite a material of the same name in the library.

        Returns:
            AdapterResult[dict[str, Any]]: ``material``, ``classification``,
            ``library``, ``path``, ``based_on``, ``replaced``, ``properties``,
            ``materials`` (the library's names), ``applied``, ``assigned`` and
            ``density_read_kg_m3`` (from mass / volume) when applied.
        """
        try:
            request = material_request(name, properties, classification, based_on)
            lib = library_name(library)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if apply:
            guard = self._require_doc_type({1}, "create_material")
            if guard is not None:
                return cast("AdapterResult[dict[str, Any]]", guard)
        if getattr(self, "swApp", None) is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _create() -> dict[str, Any]:
            folders = material_library_folders(self, self.swApp)
            path = os.path.join(custom_folder(folders), f"{lib}.sldmat")
            exists = os.path.exists(path)
            if exists and not is_owned(path):
                raise PermissionError(not_owned(lib, path))
            si: dict[str, float] = {}
            if request["based_on"]:
                found = find_library_material(
                    library_files(folders), request["based_on"]
                )
                if found is None:
                    raise LookupError(
                        f"based_on material {request['based_on']!r} is not in any "
                        "configured library; use list_available_materials for the "
                        "exact name."
                    )
                si = physical_properties(found[0], request["based_on"])
            si.update(request["si"])
            if "DENS" not in si:
                raise ValueError(
                    f"{request['based_on']!r} has no density; give density_kg_m3."
                )
            materials = read_library(path) if exists else []
            at = _index(materials, request["name"])
            if at is not None and not replace:
                raise FileExistsError(
                    f"The library {lib!r} already holds a material "
                    f"{materials[at]['name']!r}; set replace to overwrite it."
                )
            entry = {
                "name": request["name"],
                "classification": request["classification"],
                "si": si,
            }
            if at is None:
                materials.append(entry)
            else:
                materials[at] = entry
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _write(path, materials)
            return {
                "material": request["name"],
                "classification": request["classification"],
                "library": lib,
                "path": path,
                "based_on": request["based_on"],
                "replaced": at is not None,
                "properties": user_units(si),
                "materials": [m["name"] for m in materials],
                "applied": False,
                "assigned": None,
                "density_read_kg_m3": None,
            }

        result = cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("create_material", _create),
        )
        if not result.is_success or not apply:
            return result
        data = dict(result.data or {})
        assigned = await self.set_material(request["name"], lib)
        if not assigned.is_success:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Wrote {request['name']!r} to the library {lib!r} but could "
                    f"not assign it: {assigned.error}"
                ),
            )
        data["applied"] = True
        data["assigned"] = (assigned.data or {}).get("material")
        mass = await self.get_mass_properties()
        if mass.is_success and mass.data is not None and mass.data.volume > 0:
            data["density_read_kg_m3"] = round(
                mass.data.mass / (mass.data.volume * 1e-9), 6
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def delete_material(
        self, name: str, library: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Take a material out of a server-owned library.

        The library file is removed once it holds no material.

        Args:
            name: The material's name.
            library: The library name; :data:`DEFAULT_LIBRARY` when omitted.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted``, ``library``, ``path``
            and ``materials`` (the names left).
        """
        try:
            wanted = _text_name(name, "name")
            lib = library_name(library)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if getattr(self, "swApp", None) is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _delete() -> dict[str, Any]:
            path = os.path.join(self._material_folder(), f"{lib}.sldmat")
            if not os.path.exists(path):
                raise LookupError(f"There is no library {lib!r} ({path}).")
            if not is_owned(path):
                raise PermissionError(not_owned(lib, path))
            materials = read_library(path)
            at = _index(materials, wanted)
            if at is None:
                names = [m["name"] for m in materials]
                raise LookupError(
                    f"The library {lib!r} has no material {wanted!r}; it holds {names}."
                )
            deleted = materials.pop(at)
            if materials:
                _write(path, materials)
            else:
                os.remove(path)
            return {
                "deleted": deleted["name"],
                "library": lib,
                "path": path,
                "materials": [m["name"] for m in materials],
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("delete_material", _delete),
        )

    async def get_material_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """The physical properties of the active part's material, from its library.

        Args:
            configuration: Configuration name; the active one when omitted.

        Returns:
            AdapterResult[dict[str, Any]]: ``material``, ``database``,
            ``classification``, ``file``, ``configuration``, ``properties``
            (the tool's units), ``missing`` and ``density_read_kg_m3``
            (mass / volume).
        """
        assigned = await self.get_material(configuration)
        if not assigned.is_success:
            return cast("AdapterResult[dict[str, Any]]", assigned)
        name = (assigned.data or {}).get("material")
        database = (assigned.data or {}).get("database")
        if not name:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=no_material())

        def _read() -> dict[str, Any]:
            folders = material_library_folders(self, self.swApp)
            files = library_files(folders)
            found = find_library_material(files, name, database) or (
                find_library_material(files, name)
            )
            if found is None:
                raise LookupError(not_in_library(name, database, folders))
            path, library = found
            entry = next(m for m in read_library(path) if m["name"] == name)
            properties, missing = describe_properties(entry["si"])
            return {
                "material": name,
                "database": library,
                "classification": entry["classification"],
                "file": path,
                "configuration": configuration,
                "properties": properties,
                "missing": missing,
                "density_read_kg_m3": None,
            }

        from .com_utils import run_clean

        result = cast(
            "AdapterResult[dict[str, Any]]",
            run_clean(self, "get_material_properties", _read),
        )
        if not result.is_success:
            return result
        data = dict(result.data or {})
        mass = await self.get_mass_properties()
        if mass.is_success and mass.data is not None and mass.data.volume > 0:
            data["density_read_kg_m3"] = round(
                mass.data.mass / (mass.data.volume * 1e-9), 6
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)
