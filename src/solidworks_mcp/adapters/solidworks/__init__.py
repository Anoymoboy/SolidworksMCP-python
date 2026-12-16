"""Grouped SolidWorks mixins for the PyWin32 adapter."""

from .appearance import SolidWorksAppearanceMixin
from .body_scale import SolidWorksScaleBodyMixin
from .bounding_box import SolidWorksBoundingBoxMixin
from .component_configuration import SolidWorksComponentConfigurationMixin
from .component_mass import SolidWorksComponentMassMixin
from .component_patterns import SolidWorksComponentPatternsMixin
from .component_transform import SolidWorksComponentTransformMixin
from .configurations import SolidWorksConfigurationsMixin
from .cut_features import SolidWorksCutFeaturesMixin
from .design_tables import SolidWorksDesignTablesMixin
from .display_states import SolidWorksDisplayStatesMixin
from .document_references import SolidWorksDocumentReferencesMixin
from .documentation import SolidWorksDocumentationMixin
from .drawing_annotations import SolidWorksDrawingAnnotationsMixin
from .drawing_balloons import SolidWorksDrawingBalloonsMixin
from .drawing_breaks import SolidWorksDrawingBreaksMixin
from .drawing_dimensions import SolidWorksDrawingDimensionsMixin
from .drawing_finish import SolidWorksDrawingFinishMixin
from .drawing_inspect import SolidWorksDrawingInspectMixin
from .drawing_layout import SolidWorksDrawingLayoutMixin
from .drawing_revisions import SolidWorksDrawingRevisionsMixin
from .drawing_sheet import SolidWorksDrawingSheetMixin
from .drawing_standard import SolidWorksDrawingStandardMixin
from .drawing_symbols import SolidWorksDrawingSymbolsMixin
from .drawing_tables import SolidWorksDrawingTablesMixin
from .drawing_views import SolidWorksDrawingViewsMixin
from .dxf_import import SolidWorksDxfImportMixin
from .equations import SolidWorksEquationsMixin
from .exploded_views import SolidWorksExplodedViewsMixin
from .features import SolidWorksFeaturesMixin
from .file_conversion import SolidWorksFileConversionMixin
from .flow_conditions import SolidWorksFlowConditionsMixin
from .flow_heat import SolidWorksFlowHeatMixin
from .flow_lids import SolidWorksFlowLidsMixin
from .flow_plot import SolidWorksFlowPlotMixin
from .flow_simulation import SolidWorksFlowSimulationMixin
from .geometry_analysis import SolidWorksGeometryAnalysisMixin
from .io import SolidWorksIOMixin
from .library_appearances import SolidWorksLibraryAppearancesMixin
from .mass_override import SolidWorksMassOverrideMixin
from .material_library import SolidWorksMaterialLibraryMixin
from .mates import SolidWorksMatesMixin
from .model_import import SolidWorksModelImportMixin
from .model_notes import SolidWorksModelNotesMixin
from .model_section import SolidWorksModelSectionMixin
from .model_view import SolidWorksModelViewMixin
from .mold_cavity import SolidWorksMoldCavityMixin
from .motion_study import SolidWorksMotionStudyMixin
from .part_features import SolidWorksPartFeaturesMixin
from .poses import SolidWorksPosesMixin
from .printing import SolidWorksPrintingMixin
from .ray_casting import SolidWorksRayCastingMixin
from .routing import SolidWorksRoutingMixin
from .selection import SolidWorksSelectionMixin
from .session_restart import SolidWorksSessionRestartMixin
from .sheet_metal import SolidWorksSheetMetalMixin
from .sheet_metal_convert import SolidWorksSheetMetalConvertMixin
from .sheet_metal_features import SolidWorksSheetMetalFeaturesMixin
from .sheet_metal_flange_edits import SolidWorksSheetMetalFlangeEditMixin
from .sheet_metal_flat_check import SolidWorksSheetMetalFlatCheckMixin
from .sheet_metal_folds import SolidWorksSheetMetalFoldMixin
from .sheet_metal_forming import SolidWorksSheetMetalFormingMixin
from .sheet_metal_gauge import SolidWorksSheetMetalGaugeMixin
from .simulation import SolidWorksSimulationMixin
from .simulation_assembly import SolidWorksSimulationAssemblyMixin
from .simulation_beams import SolidWorksSimulationBeamMixin
from .simulation_connectors import SolidWorksSimulationConnectorMixin
from .simulation_fatigue import SolidWorksSimulationFatigueMixin
from .simulation_probe import SolidWorksSimulationProbeMixin
from .simulation_setup import (
    SolidWorksSimulationMeshControlMixin,
    SolidWorksSimulationSetupMixin,
)
from .simulation_thermal import SolidWorksSimulationThermalMixin
from .simulation_transient import SolidWorksSimulationTransientMixin
from .sketch import SolidWorksSketchMixin
from .sketch_arcs import SolidWorksSketchArcsMixin
from .sketch_edits import SolidWorksSketchEditsMixin
from .sketch_intersect import SolidWorksSketchIntersectMixin
from .sketch_text import SolidWorksSketchTextMixin
from .surface_edits import SolidWorksSurfaceEditsMixin
from .surface_extras import SolidWorksSurfaceExtrasMixin
from .surface_faces import SolidWorksSurfaceFacesMixin
from .surface_full import SolidWorksSurfaceFullMixin
from .surfacing import SolidWorksSurfacingMixin
from .weldment_corners import SolidWorksWeldmentCornerMixin
from .weldment_cut_lists import SolidWorksWeldmentCutListMixin
from .weldments import SolidWorksWeldmentsMixin
from .wrap_feature import SolidWorksWrapMixin

