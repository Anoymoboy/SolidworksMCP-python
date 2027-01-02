"""File management tools for SolidWorks MCP Server.

Provides tools for managing SolidWorks files including save, save as, file properties,
and reference management.
"""

import os
import shutil
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..adapters.base import SolidWorksAdapter
from ..adapters.solidworks import document_references as _dr
from ..adapters.solidworks import dxf_import as _dx
from ..adapters.solidworks import model_import as _mi
from ..adapters.solidworks.addin_registry import CLSID
from ..adapters.solidworks.file_conversion import MODEL_EXTENSIONS, export_selection
from ..utils.feature_tree_classifier import (
    build_component_tree,
    classify_feature_tree_snapshot,
)
from .input_compat import CompatInput
from .tool_boundary import (
    InvalidInputError,
    ToolOperationError,
    UnsupportedOperationError,
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Input schemas using Python 3.14 built-in types


class SolidWorksOptionsInput(BaseModel):
    """Change only the supplied application preferences."""

    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    verification_on_rebuild: bool | None = Field(
        None, description="Check geometry more thoroughly during rebuilds."
    )
    large_assembly_mode: bool | None = Field(
        None, description="Enable large assembly settings."
    )
    large_assembly_threshold: int | None = Field(
        None,
        ge=1,
        le=1000000,
        description="Component count that triggers large assembly settings.",
    )
    lightweight_loading: bool | None = Field(
        None, description="Load parts lightweight when opening assemblies."
    )
    shaded_deviation: float | None = Field(
        None, gt=0, le=1, description="Shaded chord deviation in metres for new parts."
    )
    transparency_quality: Literal["high", "normal"] | None = Field(
        None, description="Transparency quality while moving the model."
    )
    automatic_drawing_rebuild: bool | None = Field(
        None, description="Update drawing views automatically by default."
    )
    backup_copies: int | None = Field(
        None,
        ge=1,
        le=10,
        description="Backup copies per document when backups are enabled.",
    )
    auto_recover_interval: int | None = Field(
        None,
        ge=0,
        le=120,
        description="Recovery interval in the configured units. Zero disables recovery.",
    )


class SetAddinInput(BaseModel):
    """Select a registered CLSID and specify one or both states."""

    model_config = ConfigDict(strict=True, extra="forbid")
    clsid: str = Field(
        pattern=CLSID, description="Braced identifier returned by list_addins."
    )
    loaded: bool | None = Field(
        None, description="Load or unload in the current session."
    )
    load_at_startup: bool | None = Field(
        None, description="Load at startup for this Windows user."
    )


class SaveFileInput(CompatInput):
    """Input schema for saving a file.

    Attributes:
        file_path (str | None): The file path value.
        force_save (bool): The force save value.
    """

    selected_only: bool = Field(
        default=False,
        strict=True,
        description="For model exports, keep and require a selection in each source document.",
    )
    force_save: bool = Field(default=True, description="Force save even if no changes")
    file_path: str | None = Field(
        default=None,
        description="Optional output path. If omitted, saves the current active document.",
    )


class SaveAsInput(CompatInput):
    """Input schema for save as operation.

    Attributes:
        file_path (str): The file path value.
        format_type (str): The format type value.
        overwrite (bool): The overwrite value.
    """

    selected_only: bool = Field(
        default=False,
        strict=True,
        description="Keep a nonempty selection. By default export the whole model and clear all selections.",
    )
    file_path: str = Field(description="Full path for the new file")
    format_type: str = Field(
        default="solidworks", description="File format (solidworks, step, iges, etc.)"
    )
    overwrite: bool = Field(
        default=False,
        description="Replace a file already at file_path; without it that is refused",
    )


class FileOperationInput(CompatInput):
    """Input schema for file operations.

    Attributes:
        file_path (str | None): The file path value.
        include_system (bool): The include system value.
        operation (str): The operation value.
        parameters (dict[str, Any] | None): The parameters value.
        properties (dict[str, Any] | None): The properties value.
        source_path (str | None): The source path value.
        target_path (str | None): The target path value.
    """

    operation: str = Field(
        description="Operation to perform (copy, move, delete, rename)"
    )
    source_path: str | None = Field(default=None, description="Source file path")
    file_path: str | None = Field(default=None, description="Alternative file path")
    target_path: str | None = Field(
        default=None, description="Target file path (for copy/move/rename)"
    )
    properties: dict[str, Any] | None = Field(
        default=None, description="File properties to set"
    )
    parameters: dict[str, Any] | None = Field(
        default=None, description="Operation parameters"
    )
    include_system: bool = Field(default=False, description="Include system properties")


class FormatConversionInput(CompatInput):
    """Input schema for format conversion.

    Attributes:
        conversion_options (dict[str, Any] | None): The conversion options value.
        invalid_format (str | None): The invalid format value.
        output_path (str | None): The output path value.
        quality (str): The quality value.
        source_file (str): The source file value.
        source_format (str | None): The source format value.
        target_file (str | None): The target file value.
        target_format (str): The target format value.
        units (str): The units value.
    """

    selected_only: bool = Field(
        default=False,
        strict=True,
        description="For model exports, keep and require a selection in each source document.",
    )
    source_file: str = Field(description="Source file path")
    target_file: str | None = Field(default=None, description="Target file path")
    source_format: str | None = Field(default=None, description="Source file format")
    target_format: str = Field(description="Target file format")
    output_path: str | None = Field(default=None, description="Alternative output path")
    conversion_options: dict[str, Any] | None = Field(
        default=None, description="Conversion options"
    )
    quality: str = Field(default="high", description="Conversion quality")
    units: str = Field(default="mm", description="Units")
    invalid_format: str | None = Field(
        default=None, description="Invalid format for testing"
    )


class LoadPartInput(CompatInput):
    """Input schema for loading a part file.

    Attributes:
        file_path (str): The file path value.
    """

    file_path: str = Field(description="Full path to the .sldprt file")


class ImportModelInput(CompatInput):
    """Input schema for importing a neutral CAD file.

    Attributes:
        file_path (str): The STEP, IGES or Parasolid file.
        save_as (str | None): A SOLIDWORKS file to save the import as.
    """

    file_path: str = Field(
        description="Full path to a .step, .stp, .igs, .iges, .x_t or .x_b file"
    )
    bodies: list[str | StrictInt] | None = Field(
        default=None,
        min_length=1,
        description="Keep only these part body names or 1-based indexes, solids first",
    )
    save_as: str | None = Field(
        default=None,
        description="Save the import as this .sldprt (or .sldasm for an assembly)",
    )
    overwrite: bool = Field(
        default=False, description="Let save_as replace a file already there"
    )

    def model_post_init(self, __context: Any) -> None:
        checked = _mi.checked_paths(self.file_path, self.save_as)
        self.file_path, self.save_as = checked["path"], checked["save_as"]


class ImportDxfInput(CompatInput):
    """Input schema for importing a DXF or DWG file.

    Attributes:
        file_path (str): The .dxf or .dwg file.
        unit (str): The file's unit.
        save_as (str | None): A .sldprt to save the part as.
    """

    file_path: str = Field(description="Full path to a .dxf or .dwg file")
    unit: str = Field(
        default="mm", description="The file's unit: mm (default), cm, m, in or ft"
    )
    save_as: str | None = Field(
        default=None, description="Save the new part as this .sldprt"
    )
    overwrite: bool = Field(
        default=False, description="Let save_as replace a file already there"
    )

    def model_post_init(self, __context: Any) -> None:
        checked = _dx.dxf_request(self.file_path, self.unit, self.save_as)
        self.file_path, self.unit, self.save_as = (
            checked["path"],
            checked["unit"],
            checked["save_as"],
        )


class ListReferencesInput(CompatInput):
    """Input schema for listing a document's references.

    Attributes:
        document_path (str): The assembly, drawing or part on disk.
        all_levels (bool): Include references of references.
    """

    document_path: str = Field(
        description="Full path of the .sldasm, .slddrw or .sldprt to read"
    )
    all_levels: bool = Field(
        default=False,
        description="Also list what sub-assemblies reference (default: direct "
        "references only)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.document_path = _dr.checked_path(self.document_path)


class ReplaceReferenceInput(CompatInput):
    """Input schema for repointing a reference.

    Attributes:
        document_path (str): The closed document to change.
        old_reference (str): The file it references now.
        new_reference (str): The file to reference instead.
    """

    document_path: str = Field(
        description="Full path of the closed .sldasm or .slddrw to change"
    )
    old_reference: str = Field(
        description="The referenced file to replace, as list_references gives it"
    )
    new_reference: str = Field(
        description="Full path of the file to use instead (same file type)"
    )

    def model_post_init(self, __context: Any) -> None:
        self.document_path = _dr.checked_path(self.document_path)
        self.old_reference = _dr.checked_path(self.old_reference, "old_reference")
        self.new_reference = _dr.checked_path(self.new_reference, "new_reference")


class ReferenceSwap(CompatInput):
    """One stored path and its target."""

    old: str = Field(description="Full path of the existing reference")
    new: str = Field(description="Full path of its replacement")


class ReplaceReferencesInput(CompatInput):
    """A batch of path changes in closed documents."""

    document_path: str = Field(description="Absolute path of the closed document")
    replacements: list[ReferenceSwap] | None = Field(
        None, description="Explicit old and new file paths"
    )
    folder_map: dict[str, str] | None = Field(
        None, description="Source folders mapped to destination folders"
    )
    all_levels: bool = Field(False, description="Also rewrite closed subassemblies")


class RestartSolidWorksInput(CompatInput):
    """Options for restarting SolidWorks."""

    reopen: bool = Field(
        True, description="Reopen the documents that had a window, the active one last"
    )
    timeout_seconds: float = Field(
        300.0,
        ge=30,
        le=1800,
        description="Limit in seconds for SolidWorks to close and start again",
    )


class LoadAssemblyInput(CompatInput):
    """Input schema for loading an assembly file.

    Attributes:
        file_path (str): The file path value.
    """

    file_path: str = Field(description="Full path to the .sldasm file")


class SavePartInput(CompatInput):
    """Input schema for saving a part file.

    Attributes:
        file_path (str | None): The file path value.
        overwrite (bool): The overwrite value.
    """

    file_path: str | None = Field(
        default=None,
        description="Optional output path. If omitted, saves the active part to its existing location.",
    )
    overwrite: bool = Field(default=False, description="Overwrite existing file")


class SaveAssemblyInput(CompatInput):
    """Input schema for saving an assembly file.

    Attributes:
        file_path (str | None): The file path value.
        overwrite (bool): The overwrite value.
    """

    file_path: str | None = Field(
        default=None,
        description="Optional output path. If omitted, saves the active assembly to its existing location.",
    )
    overwrite: bool = Field(default=False, description="Overwrite existing file")
    save_references: bool = Field(
        False,
        description="Silently save modified open references and verify their save flags",
    )
    include_references: bool = Field(
        default=False,
        description="When true and file_path is set, copy referenced assembly files into the target folder.",
    )


class PackAndGoInput(CompatInput):
    """Input schema for Pack-and-Go assembly copy.

    Attributes:
        source_path (str): Path to the source assembly file.
        target_dir (str): Destination directory for the self-contained copy.
        export_preview (bool): Whether to export an isometric PNG preview.
        overwrite (bool): Whether to overwrite files already in target_dir.
    """

    source_path: str = Field(description="Absolute path to the source .sldasm file")
    target_dir: str = Field(
        description="Directory where the assembly and all referenced parts will be copied"
    )
    export_preview: bool = Field(
        default=False,
        description="Export an isometric PNG preview next to the copied files; "
        "source_path must be the active document",
    )
    overwrite: bool = Field(
        default=False,
        description="Overwrite files that already exist in target_dir",
    )


class ListFeaturesInput(CompatInput):
    """Input schema for feature tree listing.

    Attributes:
        include_suppressed (bool): The include suppressed value.
        max_assembly_depth (int): Sub-assembly recursion depth for Assembly
            documents.
    """

    include_suppressed: bool = Field(
        default=False,
        description="Include suppressed features in the returned list",
    )
    max_assembly_depth: int = Field(
        default=2,
        description=(
            "For Assembly documents, how many levels of sub-assembly to "
            "recurse into when flattening component features. Ignored for "
            "Part documents."
        ),
    )


class ClassifyFeatureTreeInput(CompatInput):
    """Input schema for feature-family classification.

    Attributes:
        features (list[dict[str, Any]] | None): The features value.
        include_suppressed (bool): The include suppressed value.
        model_info (dict[str, Any] | None): The model info value.
    """

    include_suppressed: bool = Field(
        default=True,
        description="Include suppressed features when reading the active model tree",
    )
    model_info: dict[str, Any] | None = Field(
        default=None,
        description="Optional pre-fetched model info payload to classify without re-reading the active model",
    )
    features: list[dict[str, Any]] | None = Field(
        default=None,
        description="Optional feature-tree payload to classify without re-reading the active model",
    )


class ActivateDocumentInput(CompatInput):
    """Input schema for activating an already-open document.

    Attributes:
        title_or_path (str): Window title, full path, or file name of a
            document that is already open in SolidWorks.
    """

    title_or_path: str = Field(
        description=(
            "Window title (e.g. 'bracket.SLDPRT'), full path, or bare file "
            "name of a document that is already open"
        )
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.title_or_path.strip():
            raise ValueError("title_or_path is required")


class SaveBodyAsPartInput(CompatInput):
    """Input schema for extracting a solid body to its own part file.

    Attributes:
        body_name (str): Name of a solid body in the active multibody part.
        file_path (str): Absolute path for the new ``.sldprt``.
    """

    body_name: str = Field(
        description="Name of a solid body in the active part, e.g. 'Boss-Extrude1'"
    )
    file_path: str = Field(
        description="Absolute path for the new .sldprt (parent directory must exist)"
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.body_name.strip():
            raise ValueError("body_name is required")
        if not self.file_path.strip():
            raise ValueError("file_path is required")


async def register_file_management_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register file management tools with FastMCP.

    Registers essential file operations for SolidWorks document management including save
    operations, file format conversions, and file property access. These tools provide
    fundamental document lifecycle management capabilities.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        ```python
                        from solidworks_mcp.tools.file_management import register_file_management_tools

                        tool_count = await register_file_management_tools(mcp, adapter, config)
                        print(f"Registered {tool_count} file management tools")
                        ```

                    Note:
                        File management tools require an active SolidWorks document.
                        Save operations preserve the current document state and metadata.
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    def _coerce_input(model_cls: Any, payload: Any) -> Any:
        """Accept legacy dict payloads from compatibility wrapper as well as model instances.

        Args:
            model_cls (Any): The model cls value.
            payload (Any): The payload value.

        Returns:
            Any: The result produced by the operation.
        """
        return (
            payload
            if isinstance(payload, model_cls)
            else model_cls.model_validate(payload)
        )

    def _result_value(payload: Any, *keys: str, default: Any = None) -> Any:
        """Read a value from adapter result payloads that may be dicts or model objects.

        Args:
            payload (Any): The payload value.
            *keys (str): Additional positional arguments forwarded to the call.
            default (Any): Fallback value returned when the operation fails. Defaults to None.

        Returns:
            Any: The result produced by the operation.
        """
        if payload is None:
            return default

        if isinstance(payload, dict):
            for key in keys:
                if key in payload and payload[key] is not None:
                    return payload[key]
            return default

        for key in keys:
            value = getattr(payload, key, None)
            if value is not None:
                return value
        return default

    def _prepare_save_target(
        raw_path: str,
        *,
        required_extension: str,
        overwrite: bool,
    ) -> str:
        """Normalize and validate a save target before adapter/COM calls.

        Enforces pre-save guardrails used by save convenience tools so invalid paths are
        rejected consistently in both mock and real adapter modes. The helper performs:
        path trimming, extension normalization, parent-directory existence check,
        directory writability check, and overwrite policy enforcement.

        Args:
            raw_path (str): User-supplied path where the file should be saved.
            required_extension (str): Required extension for the target document type
                (for example, ``.sldprt`` or ``.sldasm``).
            overwrite (bool): Whether saving is allowed to replace an existing file.

        Returns:
            str: The normalized save path.

        Raises:
            InvalidInputError: When the path is empty, has the wrong extension, its
                directory is missing or not writable, or it exists and overwrite is
                False.

        Example:
            ```python
            target = _prepare_save_target(
                r"C:/Exports/bracket.step",
                required_extension=".sldprt",
                overwrite=False,
            )

            # target == "C:/Exports/bracket.sldprt" when valid; raises
            # InvalidInputError when the directory is missing/not writable,
            # or when the target exists and overwrite is False.
            ```

        Note:
            Validation is intentionally executed before adapter calls to avoid opaque COM
            failures and to provide deterministic, user-friendly error messages.
        """
        file_path = raw_path.strip()
        if not file_path:
            raise InvalidInputError("Invalid file_path: path is empty or whitespace.")

        cleaned = file_path.strip()
        extension_name = required_extension.lstrip(".")
        if (
            cleaned.count(".") == 1
            and cleaned.startswith(".")
            and cleaned[1:].lower() == extension_name
        ):
            # Reject extension-only input such as ".sldprt".
            raise InvalidInputError(
                "Invalid file_path: missing base filename before extension."
            )

        target = Path(file_path)
        if target.suffix.lower() != required_extension.lower():
            # Normalize extension so save_part/save_assembly always use their canonical type.
            target = target.with_suffix(required_extension)

        target_dir = target.parent
        if not target_dir.exists():
            raise InvalidInputError(f"Target directory does not exist: {target_dir}")

        if not target_dir.is_dir():
            raise InvalidInputError(
                f"Target parent path is not a directory: {target_dir}"
            )

        if not os.access(target_dir, os.W_OK):
            raise InvalidInputError(f"Target directory is not writable: {target_dir}")

        if target.exists() and target.is_dir():
            raise InvalidInputError(
                f"Target path is a directory, expected file path: {target}"
            )

        if target.exists() and not overwrite:
            raise InvalidInputError(
                f"File already exists and overwrite=False: {target}. Set overwrite=True to replace it."
            )

        return str(target)

    def _refuse_existing(target: str | None, overwrite: bool) -> None:
        """Refuse a target that holds a file, unless ``overwrite`` is on."""
        if target and not overwrite and os.path.exists(target):
            raise InvalidInputError(
                f"File already exists and overwrite=False: {target}. "
                "Set overwrite=True to replace it."
            )

    async def _is_active(path: str | Path) -> bool:
        """Whether ``path`` is the active document's own file."""
        info = await adapter.get_model_info()
        own = (info.data or {}).get("path") if info.is_success else None
        return bool(
            own
            and os.path.normcase(os.path.abspath(own))
            == os.path.normcase(os.path.abspath(path))
        )

    def _get_attr_or_call(obj: Any, name: str, default: Any = None) -> Any:
        """Read COM values that may be exposed as either properties or methods."""
        candidate = getattr(obj, name, None)
        if candidate is None:
            return default
        if callable(candidate):
            try:
                value = candidate()
            except Exception:
                return default
            return default if value is None else value
        return candidate

    def _extract_dependency_paths(
        raw_dependencies: Any,
    ) -> list[Path]:
        """Extract model file paths from SolidWorks GetDependencies2 payloads."""
        if not isinstance(raw_dependencies, (list, tuple)):
            return []

        dependency_paths: list[Path] = []
        for item in raw_dependencies:
            if not isinstance(item, str):
                continue
            lower_item = item.lower()
            if lower_item.endswith((".sldprt", ".sldasm", ".slddrw")):
                dependency_paths.append(Path(item))
        return dependency_paths

    def _copy_with_collision_handling(source_path: Path, target_dir: Path) -> Path:
        """Copy a source file into target_dir, suffixing when name collisions occur."""
        destination = target_dir / source_path.name
        try:
            same_target = destination.exists() and source_path.resolve(
                strict=False
            ) == destination.resolve(strict=False)
        except Exception:
            same_target = False
        if same_target:
            return destination

        if not destination.exists():
            shutil.copy2(source_path, destination)
            return destination

        stem = source_path.stem
        suffix = source_path.suffix
        index = 1
        while True:
            candidate = target_dir / f"{stem}_{index}{suffix}"
            if not candidate.exists():
                shutil.copy2(source_path, candidate)
                return candidate
            index += 1

    async def _copy_active_assembly_with_references(
        target_assembly_path: str,
    ) -> dict[str, Any]:
        """Copy active assembly and resolved dependencies into target folder."""
        current_model = getattr(adapter, "currentModel", None)
        if current_model is None:
            raise ToolOperationError("No active model available to copy references.")
        if hasattr(adapter, "get_model_info"):
            # This copies without an adapter operation, so nothing else checks
            # that the assembly is still the active document.
            info = await adapter.get_model_info()
            facts = info.data if isinstance(info.data, dict) else {}
            if "document_conflict" in facts:
                raise ToolOperationError(facts["document_conflict"]["message"])
            if "document_conflict" in (info.metadata or {}):
                raise ToolOperationError(
                    info.error or "Document conflict: another document is active."
                )

        source_assembly_raw = _get_attr_or_call(current_model, "GetPathName")
        source_assembly = (
            Path(str(source_assembly_raw)) if source_assembly_raw else None
        )
        if source_assembly is None or not source_assembly.exists():
            raise ToolOperationError(
                "Active assembly must be saved before include_references=True can copy dependencies."
            )

        target_assembly = Path(target_assembly_path)
        target_dir = target_assembly.parent
        target_dir.mkdir(parents=True, exist_ok=True)

        dependency_callable = getattr(current_model, "GetDependencies2", None)
        if not callable(dependency_callable):
            raise ToolOperationError(
                "Adapter does not expose GetDependencies2; cannot copy assembly references in this mode."
            )

        try:
            raw_dependencies = dependency_callable(True, True, False)
        except Exception as exc:
            raise ToolOperationError(
                f"Failed to enumerate assembly dependencies: {exc}"
            ) from exc

        dependency_paths = _extract_dependency_paths(raw_dependencies)
        unique_sources: list[Path] = [source_assembly]
        for dep in dependency_paths:
            if dep not in unique_sources:
                unique_sources.append(dep)

        copied_files: list[str] = []
        missing_sources: list[str] = []

        for source in unique_sources:
            if not source.exists():
                missing_sources.append(str(source))
                continue

            if source.resolve(strict=False) == source_assembly.resolve(strict=False):
                shutil.copy2(source, target_assembly)
                copied_files.append(str(target_assembly))
            else:
                copied_target = _copy_with_collision_handling(source, target_dir)
                copied_files.append(str(copied_target))

        copied_files = sorted(copied_files)
        return {
            "status": "success",
            "message": f"Assembly and references copied to: {target_dir}",
            "file_path": str(target_assembly),
            "copied_file_count": len(copied_files),
            "copied_files": copied_files,
            "missing_source_files": missing_sources,
            "copy_method": "tool_dependency_copy",
        }

    async def _export_as(
        input_data: SaveFileInput | SaveAsInput, format_type: str
    ) -> dict[str, Any]:
        """Use the same model export path for both save tools."""
        require_capability(
            adapter,
            "export_file",
            "Active adapter does not support save_file or export_file; "
            f"no file was saved as {input_data.file_path}.",
        )
        result = await adapter.export_file(
            input_data.file_path,
            format_type,
            **({"selected_only": True} if input_data.selected_only else {}),
        )
        require_success(result, "Failed to export file")
        return {
            "status": "success",
            **export_selection(result),
            "message": f"File exported as: {input_data.file_path}",
            "file_path": input_data.file_path,
            "format": format_type,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def save_file(input_data: SaveFileInput) -> dict[str, Any]:
        """Save the active document, to its own path or to a new path in its own format.

        Use it after changes you want to keep. For a part or an assembly with checks on
        the target path (folder exists, no accidental overwrite), use `save_part` or
        `save_assembly`; to write another format, use `save_as` or an `export_*` tool.
        Needs: an open, active document, already saved once unless you give a path.
        Changes: writes the file; a different file at `file_path` is replaced. Returns:
        `data` from the save (usually empty).

        Args:
            input_data: The save. Nothing is required: give `file_path` to save to a
                new path, or omit it to save in place; `force_save` is not used.

        Returns:
            dict[str, Any]: The save result.
        """
        input_data = _coerce_input(SaveFileInput, input_data)
        model_format = MODEL_EXTENSIONS.get(
            Path(input_data.file_path or "").suffix.lower()
        )
        if model_format:
            return await _export_as(input_data, model_format)
        require_capability(
            adapter,
            "save_file",
            "Active adapter does not support save_file; the file was not saved.",
        )
        result = await adapter.save_file(input_data.file_path)
        require_success(result, "Failed to save file")
        return {
            "status": "success",
            "message": "File saved successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def save_as(input_data: SaveAsInput) -> dict[str, Any]:
        """Save the active document under a new path, as a SolidWorks file or in an exchange format such as STEP or IGES.

        For a SolidWorks format (solidworks, sldprt, sldasm, slddrw) it saves a copy
        like File > Save As; any other `format_type` is passed to the exporter. For one
        known format with its options, prefer `export_step`, `export_stl` and the other
        `export_*` tools. Needs: an open, active document. Changes: writes the file. A
        file already at `file_path` is refused unless it is the document's own or
        `overwrite` is on. Returns: `file_path` and `format`.

        Args:
            input_data: The target. `file_path` is required; `format_type` defaults
                to "solidworks" and `overwrite` to off.

        Returns:
            dict[str, Any]: The path written.
        """
        input_data = _coerce_input(SaveAsInput, input_data)
        if not input_data.overwrite and os.path.exists(input_data.file_path):
            # Its own file is the one it may always write.
            own = await _is_active(input_data.file_path)
            _refuse_existing(input_data.file_path, overwrite=own)
        format_type = MODEL_EXTENSIONS.get(
            Path(input_data.file_path).suffix.lower(), input_data.format_type
        )
        if hasattr(adapter, "save_file") and format_type.lower() in {
            "solidworks",
            "sldprt",
            "sldasm",
            "slddrw",
        }:
            result = await adapter.save_file(input_data.file_path)
            require_success(result, "Failed to save file")
            return {
                "status": "success",
                "message": f"File saved as: {input_data.file_path}",
                "file_path": input_data.file_path,
                "format": input_data.format_type,
                "execution_time": result.execution_time,
            }

        return await _export_as(input_data, format_type)

    @mcp.tool()
    async def get_file_properties() -> dict[str, Any]:
        """Report the active document's file details: name, path, size, dates, type, configuration and unsaved changes.

        Use it to check what is open and whether it has unsaved changes before saving or
        closing. For the model itself (rebuild status included), use `get_model_info`;
        for custom properties, use `get_custom_properties`. Needs: an open, active
        document. Read-only. Returns: `properties` with `file_name`, `file_path`,
        `file_size_bytes`, `created_date` and `modified_date` (Unix timestamps; empty
        for a document never saved), `document_type`, `configuration`, `is_dirty` and
        `feature_count`.
        """
        require_capability(
            adapter, "get_model_info", "Active adapter does not support model metadata"
        )

        result = await adapter.get_model_info()
        if not result.is_success or not isinstance(result.data, dict):
            raise ToolOperationError(result.error or "No active SolidWorks document")

        model_info = dict(result.data)
        raw_path = str(model_info.get("path") or "")
        file_path = Path(raw_path) if raw_path else None
        properties: dict[str, Any] = {
            "file_name": (
                file_path.name
                if file_path is not None
                else str(model_info.get("title") or "")
            ),
            "file_path": raw_path,
            "file_size_bytes": None,
            "created_date": None,
            "modified_date": None,
            "document_type": model_info.get("type"),
            "configuration": model_info.get("configuration"),
            "is_dirty": model_info.get("is_dirty"),
            "feature_count": model_info.get("feature_count"),
        }
        if "document_conflict" in model_info:
            properties["document_conflict"] = model_info["document_conflict"]

        if file_path is not None and file_path.is_file():
            stat = file_path.stat()
            properties.update(
                {
                    "file_size_bytes": stat.st_size,
                    "created_date": stat.st_ctime,
                    "modified_date": stat.st_mtime,
                }
            )

        return {
            "status": "success",
            "properties": properties,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def get_model_info() -> dict[str, Any]:
        """Report the active document's title, path, type, active configuration, unsaved changes, feature count and rebuild status.

        Use it first in a session, to see which document is active. For file size and dates, use
        `get_file_properties`; for every open document, use `list_open_documents`.
        Needs: an open document. Read-only. Returns: `model_info` with `title`, `path`,
        `type`, `configuration`, `is_dirty`, `feature_count`, `rebuild_status` (0
        rebuilt, 1 a feature needs a rebuild, 2 a frozen feature does) and
        `needs_rebuild` (true when `rebuild_status` is not 0; `rebuild_model` clears it).
        `document_conflict` is added when another document was activated in the
        SolidWorks window: the reply describes that one, the tools refuse to work, and
        `activate_document` settles which of the two is meant.
        """
        require_capability(
            adapter, "get_model_info", "Active adapter does not support get_model_info"
        )
        result = await adapter.get_model_info()
        require_success(result, "Failed to get model info")
        return {
            "status": "success",
            "model_info": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_features(input_data: ListFeaturesInput) -> dict[str, Any]:
        """List the feature tree of the active part or assembly, in order.

        Use it before editing a model, to find a feature's exact name for
        `delete_feature`, `suppress_feature` or `rename_feature`. For an assembly it
        also lists each component's features, down to `max_assembly_depth` levels.
        Needs: an open part or assembly. Read-only. Returns: `features` (each with
        `name`, `type`, `suppressed` and, in an assembly, `component`), `count`, and
        `assembly_tree`, the same list grouped by component.

        Args:
            input_data: What to list. Nothing is required: `include_suppressed`
                (off) and `max_assembly_depth` (2) have defaults.

        Returns:
            dict[str, Any]: The feature list.
        """
        input_data = _coerce_input(ListFeaturesInput, input_data)
        require_capability(
            adapter, "list_features", "Active adapter does not support list_features"
        )
        result = await adapter.list_features(
            include_suppressed=input_data.include_suppressed,
            max_assembly_depth=input_data.max_assembly_depth,
        )
        require_success(result, "Failed to list features")
        return {
            "status": "success",
            "features": result.data or [],
            "count": len(result.data or []),
            # Additive, derived view of the same flat "features"
            # list above - grouped by component/sub-component
            # for callers that want the assembly structure
            # rather than a flat tag-and-scan. Does not change
            # the meaning of "features"/"count".
            "assembly_tree": build_component_tree(result.data),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def get_selected_entities() -> dict[str, Any]:
        """Describe the faces, edges and vertices selected in the SolidWorks window right now.

        Use it when the user has clicked something and says "this face": it reads the
        selection instead of guessing from a screenshot. To select edges yourself, use
        `select_face_edges`. Needs: an open document. Read-only. Returns: `entities`
        (each with `index` and `type`; a face adds `bounding_box_mm`, `center_mm`,
        `area_mm2` and `normal` when flat, an edge `start_mm`, `end_mm` and
        straight-line `length_mm`, a vertex `point_mm`) and `count`.
        """
        require_capability(
            adapter,
            "get_selected_entities",
            "Active adapter does not support get_selected_entities",
        )
        result = await adapter.get_selected_entities()
        require_success(result, "Failed to get selected entities")
        return {
            "status": "success",
            "entities": result.data or [],
            "count": len(result.data or []),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def classify_feature_tree(
        input_data: ClassifyFeatureTreeInput,
    ) -> dict[str, Any]:
        """Classify the active model's kind (part, sheet metal, assembly, drawing and so on) from its feature tree, and suggest how to work on it.

        Use it before rebuilding or editing an unfamiliar model, to pick a workflow. It
        reads the model unless you pass `model_info` and `features` you already have
        (from `get_model_info` and `list_features`). Needs: an open document, unless
        both are passed. Read-only. Returns: `classification` with `family`,
        `recommended_workflow`, `confidence`, `needs_vba`, `evidence`, `warnings`,
        `next_actions` and `feature_count`, plus the `model_info` and `features` used.

        Args:
            input_data: What to classify. Nothing is required: pass `model_info`
                and `features` to classify them without reading the model;
                `include_suppressed` is off by default.

        Returns:
            dict[str, Any]: The classification.
        """
        input_data = _coerce_input(ClassifyFeatureTreeInput, input_data)
        model_info = input_data.model_info
        features = input_data.features
        execution_time = 0.0

        if model_info is None and hasattr(adapter, "get_model_info"):
            model_result = await adapter.get_model_info()
            if model_result.is_success:
                model_info = model_result.data
                execution_time = max(execution_time, model_result.execution_time or 0.0)

        if features is None:
            if hasattr(adapter, "list_features"):
                feature_result = await adapter.list_features(
                    include_suppressed=input_data.include_suppressed
                )
                if feature_result.is_success:
                    features = feature_result.data or []
                    execution_time = max(
                        execution_time, feature_result.execution_time or 0.0
                    )
                else:
                    raise ToolOperationError(
                        feature_result.error
                        or "Failed to list features for classification"
                    )
            else:
                raise UnsupportedOperationError(
                    "Active adapter does not support list_features"
                )

        classification = classify_feature_tree_snapshot(model_info, features or [])  # type: ignore[arg-type]
        return {
            "status": "success",
            "classification": classification,
            "model_info": model_info or {},
            "features": features or [],
            "execution_time": execution_time,
        }

    @mcp.tool()
    async def list_configurations() -> dict[str, Any]:
        """List the names of the active model's configurations.

        Use it to see which configurations a part or assembly has. Needs: an open part
        or assembly. Read-only. Returns: `configurations` (names) and `count`.
        `get_model_info` says which one is active.
        """
        require_capability(
            adapter,
            "list_configurations",
            "Active adapter does not support list_configurations",
        )
        result = await adapter.list_configurations()
        require_success(result, "Failed to list configurations")
        return {
            "status": "success",
            "configurations": result.data or [],
            "count": len(result.data or []),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def manage_file_properties(input_data: FileOperationInput) -> dict[str, Any]:
        """Read or change the file-level properties of a SolidWorks file on disk.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. To read or
        set custom properties on the active model today, use `get_custom_properties` and
        `set_custom_property`. Changes: once available, the file's properties. Returns:
        once available, the properties under `data`.

        Args:
            input_data: The operation. `operation` is required; `file_path` or
                `source_path`, `properties` and `include_system` have defaults.

        Returns:
            dict[str, Any]: The properties, or a `not_supported` error.
        """
        input_data = _coerce_input(FileOperationInput, input_data)
        require_capability(
            adapter,
            "manage_file_properties",
            "Active adapter does not support manage_file_properties; "
            f"no {input_data.operation} operation was performed.",
        )
        result = await adapter.manage_file_properties(input_data.model_dump())
        require_success(result, "Failed to manage file properties")
        return {
            "status": "success",
            "message": "File properties managed successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def convert_file_format(input_data: FormatConversionInput) -> dict[str, Any]:
        """Convert a SolidWorks part, assembly or drawing on disk to another format.

        One call instead of `open_model`, an `export_*` tool and `close_model`.
        The file is opened silently, exported and closed again; a file that was
        already open is exported where it is and stays open, and the document
        that was active before is active again afterwards. `target_format` is
        step, iges, stl, parasolid, sat, 3mf, amf, ifc, vda, glb or jpg for a
        part or assembly; pdf, dwg or jpg for a drawing. The output goes beside
        the source with the format's extension unless `target_file` names it
        (an existing file is replaced). The written file is checked on disk.
        Changes: writes the converted file. Returns: `data` with `source_file`,
        `target_file`, `format`, `document_type`, `size_bytes`, `was_open` and
        `closed`; `warnings` when the source could not be closed or the earlier
        document could not be made active again.

        Args:
            input_data: The conversion. `source_file` and `target_format` are
                required; `target_file` (or `output_path`) is optional.
                `quality`, `units` and `conversion_options` are not used.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = _coerce_input(FormatConversionInput, input_data)
        require_capability(
            adapter,
            "convert_file_format",
            "Active adapter does not support convert_file_format; "
            f"{input_data.source_file} was not converted.",
        )
        result = await adapter.convert_file_format(
            input_data.source_file,
            input_data.target_format,
            input_data.target_file or input_data.output_path,
            **({"selected_only": True} if input_data.selected_only else {}),
        )
        require_success(result, "Failed to convert file format")
        data = result.data or {}
        return {
            "status": "success",
            "message": (
                f"Converted {os.path.basename(str(data.get('source_file')))} to "
                f"{data.get('format')}: {data.get('target_file')} "
                f"({data.get('size_bytes')} bytes)"
                + "".join(f". Note: {text}" for text in data.get("warnings", ()))
            ),
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def batch_file_operations(input_data: FileOperationInput) -> dict[str, Any]:
        """Copy, move, rename or delete SolidWorks files on disk in one call.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. To copy an
        assembly with every part it uses, use `pack_and_go_assembly`. Changes: once
        available, copies, moves, renames or deletes files. Returns: once available, a
        per-file result under `data`.

        Args:
            input_data: The operation. `operation` (copy, move, delete or rename) is
                required; `source_path`, `target_path` and `parameters` have
                defaults.

        Returns:
            dict[str, Any]: The results, or a `not_supported` error.
        """
        input_data = _coerce_input(FileOperationInput, input_data)
        require_capability(
            adapter,
            "batch_file_operations",
            "Active adapter does not support batch_file_operations; "
            f"no {input_data.operation} batch operation was performed.",
        )
        result = await adapter.batch_file_operations(input_data.model_dump())
        require_success(result, "Failed to run batch file operations")
        return {
            "status": "success",
            "message": "Batch file operations completed successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def load_part(input_data: LoadPartInput) -> dict[str, Any]:
        """Open a part (.sldprt) from disk and make it the active document.

        Use it to start work on an existing part; for any document type, use
        `open_model`, and to switch to a document that is already open, use
        `activate_document`. A path that isn't a .sldprt is refused. Needs: the file on
        disk. Changes: opens the part (no file is written). Returns: `model` with
        `name`, `type`, `path` and `configuration`.

        Args:
            input_data: The part. `file_path` (a .sldprt) is required.

        Returns:
            dict[str, Any]: The opened part.
        """
        input_data = _coerce_input(LoadPartInput, input_data)
        # Ensure file path ends with .sldprt
        file_path = input_data.file_path
        if not file_path.lower().endswith(".sldprt"):
            raise InvalidInputError(f"File must be a .sldprt part file: {file_path}")

        result = await adapter.open_model(file_path)
        require_success(result, context="Failed to load part")
        model = result.data
        title = _result_value(model, "title", "name", default=file_path)
        path = _result_value(model, "path", "file_path", default=file_path)
        configuration = _result_value(model, "configuration", default="Default")
        return {
            "status": "success",
            "message": f"Loaded part: {title}",
            "model": {
                "name": title,
                "type": "Part",
                "path": path,
                "configuration": configuration,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def import_model(input_data: ImportModelInput) -> dict[str, Any]:
        """Open a STEP, IGES or Parasolid file (supplier geometry) as a SOLIDWORKS part or assembly.

        The geometry is imported (not linked), made the active document, and
        read back so you can check it: measure it, add features, or save it
        with `save_as` and insert it into an assembly. Needs: the file on
        disk. Changes: opens a new document (and writes `save_as` when
        given; a file already there is refused unless `overwrite` is on).
        Returns: `data` with `document_type`, `format`, `title`,
        `solid_bodies`, `surface_bodies`, `volume_mm3`, `bounding_box_mm`,
        `errors`, `warnings`, `problems` and `saved_as`. For parts, `body_names`
        lists solids first, followed by sheets. Body indexes start at one.

        Args:
            input_data: `file_path` is required. Use `bodies` to keep selected part bodies before `save_as`.

        Returns:
            dict[str, Any]: The imported model, read back.
        """
        input_data = _coerce_input(ImportModelInput, input_data)
        _refuse_existing(input_data.save_as, input_data.overwrite)
        require_capability(
            adapter,
            "import_model",
            "The active adapter does not support import_model; nothing was opened.",
        )
        result = await adapter.import_model(
            input_data.file_path, input_data.save_as, input_data.bodies
        )
        require_success(result, context="Failed to import the model")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Imported {data.get('format')} as a {data.get('document_type')} "
            f"({data.get('solid_body_count')} body(ies), {data.get('volume_mm3')} mm³, "
            f"box {data.get('bounding_box_mm')} mm)"
            + (f"; saved as {data['saved_as']}" if data.get("saved_as") else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def import_dxf(input_data: ImportDxfInput) -> dict[str, Any]:
        """Import a 2-D DXF or DWG file into a new part as a sketch, ready to extrude.

        For a profile drawn in another CAD tool: the lines, arcs and splines
        land in a sketch of a new part (on the Front Plane), in the file's
        `unit`. Check `size_mm` against the drawing, then `create_extrusion`
        uses the sketch. SolidWorks only imports into a new document: an empty,
        unsaved part active beforehand (from `create_part`) is closed and its
        name given to the import (`replaced_part`); its units are not kept.
        Needs: the file on disk. Changes: opens a new part (and writes
        `save_as` when given; a file already there is refused unless
        `overwrite` is on). Returns: `data` with `sketch`, `segments`
        (counts by kind), `segment_count`, `size_mm` (width, height),
        `title`, `replaced_part` and `saved_as`.

        Args:
            input_data: `file_path` is required; `unit`, `save_as` and
                `overwrite` optional.

        Returns:
            dict[str, Any]: The imported sketch, read back.
        """
        input_data = _coerce_input(ImportDxfInput, input_data)
        _refuse_existing(input_data.save_as, input_data.overwrite)
        require_capability(
            adapter,
            "import_dxf",
            "The active adapter does not support import_dxf; nothing was opened.",
        )
        result = await adapter.import_dxf(
            input_data.file_path, input_data.unit, input_data.save_as
        )
        require_success(result, context="Failed to import the DXF")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Imported {data.get('format')} into sketch {data.get('sketch')}: "
            f"{data.get('segment_count')} segments, {data.get('size_mm')} mm"
            + (f"; saved as {data['saved_as']}" if data.get("saved_as") else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_references(input_data: ListReferencesInput) -> dict[str, Any]:
        """List the files an assembly, drawing or part on disk references, and which are missing.

        Use it before opening a moved or copied assembly, or to find broken
        references; `replace_reference` repoints one. Works on a closed
        file. A reference on another computer's network share is listed
        with `network_path` true and `missing` null: looking for it would
        contact the computer the file names. Needs: the file on disk.
        Read-only. Returns: `data` with `references` (`name`, `path`,
        `missing`), `count` and `missing`.

        Args:
            input_data: `document_path` is required; `all_levels` is optional.

        Returns:
            dict[str, Any]: The references.
        """
        input_data = _coerce_input(ListReferencesInput, input_data)
        require_capability(
            adapter,
            "list_references",
            "The active adapter does not support list_references.",
        )
        result = await adapter.list_references(
            input_data.document_path, input_data.all_levels
        )
        require_success(result, context="Failed to list the references")
        data = result.data or {}
        missing = data.get("missing") or []
        remote = sum(1 for r in data.get("references") or [] if r.get("network_path"))
        return {
            "status": "success",
            "message": f"{data.get('count')} reference(s), {len(missing)} missing"
            + (f": {', '.join(missing)}" if missing else "")
            + (f"; {remote} on another computer, not looked up" if remote else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def replace_reference(input_data: ReplaceReferenceInput) -> dict[str, Any]:
        """Point a closed assembly or drawing at a different file in place of one it references.

        Repairs a broken reference (a moved or renamed part) or swaps a part
        for another of the same type. The document must be closed
        (close_model). Mates to the old part's faces may need fixing after.
        Needs: the document and the new file on disk. Changes: the document
        file. Returns: `data` with the references read back, `replaced` and
        `with`.

        Args:
            input_data: `document_path`, `old_reference` and `new_reference`
                are required.

        Returns:
            dict[str, Any]: The references, read back.
        """
        input_data = _coerce_input(ReplaceReferenceInput, input_data)
        require_capability(
            adapter,
            "replace_reference",
            "The active adapter does not support replace_reference; nothing was "
            "changed.",
        )
        result = await adapter.replace_reference(
            input_data.document_path,
            input_data.old_reference,
            input_data.new_reference,
        )
        require_success(result, context="Failed to replace the reference")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Replaced {data.get('replaced')} with {data.get('with')} in "
            f"{data.get('document')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def replace_references(input_data: ReplaceReferencesInput) -> dict[str, Any]:
        """Repoint many file references in closed documents after checking every target.

        Give either replacements (old and new paths) or folder_map (keep each
        filename under its new folder). Set all_levels to edit nested assemblies.
        Needs: closed documents and existing targets. Changes: files on disk.
        Returns: replaced count, unchanged paths, masked_by_open and documents
        read back. A write failure leaves earlier replacements in place.

        Args:
            input_data: The document path and one mapping.

        Returns:
            dict[str, Any]: The batch result.
        """
        request = _coerce_input(ReplaceReferencesInput, input_data)
        require_capability(
            adapter,
            "replace_references",
            "The active adapter does not support replace_references.",
        )
        swaps = (
            None
            if request.replacements is None
            else [{"old": item.old, "new": item.new} for item in request.replacements]
        )
        result = await adapter.replace_references(
            request.document_path, swaps, request.folder_map, request.all_levels
        )
        require_success(result, context="Failed to replace references")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Replaced {data.get('replaced')} reference(s).",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def load_assembly(input_data: LoadAssemblyInput) -> dict[str, Any]:
        """Open an assembly (.sldasm) from disk and make it the active document.

        Use it to start work on an existing assembly; for any document type, use
        `open_model`, and to switch to a document that is already open, use
        `activate_document`. A path that isn't a .sldasm is refused. Needs: the file on
        disk. Changes: opens the assembly (no file is written). Returns: `model` with
        `name`, `type`, `path` and `configuration`.

        Args:
            input_data: The assembly. `file_path` (a .sldasm) is required.

        Returns:
            dict[str, Any]: The opened assembly.
        """
        input_data = _coerce_input(LoadAssemblyInput, input_data)
        # Ensure file path ends with .sldasm
        file_path = input_data.file_path
        if not file_path.lower().endswith(".sldasm"):
            raise InvalidInputError(
                f"File must be a .sldasm assembly file: {file_path}"
            )

        result = await adapter.open_model(file_path)
        require_success(result, context="Failed to load assembly")
        model = result.data
        title = _result_value(model, "title", "name", default=file_path)
        path = _result_value(model, "path", "file_path", default=file_path)
        configuration = _result_value(model, "configuration", default="Default")
        return {
            "status": "success",
            "message": f"Loaded assembly: {title}",
            "model": {
                "name": title,
                "type": "Assembly",
                "path": path,
                "configuration": configuration,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def save_part(input_data: SavePartInput | None = None) -> dict[str, Any]:
        """Save the active part in place, or as a new .sldprt with the target path checked first.

        Before writing to a new path it checks the folder exists and is writable,
        changes the extension to .sldprt, and refuses an existing file unless
        `overwrite` is on. For an assembly, use `save_assembly`; for other formats, use
        `save_as` or an `export_*` tool. Needs: an open, active part. Changes: writes
        the part file. Returns: `file_path` when saved to a new path.

        Args:
            input_data: The save. Nothing is required: give `file_path` for a new
                path or omit it to save in place; `overwrite` is off.

        Returns:
            dict[str, Any]: The save result.
        """
        if input_data is None:
            input_data = SavePartInput()
        else:
            input_data = _coerce_input(SavePartInput, input_data)

        # If file_path provided, use save_as; otherwise use regular save
        if input_data.file_path:
            file_path = _prepare_save_target(
                input_data.file_path,
                required_extension=".sldprt",
                overwrite=input_data.overwrite,
            )

            result = await adapter.save_file(file_path)
            require_success(result, context="Failed to save part")
            return {
                "status": "success",
                "message": f"Part saved as: {file_path}",
                "file_path": file_path,
                "execution_time": result.execution_time,
            }
        else:
            # Save to current location
            result = await adapter.save_file(None)
            require_success(result, context="Failed to save part")
            return {
                "status": "success",
                "message": "Part saved successfully",
                "execution_time": result.execution_time,
            }

    @mcp.tool()
    async def save_assembly(
        input_data: SaveAssemblyInput | None = None,
    ) -> dict[str, Any]:
        """Save the active assembly in place, or as a new .sldasm, optionally copying the parts it uses alongside.

        Before writing to a new path it checks the folder exists and is writable,
        changes the extension to .sldasm, and refuses an existing file unless
        `overwrite` is on. With `include_references`, it instead copies the assembly
        file as last saved, and the files it references, into the new folder; unsaved
        changes are left out and references are not updated. For a self-contained copy,
        use `pack_and_go_assembly`. Needs: an open, active assembly, saved once for
        `include_references`. Changes: writes the assembly file (and copies). Returns:
        `file_path`, plus `copied_files` and `missing_source_files` when copying
        references.

        Args:
            input_data: The save. Nothing is required: give `file_path` for a new
                path or omit it to save in place; `overwrite` and
                `include_references` are off. Set `save_references` to save modified
                open references silently and return `saved_documents`.

        Returns:
            dict[str, Any]: The save result.
        """
        if input_data is None:
            input_data = SaveAssemblyInput()
        else:
            input_data = _coerce_input(SaveAssemblyInput, input_data)

        if input_data.save_references:
            if input_data.include_references:
                raise InvalidInputError(
                    "save_references requires include_references to be off. Copying uses the last saved files."
                )
            require_capability(
                adapter,
                "save_assembly_references",
                "The active adapter does not support saving references.",
            )
            target = (
                _prepare_save_target(
                    input_data.file_path,
                    required_extension=".sldasm",
                    overwrite=input_data.overwrite,
                )
                if input_data.file_path
                else None
            )
            result = await adapter.save_assembly_references(target)
            require_success(result, context="Failed to save assembly and references")
            return {
                "status": "success",
                "message": "Saved assembly and modified references.",
                **(result.data or {}),
                "execution_time": result.execution_time,
            }

        if input_data.file_path:
            file_path = _prepare_save_target(
                input_data.file_path,
                required_extension=".sldasm",
                overwrite=input_data.overwrite,
            )

            if input_data.include_references:
                return await _copy_active_assembly_with_references(file_path)

            result = await adapter.save_file(file_path)
            require_success(result, context="Failed to save assembly")
            return {
                "status": "success",
                "message": f"Assembly saved as: {file_path}",
                "file_path": file_path,
                "execution_time": result.execution_time,
            }
        else:
            # Save to current location
            result = await adapter.save_file(None)
            require_success(result, context="Failed to save assembly")
            return {
                "status": "success",
                "message": "Assembly saved successfully",
                "execution_time": result.execution_time,
            }

    @mcp.tool()
    async def pack_and_go_assembly(
        input_data: PackAndGoInput | None = None,
    ) -> dict[str, Any]:
        """Copy an assembly and every file it uses, at every level, into one folder, with the copies pointing at each other (Pack and Go).

        Use it to hand over or archive an assembly as a self-contained folder. Files
        are copied as saved: it refuses while one of them has unsaved changes, and
        when a file is missing. Two files with the same name get `_2`, `_3`
        (listed in `renamed`). Every copy's references are read back and must be
        files in the folder. It refuses a folder that already has files unless
        `overwrite` is on, and always one that holds the originals. It can add an
        isometric PNG preview when the assembly is the active document. Needs: the
        .sldasm on disk. Changes: writes the copies into `target_dir`, creating it if
        needed; the originals are unchanged. Returns: `source_assembly`,
        `target_dir`, `source_files`, `copied_files`, `renamed`, `relinked`,
        `references_checked` and, with a preview, `preview_image` (null, with the
        reason in `preview_note`, when none was made).

        Args:
            input_data: The copy. `source_path` (a .sldasm) and `target_dir` are
                required; `export_preview` and `overwrite` are off.

        Returns:
            dict[str, Any]: The files copied.
        """
        if input_data is None:
            input_data = PackAndGoInput(source_path="", target_dir="")
        else:
            input_data = _coerce_input(PackAndGoInput, input_data)

        from pathlib import Path as _Path

        source = _Path(input_data.source_path)
        out_dir = _Path(input_data.target_dir)

        if not source.exists():
            raise ToolOperationError(f"Source assembly not found: {source}")

        if not source.suffix.lower() == ".sldasm":
            raise InvalidInputError(
                f"source_path must be a .sldasm file, got: {source.suffix}"
            )

        if not input_data.overwrite and out_dir.exists() and any(out_dir.iterdir()):
            raise InvalidInputError(
                f"target_dir already contains files: {out_dir}. "
                "Set overwrite=True to replace them."
            )

        result = await adapter.pack_and_go_assembly(  # type: ignore[attr-defined]
            source_path=str(source),
            target_dir=str(out_dir),
        )

        require_success(result)

        report: dict[str, Any] = {
            "status": "success",
            "method": "native_pack_and_go",
            "execution_time": result.execution_time,
            **result.data,
        }

        if input_data.export_preview and not await _is_active(source):
            report["preview_image"] = None
            report["preview_note"] = (
                f"No preview: {source} is not the active document. Open it "
                "(open_model), then use export_image."
            )
        elif input_data.export_preview:
            preview_path = out_dir / "assembly_preview.png"
            img_result = await adapter.export_image(
                {
                    "file_path": str(preview_path),
                    "format_type": "png",
                    "width": 1600,
                    "height": 1000,
                    "view_orientation": "isometric",
                }
            )
            report["preview_image"] = (
                str(preview_path) if img_result.is_success else None
            )
            if not img_result.is_success:
                report["preview_note"] = f"No preview: {img_result.error}"

        return report

    @mcp.tool()
    async def clear_selection() -> dict[str, Any]:
        """Clear the active document's selection and verify that nothing remains selected.

        Whole-model exports already do this. Needs: an active document.
        Changes: clears all selection marks. Returns: selection_count, which must be zero.
        """
        result = await adapter.clear_selection()
        require_success(result, context="Failed to clear selection")
        return {
            "status": "success",
            "message": "Selection cleared: nothing is selected",
            "execution_time": result.execution_time,
            **(result.data or {}),
        }

    @mcp.tool()
    async def list_unsaved_documents() -> dict[str, Any]:
        """List modified and never-saved documents without switching the active document.

        Use before saving or restarting. Needs: SolidWorks running. Read-only.
        Returns: documents with title, path, type, modified and never_saved,
        their count and the total open_count.
        """
        result = await adapter.list_unsaved_documents()
        require_success(result, context="Failed to list unsaved documents")
        data = result.data or {}
        docs = data.get("documents") or []
        names = ", ".join(
            str(d.get("title")) + (" (never saved)" if d.get("never_saved") else "")
            for d in docs
        )
        return {
            "status": "success",
            "message": (
                f"{len(docs)} of {data.get('open_count', 0)} open document(s) "
                f"unsaved: {names}"
                if docs
                else f"No unsaved documents ({data.get('open_count', 0)} open)"
            ),
            "execution_time": result.execution_time,
            **(result.data or {}),
        }

    @mcp.tool()
    async def get_solidworks_health() -> dict[str, Any]:
        """Check SolidWorks memory, COM response time, open documents and modal dialogs.

        Needs: SolidWorks running. Read-only. Returns: pid, working_set_mb,
        private_mb, revision, responding, response_ms, open_count, modified_count,
        active_document, dialog_open and warnings. A blocked COM call can delay this check.
        """
        result = await adapter.get_solidworks_health()
        require_success(
            result, context="Failed to read SolidWorks health", with_data=True
        )
        data = result.data or {}
        warnings = data.get("warnings") or []
        return {
            "status": "success",
            "message": (
                f"SolidWorks {data.get('revision')} answered in "
                f"{float(data.get('response_ms') or 0):.0f} ms; "
                f"{float(data.get('working_set_mb') or 0):,.0f} MB in use, "
                f"{data.get('open_count', 0)} open, "
                f"{data.get('modified_count', 0)} unsaved"
                + (f"; {'; '.join(warnings)}" if warnings else "")
            ),
            "execution_time": result.execution_time,
            **(result.data or {}),
        }

    @mcp.tool()
    async def restart_solidworks(
        input_data: RestartSolidWorksInput | None = None,
    ) -> dict[str, Any]:
        """Close SolidWorks, start it again, reconnect and reopen the documents that were open.

        Use when SolidWorks has slowed down (get_solidworks_health) or stopped
        answering. Refused while any document is unsaved or was never saved:
        it lists them (list_unsaved_documents gives the same list).
        Changes: ends the SolidWorks process and starts a new one; takes about
        a minute. Returns: old_pid, new_pid, seconds, reopened, failed and
        active_document.

        Args:
            input_data: Optional reopen (true) and timeout_seconds (300).

        Returns:
            dict[str, Any]: The restart, with what was reopened.
        """
        args = normalize_input(input_data or {}, RestartSolidWorksInput)
        require_capability(
            adapter,
            "restart_solidworks",
            "The active adapter does not support restart_solidworks.",
        )
        result = await adapter.restart_solidworks(args.reopen, args.timeout_seconds)
        require_success(result, context="Failed to restart SolidWorks", with_data=True)
        data = result.data or {}
        failed = data.get("failed") or []
        reopened = data.get("reopened") or []
        message = (
            f"SolidWorks restarted in {data.get('seconds')} s "
            f"(process {data.get('old_pid')} -> {data.get('new_pid')}); "
            f"reopened {len(reopened)} document(s)"
        )
        if failed:
            message += "; could not reopen: " + ", ".join(
                f"{d['title']} ({d['error']})" for d in failed
            )
        return {
            "status": "success",
            "message": message,
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_open_documents() -> dict[str, Any]:
        """List every document open in SolidWorks and say which one is active.

        Use it before `activate_document`, or when tool calls seem to act on the wrong
        document. Needs: SolidWorks running. Read-only. Returns: `documents` (each with
        `title`, `path`, `type` and `is_active`) and `count`.
        """
        result = await adapter.list_open_documents()
        require_success(result, context="Failed to list open documents")
        docs = result.data if isinstance(result.data, list) else []
        active = next((d.get("title") for d in docs if d.get("is_active")), None)
        return {
            "status": "success",
            "message": (
                f"{len(docs)} document(s) open"
                + (f"; active: {active}" if active else "")
            ),
            "documents": docs,
            "count": len(docs),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def activate_document(
        input_data: ActivateDocumentInput,
    ) -> dict[str, Any]:
        """Make an already-open document the active one, so the next tools act on it.

        Match it by window title, full path or file name (not case-sensitive); see
        `list_open_documents`. To open a file that isn't open yet, use `open_model`.
        Needs: the document open in SolidWorks. Changes: the active document. Returns:
        `data` with `activated` (the title) and `verified` (read back from SolidWorks;
        null when it couldn't be read). No match is an error that lists the open
        documents.

        Args:
            input_data: The document. `title_or_path` is required.

        Returns:
            dict[str, Any]: The activated document.
        """
        input_data = _coerce_input(ActivateDocumentInput, input_data)
        result = await adapter.activate_document(input_data.title_or_path)
        require_success(result, context="Failed to activate document")
        data = result.data if isinstance(result.data, dict) else {}
        activated = data.get("activated", input_data.title_or_path)
        message = f"Activated {activated}"
        if data.get("verified") is None:
            message += " (could not be read back to confirm)"
        return {
            "status": "success",
            "message": message,
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def save_body_as_part(
        input_data: SaveBodyAsPartInput,
    ) -> dict[str, Any]:
        """Save one solid body of the active multibody part as a new part file (Insert > Features > Save Bodies).

        Use it to split a multibody part into parts, e.g. after `create_extrusion`
        without merging. Needs: an open, active part with the named body and an existing
        target folder. Changes: adds a Save Bodies feature to the part (the body is then
        named after it: `feature` in the reply) and writes the new .sldprt, replacing
        one already there (kept if nothing is written); the part stays active, so the
        next body can follow. Returns: `data` with `body`, `file_path`, `feature`,
        `solid_bodies` (every body name, to correct a wrong one) and, when a file was
        replaced, `replaced_existing`.

        Args:
            input_data: The body. `body_name` and `file_path` (a .sldprt) are
                required.

        Returns:
            dict[str, Any]: The file written.
        """
        require_capability(
            adapter,
            "save_body_as_part",
            "Active adapter does not support save_body_as_part; no file was written.",
        )
        input_data = _coerce_input(SaveBodyAsPartInput, input_data)
        result = await adapter.save_body_as_part(
            input_data.body_name, input_data.file_path
        )
        require_success(result, context="Failed to save body as part")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": (
                f"Saved body {input_data.body_name} to "
                f"{data.get('file_path', input_data.file_path)}"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    def application_result(result: Any, message: str) -> dict[str, Any]:
        require_success(
            result, context="Failed to manage SolidWorks application settings"
        )
        return {
            "status": "success",
            "message": message,
            "execution_time": result.execution_time,
            **result.data,
        }

    @mcp.tool()
    async def get_solidworks_options() -> dict[str, Any]:
        """Read nine performance, drawing, backup and recovery settings.

        Read-only. Save the returned options before using set_solidworks_options
        so you can restore them in the running SolidWorks session."""
        return application_result(
            await adapter.get_solidworks_options(), "Read SolidWorks options"
        )

    @mcp.tool()
    async def set_solidworks_options(
        input_data: SolidWorksOptionsInput,
    ) -> dict[str, Any]:
        """Tune application settings after saving the original values with get_solidworks_options.

        Changes: Only supplied preferences. Earlier writes remain if one fails.
        Returns before and after values for each requested setting."""
        options = normalize_input(input_data, SolidWorksOptionsInput).model_dump(
            exclude_unset=True
        )
        if not options or None in options.values():
            raise InvalidInputError(
                "Supply at least one option and omit unchanged keys instead of using null"
            )
        return application_result(
            await adapter.set_solidworks_options(options), "Updated SolidWorks options"
        )

    @mcp.tool()
    async def list_addins() -> dict[str, Any]:
        """List installed SolidWorks add-ins before using set_addin.

        Read-only. Each entry gives the name, CLSID, current load state and
        startup choice for the current user."""
        return application_result(
            await adapter.list_addins(), "Listed SolidWorks add-ins"
        )

    @mcp.tool()
    async def set_addin(input_data: SetAddinInput) -> dict[str, Any]:
        """Select an installed add-in by CLSID from list_addins. Only unload idle add-ins.

        Changes: The current session or the current user startup choice, or both.
        The session change runs first. Returns before and after states."""
        request = normalize_input(input_data, SetAddinInput)
        if request.loaded is None and request.load_at_startup is None:
            raise InvalidInputError("Supply loaded or load_at_startup")
        return application_result(
            await adapter.set_addin(
                request.clsid, request.loaded, request.load_at_startup
            ),
            "Updated SolidWorks add-in",
        )

    tool_count = 32  # Total number of registered tools in this module
    return tool_count