__all__ = [
    "SolidWorksDocumentationMixin",
    "SolidWorksDrawingStandardMixin",
    "SolidWorksDrawingViewsMixin",
    "SolidWorksDrawingDimensionsMixin",
    "SolidWorksDrawingBalloonsMixin",
    "SolidWorksDrawingFinishMixin",
    "SolidWorksDrawingLayoutMixin",
    "SolidWorksDrawingRevisionsMixin",
    "SolidWorksDrawingAnnotationsMixin",
    "SolidWorksCutFeaturesMixin",
    "SolidWorksMatesMixin",
    "SolidWorksComponentMassMixin",
    "SolidWorksComponentPatternsMixin",
    "SolidWorksMoldCavityMixin",
    "SolidWorksComponentTransformMixin",
    "SolidWorksComponentConfigurationMixin",
    "SolidWorksPosesMixin",
    "SolidWorksSessionRestartMixin",
    "SolidWorksAppearanceMixin",
    "SolidWorksModelNotesMixin",
    "SolidWorksExplodedViewsMixin",
    "SolidWorksModelImportMixin",
    "SolidWorksDocumentReferencesMixin",
    "SolidWorksPrintingMixin",
    "SolidWorksDesignTablesMixin",
    "SolidWorksDrawingInspectMixin",
    "SolidWorksDrawingSheetMixin",
    "SolidWorksFeaturesMixin",
    "SolidWorksIOMixin",
    "SolidWorksSelectionMixin",
    "SolidWorksSimulationMixin",
    "SolidWorksSimulationThermalMixin",
    "SolidWorksSimulationTransientMixin",
    "SolidWorksSimulationFatigueMixin",
    "SolidWorksMotionStudyMixin",
    "SolidWorksRoutingMixin",
    "SolidWorksDrawingBreaksMixin",
    "SolidWorksDrawingSymbolsMixin",
    "SolidWorksDxfImportMixin",
    "SolidWorksScaleBodyMixin",
    "SolidWorksDrawingTablesMixin",
    "SolidWorksDisplayStatesMixin",
    "SolidWorksWrapMixin",
    "SolidWorksMassOverrideMixin",
    "SolidWorksFileConversionMixin",
    "SolidWorksGeometryAnalysisMixin",
    "SolidWorksLibraryAppearancesMixin",
    "SolidWorksMaterialLibraryMixin",
    "SolidWorksRayCastingMixin",
    "SolidWorksBoundingBoxMixin",
    "SolidWorksModelSectionMixin",
    "SolidWorksModelViewMixin",
    "SolidWorksFlowSimulationMixin",
    "SolidWorksFlowHeatMixin",
    "SolidWorksFlowConditionsMixin",
    "SolidWorksFlowPlotMixin",
    "SolidWorksFlowLidsMixin",
    "SolidWorksSimulationAssemblyMixin",
    "SolidWorksSimulationConnectorMixin",
    "SolidWorksSimulationSetupMixin",
    "SolidWorksSimulationMeshControlMixin",
    "SolidWorksSimulationProbeMixin",
    "SolidWorksPartFeaturesMixin",
    "SolidWorksConfigurationsMixin",
    "SolidWorksEquationsMixin",
    "SolidWorksSimulationBeamMixin",
    "SolidWorksSheetMetalConvertMixin",
    "SolidWorksSheetMetalFeaturesMixin",
    "SolidWorksSheetMetalFoldMixin",
    "SolidWorksSheetMetalFlangeEditMixin",
    "SolidWorksSheetMetalFlatCheckMixin",
    "SolidWorksSheetMetalGaugeMixin",
    "SolidWorksSheetMetalFormingMixin",
    "SolidWorksSheetMetalMixin",
    "SolidWorksSketchMixin",
    "SolidWorksSketchEditsMixin",
    "SolidWorksSketchTextMixin",
    "SolidWorksSketchIntersectMixin",
    "SolidWorksSketchArcsMixin",
    "SolidWorksWeldmentCornerMixin",
    "SolidWorksSurfaceEditsMixin",
    "SolidWorksSurfaceExtrasMixin",
    "SolidWorksSurfaceFullMixin",
    "SolidWorksSurfaceFacesMixin",
    "SolidWorksSurfacingMixin",
    "SolidWorksWeldmentCutListMixin",
    "SolidWorksWeldmentsMixin",
]
