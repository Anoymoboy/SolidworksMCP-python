"""Simulation tools: SOLIDWORKS Simulation studies on the active part.

Set up, run and read a static, frequency or buckling study - material,
fixtures, loads (including
remote loads), H-adaptive, mesh, solve, results - with faces named by
`list_faces` ids or points on them, and copy sheet metal to a solid part for a
solid mesh. Units are N, MPa (N/mm2) and mm. Every tool calls a real adapter method
(``adapters/solidworks/simulation.py``); the mock adapter's numbers are a
simple estimate for tests, not engineering results.
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import flow_conditions as _cond
from ..adapters.solidworks import flow_field as _field
from ..adapters.solidworks import flow_heat as _heat
from ..adapters.solidworks import flow_lids as _lids
from ..adapters.solidworks import flow_plot as _plot
from ..adapters.solidworks import flow_simulation as _flow
from ..adapters.solidworks import motion_study as _motion
from ..adapters.solidworks import simulation as _sim
from ..adapters.solidworks import simulation_assembly as _asm
from ..adapters.solidworks import simulation_beams as _beams
from ..adapters.solidworks import simulation_connectors as _conn
from ..adapters.solidworks import simulation_fatigue as _fat
from ..adapters.solidworks import simulation_modes as _modes
from ..adapters.solidworks import simulation_probe as _probe
from ..adapters.solidworks import simulation_setup as _setup
from ..adapters.solidworks import simulation_thermal as _th
from ..adapters.solidworks import simulation_transient as _tr
from .input_compat import CompatInput
from .tool_boundary import (
    ToolOperationError,
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

_STUDY_FIELD = Field(
    default=None,
    description="Study name; the active study when omitted (create_study makes "
    "its study active)",
)
_FACES_DESCRIPTION = (
    "Faces to act on: each a face_id from list_faces (e.g. 'pr1:...') or a "
    "point [x, y, z] in mm on the face. On an assembly, each is "
    '{"component": "<instance name>", "point_mm": [x, y, z]}, the point in that '
    "part's own coordinates (list_faces with component). All must resolve, or "
    "nothing is added."
)
#: A ``faces`` item: a face_id, an [x, y, z] point, or a component face.
_FaceItem = str | list[float] | dict[str, Any]


class CreateStudyInput(CompatInput):
    """Input schema for creating a study.

    Attributes:
        name (str): Study name.
        study_type (str): Analysis type (static, frequency or buckling).
        adaptive (str): Adaptive method (none or h).
        modes (int | None): Modes to find (frequency and buckling).
    """

    name: str = Field(description="Name for the new study, e.g. 'Static 1'")
    study_type: str = Field(
        default="static",
        description="Analysis type: 'static' (linear static: displacement and "
        "stress), 'frequency' (natural frequencies), 'buckling' (buckling load "
        "factors), 'thermal' (temperatures and heat flow) or 'fatigue' (life "
        "under repeated loading of a solved static study)",
    )
    adaptive: str = Field(
        default="none",
        description="'none' (default) or 'h': H-adaptive with SOLIDWORKS' default "
        "settings (the mesh is refined over a few loops; use it when the problem "
        "asks for H-adaptive). Meshing then uses the standard mesher. Static "
        "studies only",
    )
    modes: int | None = Field(
        default=None,
        description="Frequency and buckling studies only: how many modes to find, "
        "1 to 50 (default 5 for frequency, 1 for buckling)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _sim.validate_study_name(self.name)
        self.study_type = _sim.normalize_study_type(self.study_type)
        self.adaptive = _sim.normalize_adaptive(self.adaptive)
        _modes.check_adaptive(self.study_type, self.adaptive)
        self.modes = _modes.normalize_modes(self.study_type, self.modes)


class SetStudyMaterialInput(CompatInput):
    """Input schema for a study's material.

    Attributes:
        material_name (str): Exact library material name.
        database (str | None): Material library.
        study (str | None): Study name.
        component (str | None): An assembly's component.
    """

    material_name: str = Field(
        min_length=1,
        description="Exact library name, e.g. 'AISI 1020' or 'Cast Carbon Steel'; "
        "find it with list_available_materials",
    )
    database: str | None = Field(
        default=None,
        description="Material library; every library is searched when omitted",
    )
    study: str | None = _STUDY_FIELD
    component: str | None = Field(
        default=None,
        description="Assembly only: the component instance name to give this "
        "material (e.g. 'Bracket-1'); every component when omitted",
    )


class AddFixtureInput(CompatInput):
    """Input schema for a fixture.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        fixture_type (str): Fixture type (fixed, immovable, roller, hinge or
            symmetry).
        study (str | None): Study name.
    """

    faces: list[_FaceItem] = Field(description=_FACES_DESCRIPTION)
    fixture_type: str = Field(
        default="fixed",
        description="'fixed' (default): no translation or rotation; 'immovable': "
        "no translation, rotation free (they differ only on shells: sheet metal, "
        "surfaces); 'roller' (roller/slider): flat faces slide in their plane; "
        "'hinge' (fixed hinge): cylindrical faces (holes, pins) turn about their "
        "axis only; 'symmetry': the planar cut faces of a half or quarter model "
        "(load the part with its share of the load). Use the one the problem "
        "names",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces = _sim.validate_faces(self.faces)
        self.fixture_type = _sim.normalize_fixture_type(self.fixture_type)


class AddContactSetInput(CompatInput):
    """Input schema for a contact set.

    Attributes:
        faces_a (list[_FaceItem]): Component faces on one side.
        faces_b (list[_FaceItem]): Component faces on the other side.
        contact_type (str): no_penetration, bonded or free.
        study (str | None): Study name.
    """

    faces_a: list[_FaceItem] = Field(
        description='Faces of one component, each {"component": "<instance name>", '
        '"point_mm": [x, y, z]} with the point in that part\'s own coordinates'
    )
    faces_b: list[_FaceItem] = Field(
        description="Faces of another component that touch faces_a, in the same form"
    )
    contact_type: str = Field(
        default="no_penetration",
        description="'no_penetration' (default): the faces may separate but not "
        "pass through each other; 'bonded': glued; 'free': no interaction (the "
        "parts may pass through each other)",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces_a = _sim.validate_faces(self.faces_a)
        self.faces_b = _sim.validate_faces(self.faces_b)
        self.contact_type = _asm.normalize_contact_type(self.contact_type)


_RIM_DESCRIPTION = (
    '{"component": "<instance name>", "point_mm": [x, y, z]}: a point on the '
    "circular rim of the hole where the bolt's {end} sits, in that part's own "
    "coordinates"
)


class AddBoltConnectorInput(CompatInput):
    """Input schema for a bolt connector.

    Attributes:
        head_edge (dict[str, Any]): A point on the head's hole rim.
        nut_edge (dict[str, Any]): A point on the nut's hole rim.
        shank_diameter_mm (float): Shank diameter.
        head_diameter_mm (float | None): Head diameter.
        preload_n (float): Axial preload.
        material (str): Bolt material.
        study (str | None): Study name.
    """

    head_edge: dict[str, Any] = Field(
        description=_RIM_DESCRIPTION.replace("{end}", "head")
    )
    nut_edge: dict[str, Any] = Field(
        description=_RIM_DESCRIPTION.replace("{end}", "nut") + ", on another component"
    )
    shank_diameter_mm: float = Field(description="Bolt shank diameter in mm, e.g. 10")
    head_diameter_mm: float | None = Field(
        default=None,
        description="Head (and nut) diameter in mm; omit to let SOLIDWORKS size it",
    )
    preload_n: float = Field(
        default=1.0,
        description="Axial preload in N, more than 0 (a zero preload stops the "
        "solve in a SOLIDWORKS dialog; the default 1 N is negligible)",
    )
    material: str = Field(
        default="Alloy Steel",
        description="Bolt material from the SOLIDWORKS library",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _conn.validate_bolt(
            self.head_edge,
            self.nut_edge,
            self.shank_diameter_mm,
            self.head_diameter_mm,
            self.preload_n,
            self.material,
        )


class AddPinConnectorInput(CompatInput):
    """Input schema for a pin connector.

    Attributes:
        faces_a (list[_FaceItem]): The hole cylinder(s) of one component.
        faces_b (list[_FaceItem]): The coaxial hole cylinder(s) of another.
        keyed (bool): Stop rotation about the pin.
        study (str | None): Study name.
    """

    faces_a: list[_FaceItem] = Field(
        description='The hole cylinder of one component: {"component": '
        '"<instance name>", "point_mm": [x, y, z]} on the hole\'s wall'
    )
    faces_b: list[_FaceItem] = Field(
        description="The coaxial hole cylinder of another component, same form"
    )
    keyed: bool = Field(
        default=False,
        description="True: the pin is keyed (no rotation about its axis); false: "
        "the parts turn freely about it",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces_a = _sim.validate_faces(self.faces_a)
        self.faces_b = _sim.validate_faces(self.faces_b)


class AddThermalLoadInput(CompatInput):
    """Input schema for a thermal load.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        load_type (str): temperature, heat_power, heat_flux or convection.
        value (float): degC, W, W/m^2 or W/m^2.K.
        ambient_c (float | None): Convection's surrounding temperature, degC.
        study (str | None): Study name.
    """

    faces: list[_FaceItem] = Field(description=_FACES_DESCRIPTION)
    load_type: str = Field(
        description="'temperature' (faces held at value degC), 'heat_power' "
        "(value W into the faces), 'heat_flux' (value W/m^2 into the faces) or "
        "'convection' (value W/m^2.K film coefficient to ambient_c)"
    )
    value: float = Field(
        description="degC for a temperature, W for heat power, W/m^2 for heat "
        "flux, W/m^2.K for convection"
    )
    ambient_c: float | None = Field(
        default=None,
        description="Convection only: the surrounding (bulk) temperature, degC",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        request = _th.thermal_request(self.load_type, self.value, self.ambient_c)
        self.load_type = request["load_type"]


class SetThermalTransientInput(CompatInput):
    """Input schema for a transient thermal study.

    Attributes:
        total_time_s (float): How long to simulate, s.
        time_step_s (float): The time step, s.
        initial_temperature_c (float): The part's starting temperature, degC.
        study (str | None): Study name.
    """

    total_time_s: float = Field(description="How long to simulate, seconds")
    time_step_s: float = Field(
        description="The time step, seconds; at most 1000 steps in total_time_s"
    )
    initial_temperature_c: float = Field(
        description="The whole part's temperature at time 0, degC"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _tr.transient_request(
            self.total_time_s, self.time_step_s, self.initial_temperature_c
        )


class AddFatigueEventInput(CompatInput):
    """Input schema for a fatigue event.

    Attributes:
        static_study (str): The solved static study to cycle.
        cycles (int): How many cycles.
        loading (str): fully_reversed, zero_based or ratio.
        loading_ratio (float | None): Minimum over maximum stress, for ratio.
        scale (float): The static results times this.
        strength_reduction_factor (float | None): Kf, 0 to 1, for the study.
        study (str | None): The fatigue study.
    """

    static_study: str = Field(
        description="Name of the solved static study whose stresses are cycled"
    )
    cycles: int = Field(description="Number of load cycles, e.g. 100000")
    loading: str = Field(
        default="fully_reversed",
        description="'fully_reversed' (+S to -S, the default), 'zero_based' (0 "
        "to S) or 'ratio' (minimum / maximum stress is loading_ratio)",
    )
    loading_ratio: float | None = Field(
        default=None, description="For loading 'ratio': from -1 to below 1"
    )
    scale: float = Field(
        default=1.0, description="The static study's stresses are multiplied by this"
    )
    strength_reduction_factor: float | None = Field(
        default=None,
        description="Kf, above 0 to 1, for the whole study: the S-N curve's "
        "strengths are multiplied by it (surface finish, notches)",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        request = _fat.fatigue_request(
            self.static_study,
            self.cycles,
            self.loading,
            self.loading_ratio,
            self.scale,
            self.strength_reduction_factor,
        )
        self.loading = request["loading"]


_MOTION_STUDY_FIELD = Field(
    default=None,
    description="Motion study name; omit for the active one (else the first)",
)


class CreateMotionStudyInput(CompatInput):
    """Input schema for a Motion Analysis study.

    Attributes:
        name (str): The study's name (an existing one is reused).
        duration_s (float): How long to simulate, s.
        gravity (str | None): -x, +x, -y, +y, -z, +z or None.
    """

    name: str = Field(description="Motion study name, e.g. 'Motion Study 1'")
    duration_s: float = Field(description="Time to simulate, seconds (up to 600)")
    gravity: str | None = Field(
        default="-y",
        description="Gravity direction in assembly axes: '-y' (default), '+y', "
        "'-x', '+x', '-z', '+z', or null for none; an existing study's gravity "
        "cannot be changed",
    )

    def model_post_init(self, __context: Any) -> None:
        request = _motion.motion_request(self.name, self.duration_s, self.gravity)
        self.gravity = request["gravity"]


def _motor_text(data: dict[str, Any]) -> str:
    """One line on a motor reply: what it drives, how, relative to what."""
    rotary = data.get("motor_type", "rotary") == "rotary"
    unit = "deg" if rotary else "mm"
    motion = data.get("motion", "constant")
    if motion == "distance":
        how = (
            f"by {data.get(f'distance_{unit}')} {unit} from {data.get('start_s')} s "
            f"over {data.get('duration_s')} s, then held"
        )
    elif motion == "oscillating":
        how = (
            f"swings {data.get(f'amplitude_{unit}')} {unit} at "
            f"{data.get('frequency_hz')} Hz"
        )
    elif rotary:
        how = f"at {data.get('speed_rpm')} rpm"
    else:
        how = f"at {data.get('speed_mm_s')} mm/s"
    text = f"{data.get('component')} {how}"
    if data.get("relative_to"):
        text += f", relative to {data['relative_to']}"
    return text


class AddMotionMotorInput(CompatInput):
    """Input schema for a rotary or linear motor.

    Attributes:
        component (str): The component it drives.
        face_point_mm (list[float]): A point on its cylindrical (rotary) or
            flat (linear) face.
        motor_type (str): rotary or linear.
        motion (str): constant, distance or oscillating.
        speed_rpm (float | None): Rotary constant speed.
        speed_mm_s (float | None): Linear constant speed.
        distance_deg (float | None): Rotary distance motion.
        distance_mm (float | None): Linear distance motion.
        start_s (float | None): When a distance motion starts.
        duration_s (float | None): How long a distance motion takes.
        amplitude_deg (float | None): Rotary oscillation swing.
        amplitude_mm (float | None): Linear oscillation swing.
        frequency_hz (float | None): Oscillation frequency.
        relative_to (str | None): Component the motion is relative to.
        study (str | None): Motion study name.
    """

    component: str = Field(description="Component instance name, e.g. 'wheel-1'")
    face_point_mm: list[float] = Field(
        description="[x, y, z] mm on the component's face, in its own part "
        "coordinates: a cylindrical face for a rotary motor (its axis the "
        "turning axis), a flat face for a linear one (it moves along the "
        "face's outward normal)"
    )
    motor_type: Literal["rotary", "linear"] = Field(
        default="rotary", description="rotary (turns) or linear (slides)"
    )
    motion: Literal["constant", "distance", "oscillating"] = Field(
        default="constant",
        description="constant speed; distance: turn/move a set amount between "
        "start_s and start_s + duration_s, then hold there; oscillating: swing "
        "between the start and the amplitude at frequency_hz",
    )
    speed_rpm: float | None = Field(
        default=None,
        description="Rotary constant speed in rpm; negative for the other way",
    )
    speed_mm_s: float | None = Field(
        default=None,
        description="Linear constant speed in mm/s; negative moves into the face",
    )
    distance_deg: float | None = Field(
        default=None, description="Rotary distance motion: degrees to turn"
    )
    distance_mm: float | None = Field(
        default=None, description="Linear distance motion: mm to move"
    )
    start_s: float | None = Field(
        default=None, description="Distance motion: start time in s (default 0)"
    )
    duration_s: float | None = Field(
        default=None, description="Distance motion: how long it takes, in s"
    )
    amplitude_deg: float | None = Field(
        default=None, description="Rotary oscillation: swing in degrees"
    )
    amplitude_mm: float | None = Field(
        default=None, description="Linear oscillation: swing in mm"
    )
    frequency_hz: float | None = Field(
        default=None, description="Oscillation frequency in Hz"
    )
    relative_to: str | None = Field(
        default=None,
        description="Drive it relative to this component (e.g. a turning arm): "
        "its motion adds to that component's",
    )
    study: str | None = _MOTION_STUDY_FIELD

    def profile(self) -> dict[str, Any]:
        """The motor's kind, motion and values for the adapter."""
        return {
            "motor_type": self.motor_type,
            "motion": self.motion,
            "speed_mm_s": self.speed_mm_s,
            "distance_deg": self.distance_deg,
            "distance_mm": self.distance_mm,
            "start_s": self.start_s,
            "duration_s": self.duration_s,
            "amplitude_deg": self.amplitude_deg,
            "amplitude_mm": self.amplitude_mm,
            "frequency_hz": self.frequency_hz,
            "relative_to": self.relative_to,
        }

    def model_post_init(self, __context: Any) -> None:
        _motion.motor_request(
            self.component, self.face_point_mm, self.speed_rpm, self.profile()
        )


class AddMotionSpringInput(CompatInput):
    """Input schema for a linear spring.

    Attributes:
        component_a (str): One component.
        face_point_a_mm (list[float]): A point on its face.
        component_b (str): The other component.
        face_point_b_mm (list[float]): A point on its face.
        stiffness_n_mm (float): Spring rate, N/mm.
        free_length_mm (float): Unloaded length, mm.
        study (str | None): Motion study name.
    """

    component_a: str = Field(description="First component instance name")
    face_point_a_mm: list[float] = Field(
        description="[x, y, z] mm on the first component's face, in its own part "
        "coordinates: one end of the spring"
    )
    component_b: str = Field(description="Second component instance name")
    face_point_b_mm: list[float] = Field(
        description="[x, y, z] mm on the second component's face, in its own part "
        "coordinates: the other end"
    )
    stiffness_n_mm: float = Field(description="Spring rate k, N/mm (above 0)")
    free_length_mm: float = Field(
        description="Unloaded length, mm: shorter than the gap pulls the faces "
        "together, longer pushes them apart"
    )
    study: str | None = _MOTION_STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _motion.spring_request(
            self.component_a,
            self.face_point_a_mm,
            self.component_b,
            self.face_point_b_mm,
            self.stiffness_n_mm,
            self.free_length_mm,
        )


class AddMotionForceInput(CompatInput):
    """Input schema for a constant force.

    Attributes:
        component (str): The component it pushes.
        face_point_mm (list[float]): A point on its flat face.
        force_n (float): Newtons; negative pushes into the face.
        study (str | None): Motion study name.
    """

    component: str = Field(description="Component instance name")
    face_point_mm: list[float] = Field(
        description="[x, y, z] mm on the component's flat face, in its own part "
        "coordinates: the force acts there, along the face's outward normal"
    )
    force_n: float = Field(
        description="Constant force, N: positive pulls out of the face (along "
        "its outward normal), negative pushes into it"
    )
    study: str | None = _MOTION_STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _motion.force_request(self.component, self.face_point_mm, self.force_n)


class AddMotionTorqueInput(CompatInput):
    """Input schema for a constant torque.

    Attributes:
        component (str): The component it turns.
        face_point_mm (list[float]): A point on its cylindrical face.
        torque_n_m (float): N.m; negative turns the other way.
        study (str | None): Motion study name.
    """

    component: str = Field(description="Component instance name")
    face_point_mm: list[float] = Field(
        description="[x, y, z] mm on the component's cylindrical face, in its own "
        "part coordinates: the torque turns it about that cylinder's axis"
    )
    torque_n_m: float = Field(
        description="Constant torque, N.m; negative for the other way"
    )
    study: str | None = _MOTION_STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _motion.torque_request(self.component, self.face_point_mm, self.torque_n_m)


class AddMotionDamperInput(CompatInput):
    """Input schema for a linear damper.

    Attributes:
        component_a (str): One component.
        face_point_a_mm (list[float]): A point on its face.
        component_b (str): The other component.
        face_point_b_mm (list[float]): A point on its face.
        damping_n_s_mm (float): Damping, N.s/mm.
        study (str | None): Motion study name.
    """

    component_a: str = Field(description="First component instance name")
    face_point_a_mm: list[float] = Field(
        description="[x, y, z] mm on the first component's face (its own part "
        "coordinates): one end"
    )
    component_b: str = Field(description="Second component instance name")
    face_point_b_mm: list[float] = Field(
        description="[x, y, z] mm on the second component's face: the other end"
    )
    damping_n_s_mm: float = Field(
        description="Damping coefficient c, N.s/mm (force = c x closing speed)"
    )
    study: str | None = _MOTION_STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _motion.damper_request(
            self.component_a,
            self.face_point_a_mm,
            self.component_b,
            self.face_point_b_mm,
            self.damping_n_s_mm,
        )


class MotionStudyInput(CompatInput):
    """Input schema naming a motion study.

    Attributes:
        study (str | None): Motion study name.
    """

    study: str | None = _MOTION_STUDY_FIELD


class TraceMotionPointInput(CompatInput):
    """Input for a point fixed to a moving component."""

    component: str = Field(description="Component instance name, e.g. gripper-1")
    point_mm: list[float] | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Local [x, y, z] in mm, defaulting to the component origin",
    )
    study: str | None = _MOTION_STUDY_FIELD
    samples: int | None = Field(
        default=None,
        strict=True,
        ge=2,
        le=1000,
        description="Evenly spaced times including both ends. Omit for every output frame.",
    )
    reference_mm: list[float] | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Assembly [x, y, z] in mm for maximum distance",
    )

    def model_post_init(self, __context: Any) -> None:
        _motion.trace_request(
            self.component, self.point_mm, self.samples, self.reference_mm
        )


class GetMotionResultsInput(CompatInput):
    """Input schema for motion results.

    Attributes:
        components (list[str]): The components to report.
        study (str | None): Motion study name.
        max_samples (int): Most rows per component.
    """

    components: list[str] = Field(
        description="Component instance names to report, e.g. ['arm-1']"
    )
    study: str | None = _MOTION_STUDY_FIELD
    max_samples: int = Field(
        default=50,
        description="Most time rows per component (2 to 500), evenly spread",
    )


class AddLoadInput(CompatInput):
    """Input schema for a load.

    Attributes:
        faces (list[_FaceItem] | None): Face ids or mm points.
        load_type (str): force, pressure or torque.
        value (float): N (force, total), N/m (per_length), MPa (pressure) or
            N·m (torque).
        direction (str): normal, or a reference plane's name (force only).
        reverse (bool): Flip the direction.
        study (str | None): Study name.
        beams (str | list[str | list[float]] | None): Beams instead of faces.
        per_length (bool): value in N/m along each beam.
        axis (str | None): A torque's reference axis name.
    """

    faces: list[_FaceItem] | None = Field(
        default=None,
        description=_FACES_DESCRIPTION + " Give faces or beams, not both.",
    )
    load_type: str = Field(
        description="'force' (total newtons over all the faces), 'pressure' "
        "(MPa = N/mm2 on each face) or 'torque' (N·m about the faces' cylinder "
        "axis, or about axis)"
    )
    value: float = Field(
        description="Positive size of the load: N for a force, MPa for a "
        "pressure, N·m for a torque"
    )
    direction: str = Field(
        default="normal",
        description="'normal' pushes into each face; for a force, a reference "
        "plane's name (e.g. 'Top Plane') acts along that plane's normal",
    )
    reverse: bool = Field(
        default=False, description="Flip the direction (pull instead of push)"
    )
    study: str | None = _STUDY_FIELD
    beams: str | list[str | list[float]] | None = Field(
        default=None,
        description="Frames: a force on whole beams instead of faces - 'all' (every "
        "beam of the study) or beam names (from set_study_beams) and points [x, y, "
        "z] in mm on them. Needs a force with direction a plane's name",
    )
    per_length: bool = Field(
        default=False,
        description="With beams: value is N/m along each beam (each beam carries "
        "value x its length); off: value is N on each beam",
    )
    axis: str | None = Field(
        default=None,
        description="Torque only: a reference axis's name (e.g. 'Axis1', from "
        "create_axis) to turn about. Omit to turn about the common axis of the "
        "cylindrical faces (a reference axis is created there); required on an "
        "assembly",
    )

    def model_post_init(self, __context: Any) -> None:
        self.load_type, self.value, self.direction = _sim.normalize_load(
            self.load_type, self.value, self.direction
        )
        self.axis = _setup.normalize_axis_name(self.axis)
        _setup.check_torque_request(self.load_type, self.per_length, self.axis)
        on_beams = _beams.validate_beam_load(
            self.faces, self.beams, self.load_type, self.direction, self.per_length
        )
        if on_beams is None:
            self.faces = _sim.validate_faces(self.faces)
        else:
            self.beams = on_beams


class RemoveStudyItemInput(CompatInput):
    """Input schema for removing a study item.

    Attributes:
        name (str): The item's name, as list_study_setup gives it.
        study (str | None): Study name.
    """

    name: str = Field(
        description="The item's name as list_study_setup lists it (e.g. 'Force-2', "
        "'Fixed-1', 'Local Interaction-1')"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.name = _setup.validate_item_name(self.name)


class AddRemoteLoadInput(CompatInput):
    """Input schema for a remote load.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        force_n (list[float]): Force components (N) along global X, Y, Z.
        location_mm (list[float]): Point the force acts at (mm, global).
        connection (str): rigid or distributed.
        study (str | None): Study name.
    """

    faces: list[_FaceItem] = Field(
        description=_FACES_DESCRIPTION + " The load reaches the part through these."
    )
    force_n: list[float] = Field(
        description="Force [Fx, Fy, Fz] in N along the global X, Y, Z axes, "
        "e.g. [10, 10, 10]"
    )
    location_mm: list[float] = Field(
        description="Point [x, y, z] in mm (global coordinates) where the force "
        "acts; it may be off the part"
    )
    connection: str = Field(
        description="'rigid' (the faces keep their shape) or 'distributed' (the "
        "faces may deform); use the one the problem names"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces = _sim.validate_faces(self.faces)
        self.force_n, self.location_mm, self.connection = _sim.normalize_remote_load(
            self.force_n, self.location_mm, self.connection
        )


class ProbeStudyResultsInput(CompatInput):
    """Input schema for results at points.

    Attributes:
        points (list[list[float] | dict[str, Any]]): Points on the model.
        study (str | None): Study name.
    """

    points: list[list[float] | dict[str, Any]] = Field(
        description="1 to 50 points on the model: [x, y, z] in mm on a part, or "
        'on an assembly {"component": <instance name>, "point_mm": [x, y, z]} '
        "in that part's own coordinates. Each must be on the model (within 1 mm, "
        "or one element on a coarse mesh, of a mesh node)"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.points = _probe.validate_probe_points(self.points)


class AddMeshControlInput(CompatInput):
    """Input schema for a mesh control.

    Attributes:
        faces (list[_FaceItem] | None): Face ids or mm points.
        edges (list[list[float] | dict[str, Any]] | None): Points on edges.
        element_size_mm (float): The local element size, mm.
        ratio (float | None): Growth from the control outwards.
        study (str | None): Study name.
    """

    faces: list[_FaceItem] | None = Field(
        default=None,
        description=_FACES_DESCRIPTION + " Give faces or edges, not both.",
    )
    edges: list[list[float] | dict[str, Any]] | None = Field(
        default=None,
        description="Edges to refine at: [x, y, z] points in mm on each edge (a "
        "hole's rim, a fillet's edge), or on an assembly {\"component\": <instance "
        'name>, "point_mm": [x, y, z]} in that part\'s coordinates',
    )
    element_size_mm: float = Field(
        description="Local element size in mm, below the study's global element "
        "size (the reply of mesh_study, or about 5 % of the part's size)"
    )
    ratio: float | None = Field(
        default=None,
        description="How fast elements grow away from the control, 1.1 to 3 "
        "(default 1.5)",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        _where, items, self.element_size_mm, self.ratio = _setup.normalize_mesh_control(
            self.faces, self.edges, self.element_size_mm, self.ratio
        )
        if self.faces is not None:
            self.faces = items
        else:
            self.edges = items


class MeshStudyInput(CompatInput):
    """Input schema for meshing a study.

    Attributes:
        quality (str): high or draft.
        element_size_mm (float | None): Element size.
        study (str | None): Study name.
        mesher (str | None): standard, curvature or blended_curvature.
    """

    quality: str = Field(
        default="high", description="'high' (default, 10-node elements) or 'draft'"
    )
    element_size_mm: float | None = Field(
        default=None,
        description="Global element size in mm; SOLIDWORKS' default when omitted",
    )
    study: str | None = _STUDY_FIELD
    mesher: str | None = Field(
        default=None,
        description="'standard', 'curvature' or 'blended_curvature'; when omitted "
        "the study keeps its mesher (an H-adaptive study uses 'standard')",
    )

    def model_post_init(self, __context: Any) -> None:
        self.quality = _sim.normalize_quality(self.quality)
        self.element_size_mm = _sim.validate_element_size(self.element_size_mm)
        self.mesher = _sim.normalize_mesher(self.mesher)


class CreateSolidCopyInput(CompatInput):
    """Input schema for a solid copy of the active part.

    Attributes:
        output_path (str | None): Where to save the copy (.sldprt).
    """

    output_path: str | None = Field(
        default=None,
        description="Full path of the new .sldprt; '<name>_solid.sldprt' beside "
        "the active part when omitted. The Parasolid file (.x_t) goes beside it",
    )


class SetStudyBeamsInput(CompatInput):
    """Input schema for treating bodies as beams, trusses or solids.

    Attributes:
        bodies (str | list[str | list[float]]): 'all', or body names and points.
        element (str): beam, truss or solid.
        torsional_constant_mm4 (float | None): Torsional constant (mm4).
        shear_factor_y (float | None): Shear factor in local y.
        shear_factor_z (float | None): Shear factor in local z.
        study (str | None): Study name.
    """

    bodies: str | list[str | list[float]] = Field(
        default="all",
        description="'all' (default): every structural member (weldment) and any "
        "body already a beam - support blocks stay solid. Or a list of body names "
        "(as the reply lists them, e.g. 'pipe 1.5 sch 40(1)[2]') and points "
        "[x, y, z] in mm on a body. All must resolve, or nothing changes",
    )
    element: str = Field(
        default="beam",
        description="'beam' (default: bending, axial and torsion), 'truss' (axial "
        "only: cables, pin-ended links) or 'solid' (mesh the body as a solid)",
    )
    torsional_constant_mm4: float | None = Field(
        default=None,
        gt=0,
        description="Torsional constant J in mm^4 for beams/trusses; SOLIDWORKS' "
        "value from the profile when omitted",
    )
    shear_factor_y: float | None = Field(
        default=None, gt=0, description="Shear factor in the section's local y"
    )
    shear_factor_z: float | None = Field(
        default=None, gt=0, description="Shear factor in the section's local z"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.bodies = _beams.validate_bodies(self.bodies)
        self.element = _beams.normalize_element(self.element)
        _beams.validate_section(
            self.element,
            self.torsional_constant_mm4,
            self.shear_factor_y,
            self.shear_factor_z,
        )


class AddGravityInput(CompatInput):
    """Input schema for gravity.

    Attributes:
        direction (str): A reference plane's name.
        reverse (bool): Pull along the plane's normal instead of against it.
        acceleration_m_s2 (float | None): Size, m/s2 (9.81).
        study (str | None): Study name.
    """

    direction: str = Field(
        default="Top Plane",
        description="A reference plane's name; gravity pulls against its normal "
        "('Top Plane' = down, -Y)",
    )
    reverse: bool = Field(
        default=False, description="Pull along the plane's normal instead (up)"
    )
    acceleration_m_s2: float | None = Field(
        default=None, gt=0, description="Size in m/s^2; 9.81 when omitted"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.acceleration_m_s2 = _beams.normalize_gravity(self.acceleration_m_s2)


class StudyInput(CompatInput):
    """Input schema naming a study.

    Attributes:
        study (str | None): Study name.
    """

    study: str | None = _STUDY_FIELD


class StudyResultsInput(StudyInput):
    """Input schema for ``get_study_results``.

    Attributes:
        study (str | None): Study name.
        reactions (bool): Whether to read the summed reaction force.
    """

    strength_mpa: float | None = Field(
        default=None,
        gt=0,
        allow_inf_nan=False,
        strict=True,
        description="Known strength in MPa for comparison with peak solid von Mises stress",
    )
    strength_basis: Literal["yield", "ultimate", "custom"] = Field(
        default="custom",
        description="Label for strength_mpa only",
    )
    reactions: bool = Field(
        default=True,
        description="Read the summed reaction force (reaction_force_n). "
        "SolidWorks works it out at every mesh node, about 20 s per 130 000 "
        "nodes; pass false on a fine mesh when you do not need the balance check",
    )


_PROJECT_FIELD = Field(
    default=None,
    description="Flow project name; the active project when omitted "
    "(create_flow_project makes its project active)",
)


class CreateFlowProjectInput(CompatInput):
    """Input schema for a new flow project.

    Attributes:
        name (str): Project name.
        template (str | None): A .fwp path or template name.
    """

    name: str = Field(description="Name of the new flow project")
    template: str | None = Field(
        default=None,
        description="Project template: a .fwp path, or a name in Flow "
        "Simulation's template folder; 'internal_water' (water, internal "
        "flow) when omitted",
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _flow.project_name(self.name)


class AddFlowBoundaryInput(CompatInput):
    """Input schema for a flow boundary condition.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        condition (str): The boundary condition.
        value (float): Its value, SI.
        project (str | None): Project name.
        temperature_k (float | None): Fluid temperature at the opening, K.
    """

    faces: list[_FaceItem] = Field(description=_FACES_DESCRIPTION)
    condition: str = Field(
        description="inlet_velocity (m/s), inlet_volume_flow (m^3/s), "
        "inlet_mass_flow (kg/s), outlet_velocity, outlet_volume_flow, "
        "outlet_mass_flow, environment_pressure, static_pressure or "
        "total_pressure (Pa, absolute)"
    )
    value: float = Field(description="The value in SI units (m/s, m^3/s, kg/s or Pa)")
    project: str | None = _PROJECT_FIELD
    temperature_k: float | None = Field(
        default=None,
        description="Inlets and pressure openings: the temperature of the fluid "
        "coming in, K (the template's 293.2 K when omitted)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.condition = _flow.boundary_request(
            self.condition, self.value, self.temperature_k
        )["condition"]


class SetFlowHeatTransferInput(CompatInput):
    """Input schema for heat transfer in solids.

    Attributes:
        conduction (bool): Heat conduction in the part's solid.
        solid_material (str | None): Engineering-database solid.
        project (str | None): Project name.
    """

    conduction: bool = Field(
        description="True: heat conducts through the part's solid as well as the "
        "fluid (needed for heat sources on outer faces); false: walls only"
    )
    solid_material: str | None = Field(
        default=None,
        description="The part's solid in Flow Simulation's engineering database, "
        "e.g. 'Metals\\Aluminum', 'Metals\\Copper' or 'Alloys\\Steel Stainless 321' "
        "('Pre-Defined\\' is added)",
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        if self.solid_material is not None:
            self.solid_material = _heat.material_path(self.solid_material)


class AddFlowHeatSourceInput(CompatInput):
    """Input schema for a surface heat source.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        kind (str): power or heat_flux.
        value (float): W or W/m^2; negative takes heat out.
        project (str | None): Project name.
    """

    faces: list[_FaceItem] = Field(description=_FACES_DESCRIPTION)
    kind: str = Field(description="'power' (W over the faces) or 'heat_flux' (W/m^2)")
    value: float = Field(description="W or W/m^2; negative takes heat out")
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.kind = _heat.source_request(self.kind, self.value)["kind"]


class AddFlowGoalInput(CompatInput):
    """Input schema for a flow surface goal.

    Attributes:
        faces (list[_FaceItem]): Face ids or mm points.
        parameter (str): What the goal measures.
        calculate (str | None): Average, minimum, maximum or bulk average.
        project (str | None): Project name.
    """

    faces: list[_FaceItem] = Field(description=_FACES_DESCRIPTION)
    parameter: str = Field(
        description="static_pressure, total_pressure, dynamic_pressure (Pa), "
        "velocity (m/s), temperature (K, the fluid), solid_temperature (K), "
        "volume_flow (m^3/s), mass_flow (kg/s), or force, force_x, force_y, "
        "force_z (N, the fluid's force on the faces: drag and lift)"
    )
    calculate: str | None = Field(
        default=None,
        description="average (default), minimum, maximum or bulk_average; leave "
        "out for volume_flow, mass_flow and the forces (totals)",
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        request = _flow.goal_request(self.parameter, self.calculate)
        self.parameter, self.calculate = request["parameter"], request["calculate"]


class FlowProjectInput(CompatInput):
    """Input schema naming a flow project.

    Attributes:
        project (str | None): Project name.
    """

    project: str | None = _PROJECT_FIELD


class GetFlowFieldInput(CompatInput):
    """Input schema for reading flow results anywhere in the fluid.

    Attributes:
        quantities (list[str] | None): What to read.
        points_mm (list[list[float]] | None): Model points, mm.
        project (str | None): Project name.
    """

    quantities: list[str] | None = Field(
        default=None,
        description="pressure, total_pressure, dynamic_pressure (Pa), temperature, "
        "fluid_temperature, solid_temperature (K), density (kg/m^3), velocity, "
        "velocity_x, velocity_y, velocity_z (m/s) or vorticity (1/s); pressure "
        "and velocity when omitted",
    )
    points_mm: list[list[float]] | None = Field(
        default=None,
        description="Model points [x, y, z] in mm to read the quantities at "
        "(at most 200); none for min and max only",
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        request = _field.field_request(self.quantities, self.points_mm)
        self.quantities, self.points_mm = request["quantities"], request["points_mm"]


class SetFlowAmbientInput(CompatInput):
    """Input schema for a flow project's ambient conditions.

    Attributes:
        velocity_mps (list[float] | None): Free-stream velocity [vx, vy, vz].
        pressure_pa (float | None): Absolute pressure, Pa.
        temperature_k (float | None): Temperature, K.
        project (str | None): Project name.
    """

    velocity_mps: list[float] | None = Field(
        default=None,
        description="Free-stream velocity [vx, vy, vz] in m/s (external flow: the "
        "wind or current past the part; internal: the starting velocity)",
    )
    pressure_pa: float | None = Field(
        default=None, description="Ambient absolute pressure, Pa (101325 by default)"
    )
    temperature_k: float | None = Field(
        default=None, description="Ambient temperature, K (293.2 by default)"
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        _cond.ambient_request(self.velocity_mps, self.pressure_pa, self.temperature_k)


class SetFlowMeshInput(CompatInput):
    """Input schema for a flow project's global mesh level.

    Attributes:
        level (int): 1 (coarse) to 7 (fine).
        project (str | None): Project name.
    """

    level: int = Field(
        description="Global mesh level, 1 (coarse, fast) to 7 (fine, slow); "
        "Flow Simulation's default is 3"
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        _cond.mesh_level(self.level)


class ExportFlowPlotInput(CompatInput):
    """Input schema for a colour map of a flow result on a plane.

    Attributes:
        quantity (str): What to draw.
        plane (str): xy, yz or xz.
        offset_mm (float): The plane's position along its normal.
        bounds_mm (list[float]): [u_min, u_max, v_min, v_max].
        output_path (str): The .png to write.
        pixels (int | None): The image's longest side.
        project (str | None): Project name.
    """

    quantity: str = Field(
        description="A get_flow_field quantity: velocity, pressure, temperature, "
        "velocity_x, ..."
    )
    plane: str = Field(
        description="'xy' (at z = offset_mm), 'yz' (at x = offset_mm) or 'xz' "
        "(at y = offset_mm)"
    )
    offset_mm: float = Field(description="The plane's position along its normal, mm")
    bounds_mm: list[float] = Field(
        description="[u_min, u_max, v_min, v_max] in mm on the plane's two axes in "
        "order (x, y for xy; y, z for yz; x, z for xz)"
    )
    output_path: str = Field(description="Absolute path of the .png to write")
    pixels: int | None = Field(
        default=None, description="The image's longest side, 8 to 400 (200 by default)"
    )
    project: str | None = _PROJECT_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.quantity = _field.field_request([self.quantity], None)["quantities"][0]
        self.plane = _plot.plot_request(
            self.plane, self.offset_mm, self.bounds_mm, self.pixels, self.output_path
        )["plane"]


class AddFlowLidsInput(CompatInput):
    """Input schema for lids over a part's openings.

    Attributes:
        face_points_mm (list[list[float]]): A point on each flat face around an opening.
        thickness_mm (float): Lid thickness.
    """

    face_points_mm: list[list[float]] = Field(
        description="A model point [x, y, z] in mm on each flat face around an "
        "opening (e.g. the ring-shaped end face of a pipe)"
    )
    thickness_mm: float = Field(
        default=3.0, description="Lid thickness in mm, built outward (3 by default)"
    )

    def model_post_init(self, __context: Any) -> None:
        _lids.lids_request(self.face_points_mm, self.thickness_mm)


def _goals_text(goals: list[dict[str, Any]]) -> str:
    return "; ".join(
        f"{g.get('name')} = {g.get('value'):.10g} {g.get('unit') or ''}".rstrip()
        for g in goals
    )


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    data = result.data if isinstance(result.data, dict) else {}
    notes = [note for note in (data.get("note"), data.get("freshness_note")) if note]
    return {
        "status": "success",
        "message": ". ".join([message, *notes]),
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _compare_strength(data: dict[str, Any], request: StudyResultsInput) -> None:
    """Add the requested comparison to a static result with solid bodies."""
    strength = request.strength_mpa
    if strength is None:
        return
    if "factor_of_safety" not in data:
        raise ToolOperationError(
            "strength_mpa requires a static study with solids. "
            "Beams-only studies omit von Mises stress."
        )

    fos = data["factor_of_safety"]
    fos.pop("reason", None)
    fos["against_strength"] = _sim.strength_comparison(
        data, strength, request.strength_basis
    )
    for row in data.get("component_stress", []):
        stress = (row.get("von_mises_max_mpa") or {}).get("value")
        row["factor_of_safety"] = _sim.strength_factor(strength, stress)


def _faces_text(data: dict[str, Any]) -> str:
    faces = data.get("faces") or []
    kinds = ", ".join(str(f.get("surface")) for f in faces)
    return f"{len(faces)} face(s) ({kinds})"


async def register_simulation_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register the SOLIDWORKS Simulation tools with FastMCP.

    Args:
        mcp (FastMCP): The MCP server.
        adapter (SolidWorksAdapter): Adapter used by every tool.
        config (dict[str, Any]): Server configuration (unused).

    Returns:
        int: Number of tools registered.
    """
    mcp = with_tool_boundary(mcp)

    def _supports(method: str) -> None:
        require_capability(
            adapter,
            method,
            f"The active adapter does not support {method}; nothing was done.",
        )

    @mcp.tool()
    async def create_study(input_data: CreateStudyInput) -> dict[str, Any]:
        """Create a SOLIDWORKS Simulation study (linear static, frequency, buckling or steady-state thermal) on the active part and make it the active study.

        The first step of a simulation: then `set_study_material`, `add_fixture`,
        `add_load`, `mesh_study`, `run_study` and `get_study_results`; `list_studies`
        shows what a study has. 'frequency' finds natural frequencies (a load is
        optional and pre-stresses the part); 'buckling' finds the factor by which
        the applied loads must grow to buckle the part (it needs a load);
        'thermal' takes `add_thermal_load` instead of fixtures and loads;
        'fatigue' takes `add_fatigue_event`.
        Loads the Simulation add-in if it is not loaded (a
        few seconds the first time). Needs: an open part and a licence that includes
        Simulation. Changes: adds a study. Returns: `data` with `name`, `study_type`,
        `material` (the part's, or null), `adaptive` (`method`; for 'h' also
        `target_accuracy`, `accuracy_bias`, `max_loops`), `body_treatment`
        ('solid' or 'shell'), `shell_count`, and `modes` on a frequency or
        buckling study. Sheet metal is always meshed as a
        shell; if the problem says to treat it as solid, call `create_solid_copy`
        first and create the study on the copy.

        Args:
            input_data: The study. `name` is required; `study_type` is 'static'
                (default), 'frequency', 'buckling', 'thermal' or 'fatigue'; `adaptive` 'none' (or 'h',
                static only); `modes` for frequency and buckling.

        Returns:
            dict[str, Any]: The study created.
        """
        input_data = normalize_input(input_data, CreateStudyInput)
        _supports("create_study")
        result = await adapter.create_study(
            input_data.name,
            input_data.study_type,
            input_data.adaptive,
            input_data.modes,
        )
        require_success(result, context="Failed to create the study")
        data = result.data or {}
        extras = []
        if input_data.adaptive == "h":
            extras.append("H-adaptive")
        if data.get("modes") is not None:
            extras.append(f"{data['modes']} mode(s)")
        if data.get("body_treatment") == "shell":
            extras.append("meshed as a shell")
        detail = f" ({', '.join(extras)})" if extras else ""
        return _success(
            result, f"Created {input_data.study_type} study {input_data.name!r}{detail}"
        )

    @mcp.tool()
    async def set_study_material(input_data: SetStudyMaterialInput) -> dict[str, Any]:
        """Apply a library material to a simulation study's bodies and to the part, and report its strength data.

        Use it right after `create_study`, before `add_fixture` and `add_load`, when
        the part has no material or the problem names one. It also sets the part's
        material; a study keeps the material the part had when it was created, so
        `set_material` alone does not reach an existing study. Find exact names with
        `list_available_materials`. On a part, a study with no fixtures or loads is
        made again to take the material (`study_recreated`); it is refused, with
        nothing changed, when that would remove mesh controls, beam settings or
        fatigue events. Needs: an open part with a study. Changes: the study's and
        the part's material. Returns: `data` with `material`, `database`,
        `elastic_modulus_mpa`, `poisson_ratio`, `yield_strength_mpa` and
        `study_recreated`.

        Args:
            input_data: The material. `material_name` is required; `database` and
                `study` (the active one) are optional.

        Returns:
            dict[str, Any]: The material applied.
        """
        input_data = normalize_input(input_data, SetStudyMaterialInput)
        _supports("set_study_material")
        result = await adapter.set_study_material(
            input_data.material_name,
            input_data.database,
            input_data.study,
            input_data.component,
        )
        require_success(result, context="Failed to set the study material")
        data = result.data or {}
        return _success(
            result,
            f"Study {data.get('study')!r} uses {data.get('material')} "
            f"(E = {data.get('elastic_modulus_mpa')} MPa)",
        )

    @mcp.tool()
    async def add_fixture(input_data: AddFixtureInput) -> dict[str, Any]:
        """Restrain faces of the active part in a simulation study (fixed, immovable, roller/slider, fixed hinge or symmetry).

        Pick the faces with `list_faces` first (e.g. the bolt-hole cylinders) and pass
        their `face_id`s, or points on them in mm. `fixture_type` 'fixed' also stops
        rotation; 'immovable' stops translation only, which changes the answer on a
        shell model (sheet metal); 'roller' lets planar faces slide in their plane;
        'hinge' lets cylindrical faces turn about their axis; 'symmetry' holds a
        half or quarter model's planar cut faces as the missing part would (give
        the model its share of the load). Match the problem. Every face is
        checked (a hinge needs cylinders, a roller or symmetry planes) before
        anything is added. Needs: an open part with a study. Changes: adds a fixture.
        Returns: `data` with `name`, `fixture_type` and `faces` (`face_id`, `surface`,
        `area_mm2` each) - check they are the faces you meant.

        Args:
            input_data: The fixture. `faces` is required; `fixture_type`
                ('fixed', 'immovable', 'roller', 'hinge' or 'symmetry') defaults
                to 'fixed' and `study` to the active one.

        Returns:
            dict[str, Any]: The fixture added.
        """
        input_data = normalize_input(input_data, AddFixtureInput)
        _supports("add_fixture")
        result = await adapter.add_fixture(
            input_data.faces, input_data.fixture_type, input_data.study
        )
        require_success(result, context="Failed to add the fixture")
        data = result.data or {}
        verb = {
            "immovable": "Made immovable",
            "roller": "Put a roller/slider on",
            "hinge": "Hinged",
            "symmetry": "Put a symmetry fixture on",
        }.get(str(data.get("fixture_type")), "Fixed")
        return _success(result, f"{verb} {_faces_text(data)}")

    @mcp.tool()
    async def add_contact_set(input_data: AddContactSetInput) -> dict[str, Any]:
        """Set how two touching components of an assembly interact in a simulation study (no penetration, bonded or free).

        Touching components are bonded unless a contact set says otherwise. Name
        each face as `{"component": "<instance name>", "point_mm": [x, y, z]}`, the
        point in that part's own coordinates (`list_faces` with `component` lists
        them); `faces_a` and `faces_b` must be on different components.
        'no_penetration' lets parts separate and slide (a lap joint, parts
        resting on each other); 'free' ignores the contact. Frequency and
        buckling studies take 'bonded' only. Needs: an open assembly with a
        study. Changes: adds a contact set. Returns: `data` with `name`,
        `contact_type` as SOLIDWORKS reads it back, `faces_a`, `faces_b` and
        `contact_set_count`.

        Args:
            input_data: The contact set. `faces_a` and `faces_b` are required;
                `contact_type` defaults to 'no_penetration' and `study` to the
                active one.

        Returns:
            dict[str, Any]: The contact set added.
        """
        input_data = normalize_input(input_data, AddContactSetInput)
        _supports("add_contact_set")
        result = await adapter.add_contact_set(
            input_data.faces_a,
            input_data.faces_b,
            input_data.contact_type,
            input_data.study,
        )
        require_success(result, context="Failed to add the contact set")
        data = result.data or {}
        sides = [
            sorted({str(f.get("component")) for f in data.get(key) or []})
            for key in ("faces_a", "faces_b")
        ]
        return _success(
            result,
            f"Added a {str(data.get('contact_type')).replace('_', ' ')} contact "
            f"set between {', '.join(sides[0])} and {', '.join(sides[1])}",
        )

    @mcp.tool()
    async def add_bolt_connector(input_data: AddBoltConnectorInput) -> dict[str, Any]:
        """Join two components of an assembly in a simulation study with a bolt and nut through coaxial holes.

        Give a point on the circular rim of each hole: `head_edge` where the
        head sits and `nut_edge` where the nut sits, each `{"component",
        "point_mm"}` in that part's own coordinates. The study needs a contact
        set between the two components first (`add_contact_set`, usually
        'no_penetration'), and `preload_n` must be positive: SOLIDWORKS stops the
        solve in a dialog otherwise, so both are refused here. Needs: an open
        assembly with a study. `preload_n` is an axial force in N, not a
        tightening torque. Changes: adds a bolt. Returns: `data` with `name`,
        the read-back `shank_diameter_mm`, `head_diameter_mm`, `preload_n` and
        `preload_type` ("axial"), and both rims' `radius_mm`. After `run_study`,
        `get_study_results` reports the bolt's forces in `connector_forces`.

        Args:
            input_data: The bolt. `head_edge`, `nut_edge` and `shank_diameter_mm`
                are required; `preload_n` defaults to 1 N, `material` to Alloy
                Steel and `study` to the active one.

        Returns:
            dict[str, Any]: The bolt added.
        """
        input_data = normalize_input(input_data, AddBoltConnectorInput)
        _supports("add_bolt_connector")
        result = await adapter.add_bolt_connector(
            input_data.head_edge,
            input_data.nut_edge,
            input_data.shank_diameter_mm,
            input_data.head_diameter_mm,
            input_data.preload_n,
            input_data.material,
            input_data.study,
        )
        require_success(result, context="Failed to add the bolt")
        data = result.data or {}
        head = (data.get("head_edge") or {}).get("component")
        nut = (data.get("nut_edge") or {}).get("component")
        return _success(
            result,
            f"Added {data.get('name')}: a {data.get('shank_diameter_mm')} mm bolt, "
            f"head on {head}, nut on {nut}",
        )

    @mcp.tool()
    async def add_pin_connector(input_data: AddPinConnectorInput) -> dict[str, Any]:
        """Join two components of an assembly in a simulation study with a pin through coaxial holes.

        Name each hole's cylindrical wall as `{"component": "<instance name>",
        "point_mm": [x, y, z]}` in that part's own coordinates: `faces_a` on one
        component, `faces_b` on another, coaxial and of equal radius. `keyed`
        stops rotation about the pin. Touching components stay bonded unless a
        contact set says otherwise, so add a 'free' or 'no_penetration' contact
        set (`add_contact_set`) for the pin to carry the load. Needs: an open
        assembly with a study. Changes: adds a pin. Returns: `data` with `name`,
        `keyed`, `faces_a` and `faces_b`. After `run_study`,
        `get_study_results` reports its forces in `connector_forces`.

        Args:
            input_data: The pin. `faces_a` and `faces_b` are required; `keyed`
                defaults to false and `study` to the active one.

        Returns:
            dict[str, Any]: The pin added.
        """
        input_data = normalize_input(input_data, AddPinConnectorInput)
        _supports("add_pin_connector")
        result = await adapter.add_pin_connector(
            input_data.faces_a,
            input_data.faces_b,
            input_data.keyed,
            input_data.study,
        )
        require_success(result, context="Failed to add the pin")
        data = result.data or {}
        kind = "keyed pin" if data.get("keyed") else "pin"
        return _success(result, f"Added {data.get('name')}: a {kind}")

    @mcp.tool()
    async def add_load(input_data: AddLoadInput) -> dict[str, Any]:
        """Add a force (N), a pressure (MPa) or a torque (N·m) on faces of the active part in a simulation study, or a force along beams.

        A force is the total over all the faces, pushing into each (`direction`
        'normal') or along a reference plane's normal (e.g. 'Top Plane' = +Y); a
        pressure pushes into each face. `reverse` pulls instead. A torque on a
        shaft's cylindrical faces turns about their axis (a reference axis is
        created there), or about `axis`; positive is right-handed about the
        reply's `axis.axis_direction`, `reverse` turns it the other way. Pick faces with
        `list_faces`. Frames (after `set_study_beams`): faces on a beam are
        refused - load a beam end through a solid block it touches, or give
        `beams` for a force spread along whole beams (`per_length` for N/m; the
        reply says the newtons each beam got). Needs: an open part with a study.
        Changes: adds a load. Returns: `data` with `name`, `load_type`, `value`,
        `units`, `direction`, `reverse` and `faces` (`face_id`, `surface`,
        `area_mm2`), a torque also `axis` (`name`, `created`, `axis_point_mm`,
        `axis_direction`), or with beams `beams` (`name`, `length_mm`,
        `applied_total_n`) and `applied_total_n`.

        Args:
            input_data: The load. `load_type`, `value` and `faces` or `beams` are
                required; `direction` ('normal'), `reverse` (off), `per_length`
                (off), `axis` (torque) and `study` are optional.

        Returns:
            dict[str, Any]: The load added.
        """
        input_data = normalize_input(input_data, AddLoadInput)
        _supports("add_load")
        result = await adapter.add_load(
            input_data.faces,
            input_data.load_type,
            input_data.value,
            input_data.direction,
            input_data.reverse,
            input_data.study,
            input_data.beams,
            input_data.per_length,
            input_data.axis,
        )
        require_success(result, context="Failed to add the load")
        data = result.data or {}
        if "beams" in data:
            rows = data.get("beams") or []
            return _success(
                result,
                f"Added {data.get('applied_total_n')} N along {len(rows)} beam(s) "
                f"({data.get('value')} {data.get('units')})",
            )
        text = (
            f"Added a {data.get('value')} {data.get('units')} {data.get('load_type')} "
            f"on {_faces_text(data)}"
        )
        axis = data.get("axis")
        if isinstance(axis, dict):
            made = "a new reference axis" if axis.get("created") else "reference axis"
            text += f", about {made} {axis.get('name')}"
        return _success(result, text)

    @mcp.tool()
    async def add_thermal_load(input_data: AddThermalLoadInput) -> dict[str, Any]:
        """Add a temperature, heat power, heat flux or convection to faces in a thermal study.

        A steady-state thermal study needs at least one 'temperature' or
        'convection' (where heat leaves); 'heat_power' (W) and 'heat_flux'
        (W/m^2) put heat in. Faces with nothing on them are insulated. Pick
        faces with `list_faces`. Needs: a thermal study (create_study with
        study_type 'thermal'). Changes: adds the load. Returns: `data` with
        `name`, `load_type`, `value` and `unit` read back (`ambient_c` for
        convection), `faces` and the study's `thermal_loads`.

        Args:
            input_data: `faces`, `load_type` and `value` are required;
                `ambient_c` for convection; `study` optional.

        Returns:
            dict[str, Any]: The load, read back.
        """
        input_data = normalize_input(input_data, AddThermalLoadInput)
        _supports("add_thermal_load")
        result = await adapter.add_thermal_load(
            input_data.faces,
            input_data.load_type,
            input_data.value,
            input_data.ambient_c,
            input_data.study,
        )
        require_success(result, context="Failed to add the thermal load")
        data = result.data or {}
        extra = (
            f" to {data.get('ambient_c')} degC"
            if data.get("load_type") == "convection"
            else ""
        )
        return _success(
            result,
            f"Added {str(data.get('load_type')).replace('_', ' ')} {data.get('value')} "
            f"{data.get('unit')}{extra} on {len(data.get('faces') or [])} face(s)",
        )

    @mcp.tool()
    async def set_thermal_transient(
        input_data: SetThermalTransientInput,
    ) -> dict[str, Any]:
        """Make a thermal study transient: temperatures over time from a starting temperature.

        Use it for "how long until it cools to 40 degC" or "how hot after 10
        minutes". The whole part starts at `initial_temperature_c`; add heat
        and convection with `add_thermal_load` as for steady state (a
        transient study needs no fixed temperature or convection: heat into an
        insulated part is valid). SOLIDWORKS steps backward Euler, so a coarse
        step lags the exact curve: take 10 or more steps per time constant.
        Calling it again changes the times and the starting temperature.
        Needs: an open part with a thermal study (create_study with study_type
        'thermal'). Changes: the study's solution type and times, and its
        starting temperature. Returns: `data` with `solution`, `total_time_s`,
        `time_step_s`, `steps` and `initial_temperature_c` read back; after
        `run_study`, `get_study_results` adds `history`.

        Args:
            input_data: `total_time_s`, `time_step_s` and
                `initial_temperature_c` are required; `study` optional.

        Returns:
            dict[str, Any]: The study's transient settings, read back.
        """
        input_data = normalize_input(input_data, SetThermalTransientInput)
        _supports("set_thermal_transient")
        result = await adapter.set_thermal_transient(
            input_data.total_time_s,
            input_data.time_step_s,
            input_data.initial_temperature_c,
            input_data.study,
        )
        require_success(result, context="Failed to make the study transient")
        data = result.data or {}
        return _success(
            result,
            f"Study {data.get('study')} is transient: {data.get('total_time_s')} s in "
            f"{data.get('steps')} steps of {data.get('time_step_s')} s from "
            f"{data.get('initial_temperature_c')} degC",
        )

    @mcp.tool()
    async def add_fatigue_event(input_data: AddFatigueEventInput) -> dict[str, Any]:
        """Add a constant-amplitude event to a fatigue study: a solved static study's stresses, repeated.

        Use it for "how many cycles until it fails" or "the damage after N
        cycles". First solve a static study with the load at its peak, then
        `create_study` with study_type 'fatigue' and add one or more events.
        The S-N curve is the material's: of the library materials only 7075-T6
        (SN), Ductile Iron (SN) and Gray Cast Iron (SN) have one, so set one of
        them before the static study. Mean-stress correction is not
        available. `get_study_results` then gives `life_cycles`,
        `damage_percent` (100 is failure) and `load_factor` (how much the
        stress could grow for the cycles given). Needs: a fatigue study and a
        static study. Changes: adds an event. Returns: `data` with `event`,
        `static_study`, `cycles`, `loading`, `scale`,
        `strength_reduction_factor` and the study's `events`.

        Args:
            input_data: `static_study` and `cycles` are required; `loading`,
                `loading_ratio`, `scale`, `strength_reduction_factor` and
                `study` optional.

        Returns:
            dict[str, Any]: The event, read back.
        """
        input_data = normalize_input(input_data, AddFatigueEventInput)
        _supports("add_fatigue_event")
        result = await adapter.add_fatigue_event(
            input_data.static_study,
            input_data.cycles,
            input_data.loading,
            input_data.loading_ratio,
            input_data.scale,
            input_data.strength_reduction_factor,
            input_data.study,
        )
        require_success(result, context="Failed to add the fatigue event")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('event')}: {data.get('cycles')} cycles "
            f"{str(data.get('loading')).replace('_', ' ')} of study "
            f"{data.get('static_study')}",
        )

    @mcp.tool()
    async def create_motion_study(
        input_data: CreateMotionStudyInput,
    ) -> dict[str, Any]:
        """Make a Motion Analysis study on the active assembly: how its parts move over time.

        Use it for mechanisms: a falling or swinging part, a motor turning a
        wheel. Moving parts follow the mates (a concentric and a coincident
        mate leave a hinge); fixed components stay put. Then
        `add_motion_motor`, `run_motion_study` and `get_motion_results`.
        Reuses a study of the same name, with its motors, springs and
        gravity; asking for another gravity than it has (or none) is refused,
        so use a new name for that. Needs: an open assembly and
        SOLIDWORKS Motion (Premium or Simulation, the Motion add-in on).
        Changes: the study's type and duration, and adds gravity when it has
        none. Returns: `data` with
        `name`, `study_type`, `duration_s` and `gravity` (`direction`,
        `strength_m_s2`) or null.

        Args:
            input_data: `name` and `duration_s` are required; `gravity`
                optional ('-y' by default, null for none).

        Returns:
            dict[str, Any]: The study.
        """
        input_data = normalize_input(input_data, CreateMotionStudyInput)
        _supports("create_motion_study")
        result = await adapter.create_motion_study(
            input_data.name, input_data.duration_s, input_data.gravity
        )
        require_success(result, context="Failed to create the motion study")
        data = result.data or {}
        gravity = (data.get("gravity") or {}).get("direction")
        return _success(
            result,
            f"Motion study {data.get('name')}: {data.get('duration_s')} s, "
            f"gravity {gravity or 'off'}",
        )

    @mcp.tool()
    async def add_motion_motor(input_data: AddMotionMotorInput) -> dict[str, Any]:
        """Add a rotary or linear motor to a motion study: constant speed, a set distance then hold, or an oscillation.

        Give a point on the component's face (its own part coordinates, as
        `list_faces` on the part reports them). A rotary motor (default)
        goes on a cylindrical face and turns the part about its axis; a
        linear one goes on a flat face and moves the part along its outward
        normal. `motion`: `constant` (`speed_rpm` / `speed_mm_s`);
        `distance` (`distance_deg` / `distance_mm` over `duration_s` from
        `start_s`, a smooth ramp, then the motor holds the part there);
        `oscillating` (`amplitude_deg` / `amplitude_mm` at `frequency_hz`:
        the part swings between its start and the amplitude). Negative
        speeds and distances go the other way. `relative_to` drives it
        relative to another component (60 rpm relative to an arm turning at
        60 rpm turns 120 rpm). The component must be free to move (not
        fixed; a concentric mate makes a hinge).
        Needs: a motion study (`create_motion_study`). Changes: adds a motor.
        Returns: `data` with `motor`, `component`, `motor_type`, `motion`,
        `relative_to` and the motion's values (`speed_rad_s` too for a
        constant rotary motor).

        Args:
            input_data: `component` and `face_point_mm` are required, plus
                the fields of the chosen motion; the rest optional.

        Returns:
            dict[str, Any]: The motor.
        """
        input_data = normalize_input(input_data, AddMotionMotorInput)
        _supports("add_motion_motor")
        result = await adapter.add_motion_motor(
            input_data.component,
            input_data.face_point_mm,
            input_data.speed_rpm,
            input_data.study,
            input_data.profile(),
        )
        require_success(result, context="Failed to add the motor")
        data = result.data or {}
        return _success(result, f"Added {data.get('motor')}: {_motor_text(data)}")

    @mcp.tool()
    async def add_motion_spring(input_data: AddMotionSpringInput) -> dict[str, Any]:
        """Add a linear spring between faces of two components in a motion study.

        The spring acts along the line between the two faces' centres: its
        force is `stiffness_n_mm` x (gap - `free_length_mm`), pulling when the
        gap is longer than the free length. Give each face by a point in its
        component's own part coordinates. No damping. Check by hand: a mass
        m on a spring k swings with period 2 pi sqrt(m / k). Needs: a motion
        study (`create_motion_study`). Changes: adds a spring. Returns:
        `data` with `spring`, `components`, `stiffness_n_mm` and
        `free_length_mm` read back.

        Args:
            input_data: Both components and face points, `stiffness_n_mm`
                and `free_length_mm` are required; `study` optional.

        Returns:
            dict[str, Any]: The spring.
        """
        input_data = normalize_input(input_data, AddMotionSpringInput)
        _supports("add_motion_spring")
        result = await adapter.add_motion_spring(
            input_data.component_a,
            input_data.face_point_a_mm,
            input_data.component_b,
            input_data.face_point_b_mm,
            input_data.stiffness_n_mm,
            input_data.free_length_mm,
            input_data.study,
        )
        require_success(result, context="Failed to add the spring")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('spring')} between "
            f"{' and '.join(data.get('components') or [])}: "
            f"{data.get('stiffness_n_mm')} N/mm, free length "
            f"{data.get('free_length_mm')} mm",
        )

    @mcp.tool()
    async def add_motion_force(input_data: AddMotionForceInput) -> dict[str, Any]:
        """Add a constant force on a component's flat face in a motion study.

        The force acts on the face along its outward normal (positive
        `force_n` pulls out of the face, negative pushes into it) and stays
        fixed to the component as it moves. Check by hand: a free mass m
        under F moves F t^2 / (2 m) from rest. Needs: a motion study
        (`create_motion_study`). Changes: adds a force. Returns: `data` with
        `force`, `component`, `force_n` and `direction` (unit vector in the
        component's own coordinates).

        Args:
            input_data: `component`, `face_point_mm` and `force_n` are
                required; `study` optional.

        Returns:
            dict[str, Any]: The force.
        """
        input_data = normalize_input(input_data, AddMotionForceInput)
        _supports("add_motion_force")
        result = await adapter.add_motion_force(
            input_data.component,
            input_data.face_point_mm,
            input_data.force_n,
            input_data.study,
        )
        require_success(result, context="Failed to add the force")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('force')}: {data.get('force_n')} N on "
            f"{data.get('component')} along {data.get('direction')}",
        )

    @mcp.tool()
    async def add_motion_torque(input_data: AddMotionTorqueInput) -> dict[str, Any]:
        """Add a constant torque turning a component about a cylindrical face's axis in a motion study.

        Unlike a motor (fixed speed), a torque speeds the part up: check by
        hand that a free disc turns alpha t^2 / 2 with alpha = T / I. The
        component must be free to turn (a concentric mate makes a hinge).
        Needs: a motion study (`create_motion_study`). Changes: adds a
        torque. Returns: `data` with `torque`, `component` and `torque_n_m`.

        Args:
            input_data: `component`, `face_point_mm` and `torque_n_m` are
                required; `study` optional.

        Returns:
            dict[str, Any]: The torque.
        """
        input_data = normalize_input(input_data, AddMotionTorqueInput)
        _supports("add_motion_torque")
        result = await adapter.add_motion_torque(
            input_data.component,
            input_data.face_point_mm,
            input_data.torque_n_m,
            input_data.study,
        )
        require_success(result, context="Failed to add the torque")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('torque')}: {data.get('torque_n_m')} N.m on "
            f"{data.get('component')}",
        )

    @mcp.tool()
    async def add_motion_damper(input_data: AddMotionDamperInput) -> dict[str, Any]:
        """Add a linear damper between faces of two components in a motion study.

        Its force is `damping_n_s_mm` times how fast the faces close or part,
        resisting it; pair it with `add_motion_spring` for a damped swing
        (damping ratio c / (2 sqrt(k m))). Give each face by a point in its
        component's own part coordinates. Needs: a motion study
        (`create_motion_study`). Changes: adds a damper. Returns: `data` with
        `damper`, `components` and `damping_n_s_mm` read back.

        Args:
            input_data: Both components and face points and
                `damping_n_s_mm` are required; `study` optional.

        Returns:
            dict[str, Any]: The damper.
        """
        input_data = normalize_input(input_data, AddMotionDamperInput)
        _supports("add_motion_damper")
        result = await adapter.add_motion_damper(
            input_data.component_a,
            input_data.face_point_a_mm,
            input_data.component_b,
            input_data.face_point_b_mm,
            input_data.damping_n_s_mm,
            input_data.study,
        )
        require_success(result, context="Failed to add the damper")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('damper')} between "
            f"{' and '.join(data.get('components') or [])}: "
            f"{data.get('damping_n_s_mm')} N.s/mm",
        )

    @mcp.tool()
    async def run_motion_study(
        input_data: MotionStudyInput | None = None,
    ) -> dict[str, Any]:
        """Calculate a Motion Analysis study (gravity, motors and mates over its duration).

        Run it after `create_motion_study` and `add_motion_motor`, then read
        positions with `get_motion_results`. Needs: a Motion Analysis study.
        Changes: the study's results. Returns: `data` with `study`,
        `duration_s`, `frames` (25 per second), `features` and
        `solve_seconds`.

        Args:
            input_data: Optional: `study` (the active one).

        Returns:
            dict[str, Any]: The run.
        """
        input_data = normalize_input(input_data or MotionStudyInput(), MotionStudyInput)
        _supports("run_motion_study")
        result = await adapter.run_motion_study(input_data.study)
        require_success(result, context="Failed to calculate the motion study")
        data = result.data or {}
        return _success(
            result,
            f"Calculated {data.get('study')}: {data.get('duration_s')} s in "
            f"{data.get('frames')} frames",
        )

    @mcp.tool()
    async def get_motion_results(
        input_data: GetMotionResultsInput,
    ) -> dict[str, Any]:
        """Read where components are over a calculated motion study: position and rotation by time.

        For each component: `displacement_mm` (its origin, first to last
        frame), `rotation_deg` (summed turn, positive the way it first
        turns), `average_velocity_mm_s`, `average_speed_rpm` and `frames`
        (`time_s`, `origin_mm` in assembly mm, `rotation_deg`). Frames come
        25 per second. Check them by hand: a free fall drops g t^2 / 2; a
        motor turns 6 x rpm degrees per second. Needs: `run_motion_study`
        done, and done again after any change: that is not checked. Read-only.
        It moves the study's timeline.

        Args:
            input_data: `components` is required; `study` and `max_samples`
                optional.

        Returns:
            dict[str, Any]: The positions over time.
        """
        input_data = normalize_input(input_data, GetMotionResultsInput)
        _supports("get_motion_results")
        result = await adapter.get_motion_results(
            input_data.components, input_data.study, input_data.max_samples
        )
        require_success(result, context="Failed to read the motion results")
        data = result.data or {}
        parts = [
            f"{name} moved {got.get('displacement_mm')} mm, turned "
            f"{got.get('rotation_deg')} deg"
            for name, got in (data.get("components") or {}).items()
        ]
        return _success(result, "; ".join(parts) or "No components")

    @mcp.tool()
    async def trace_motion_point(input_data: TraceMotionPointInput) -> dict[str, Any]:
        """Trace a point on a moving component in assembly coordinates after a motion study.

        After run_motion_study, use point_mm for the local tip or omit it
        for the origin. By default read every output frame. Between frames
        SOLIDWORKS shows the preceding frame. Run the study again after any
        change: that is not checked. Read-only. Restores the study time.

        Args:
            input_data: Component, optional point, study, sample count and
                assembly reference in mm.

        Returns:
            dict[str, Any]: Time and XYZ path, sampled length and bounds,
                plus maximum distance if reference_mm was supplied.
        """
        input_data = normalize_input(input_data, TraceMotionPointInput)
        _supports("trace_motion_point")
        result = await adapter.trace_motion_point(
            input_data.component,
            input_data.point_mm,
            input_data.study,
            input_data.samples,
            input_data.reference_mm,
        )
        require_success(result, context="Failed to trace the motion point")
        return _success(result, f"Traced a point on {input_data.component}")

    @mcp.tool()
    async def add_remote_load(input_data: AddRemoteLoadInput) -> dict[str, Any]:
        """Add a remote load: a force (N, global X/Y/Z) acting at a point, carried to the part through faces.

        Use it when a problem gives a force with a location, e.g. "(10, 10, 10) N
        at (50, -50, 50) mm" on a face. `connection` 'rigid' keeps the faces'
        shape; 'distributed' lets them deform. Pick faces with `list_faces`.
        SOLIDWORKS does not read the settings back, so check after `run_study`:
        `get_study_results` `reaction_force_n` should balance `force_n` (equal
        and opposite). Needs: an open part with a study. Changes: adds a load.
        Returns: `data` with `name`, `force_n`, `location_mm`, `connection`,
        `coordinate_system` and `faces`.

        Args:
            input_data: The load. `faces`, `force_n`, `location_mm` and
                `connection` are required; `study` is the active one.

        Returns:
            dict[str, Any]: The remote load added.
        """
        input_data = normalize_input(input_data, AddRemoteLoadInput)
        _supports("add_remote_load")
        result = await adapter.add_remote_load(
            input_data.faces,
            input_data.force_n,
            input_data.location_mm,
            input_data.connection,
            input_data.study,
        )
        require_success(result, context="Failed to add the remote load")
        data = result.data or {}
        return _success(
            result,
            f"Added a {data.get('connection')} remote load {data.get('force_n')} N "
            f"at {data.get('location_mm')} mm on {_faces_text(data)}",
        )

    @mcp.tool()
    async def probe_study_results(input_data: ProbeStudyResultsInput) -> dict[str, Any]:
        """Read the displacement and von Mises stress at given points of a solved static simulation study.

        Use it when a question asks for a value at a place (mid-span, a hole's
        edge, a shaft's surface) rather than the model's maximum. Other study
        types are refused: use `get_study_results`. Each point's
        values are read at its nearest mesh node: the reply gives that `node`, its
        position and `distance_mm`, so a finer mesh (`add_mesh_control`) brings
        the node closer. Probe away from fixtures and sharp re-entrant corners,
        where stress depends on the mesh. Needs: a solved static study (results of an
        older geometry are refused). Read-only.
        Returns: `data` with `geometry_since_solve`, `points`, each with `point`, `node`, `node_mm`,
        `distance_mm`, `displacement_mm` (`ux`, `uy`, `uz`, `resultant`) and
        `von_mises_mpa`.

        Args:
            input_data: `points` (required) and `study` (the active one).

        Returns:
            dict[str, Any]: The values at each point.
        """
        input_data = normalize_input(input_data, ProbeStudyResultsInput)
        _supports("probe_study_results")
        result = await adapter.probe_study_results(input_data.points, input_data.study)
        require_success(result, context="Failed to read results at the points")
        rows = (result.data or {}).get("points") or []
        text = f"Read {len(rows)} point(s)"
        if len(rows) == 1:
            row = rows[0]
            text += (
                f": {row['displacement_mm']['resultant']} mm, "
                f"{row['von_mises_mpa']} MPa at node {row['node']}"
            )
        return _success(result, text)

    @mcp.tool()
    async def add_mesh_control(input_data: AddMeshControlInput) -> dict[str, Any]:
        """Refine a simulation study's mesh locally on faces or edges (a mesh control), where stress concentrates.

        Use it at holes, fillets and notches where a value matters: a finer mesh
        there gives a peak stress the coarse global mesh misses, without meshing
        the whole part finely. `element_size_mm` must be below the study's global
        element size; `ratio` (1.1 to 3, default 1.5) is how fast elements grow
        away from it. The control takes effect at the next mesh: call `mesh_study`
        again if the study is already meshed (`run_study` meshes only a study
        with no mesh, or one whose model changed), and pass its `element_size_mm`
        again if you gave one. Needs: a study. Changes: adds a mesh control. Returns:
        `data` with `name`, `element_size_mm` and `ratio` as read back,
        `entity_count`, `faces` or `edges` and `global_element_size_mm`.

        Args:
            input_data: The control. `faces` or `edges`, and `element_size_mm`,
                are required; `ratio` (1.5) and `study` (the active one) are
                optional.

        Returns:
            dict[str, Any]: The mesh control added.
        """
        input_data = normalize_input(input_data, AddMeshControlInput)
        _supports("add_mesh_control")
        result = await adapter.add_mesh_control(
            input_data.faces,
            input_data.edges,
            input_data.element_size_mm,
            input_data.ratio,
            input_data.study,
        )
        require_success(result, context="Failed to add the mesh control")
        data = result.data or {}
        on = data.get("faces") if data.get("faces") is not None else data.get("edges")
        kind = "face(s)" if data.get("faces") is not None else "edge(s)"
        return _success(
            result,
            f"Added {data.get('name')}: {data.get('element_size_mm')} mm elements, "
            f"ratio {data.get('ratio')}, on {len(on or [])} {kind}",
        )

    @mcp.tool()
    async def mesh_study(input_data: MeshStudyInput | None = None) -> dict[str, Any]:
        """Mesh a simulation study's part with solid elements, at the default or a given element size.

        Optional: `run_study` meshes with the defaults (high quality, default size)
        when there is no mesh. Mesh explicitly to choose a size or draft quality, or
        to see node and element counts before solving. `mesher` picks 'standard',
        'curvature' or 'blended_curvature' (an H-adaptive study needs 'standard').
        Needs: an open part with a study. Changes: the study's mesh. Returns:
        `data` with `quality`, `mesher`, `element_size_mm`, `node_count` and
        `element_count`, and `mesh_controls` (`name`, `element_size_mm`, `ratio`,
        `entity_count`) when the study has any.

        Args:
            input_data: Optional: `quality` ('high'), `element_size_mm` (default
                size), `mesher` (the study's) and `study` (the active one).

        Returns:
            dict[str, Any]: The mesh made.
        """
        input_data = normalize_input(input_data or MeshStudyInput(), MeshStudyInput)
        _supports("mesh_study")
        result = await adapter.mesh_study(
            input_data.quality,
            input_data.element_size_mm,
            input_data.study,
            input_data.mesher,
        )
        require_success(result, context="Failed to mesh the study")
        data = result.data or {}
        return _success(
            result,
            f"Meshed {data.get('node_count')} nodes / {data.get('element_count')} "
            f"elements at {data.get('element_size_mm')} mm ({data.get('quality')})",
        )

    @mcp.tool()
    async def run_study(input_data: StudyInput | None = None) -> dict[str, Any]:
        """Solve a simulation study, meshing it first with the defaults if it has no mesh.

        Refuses a study without a material, a fixture or a load, naming what is
        missing. Save the document first (`save_file`): now and then SOLIDWORKS
        closes during a solve, and only what is saved survives. If the model changed since the mesh was made (a new or moved
        feature, `set_dimension`, a moved component), it is meshed again, with
        the quality, size and mesher `mesh_study` last set
        (`mesh_settings_kept`), so a study can be re-run after each design
        change. The change is seen in each body's volume, area, centre of mass
        and inertia, so call `mesh_study` yourself after one that keeps them all
        (a bolt circle turned on a round flange), or when `mesh_compared` is
        false: the mesh was not made in this session. Then read the answer with
        `get_study_results`. Needs: an open part or assembly with a set-up
        study. Changes: the study's mesh and results. Returns: `data` with
        `study`, `solve_seconds`, `meshed_with_defaults`,
        `remeshed_for_new_geometry`, `mesh_compared`, `mesh_settings_kept`,
        `solver_restarted` (the solver got stuck and was started again) and
        `adaptive`.

        Args:
            input_data: Optional: `study` (the active one).

        Returns:
            dict[str, Any]: The solve.
        """
        input_data = normalize_input(input_data or StudyInput(), StudyInput)
        _supports("run_study")
        result = await adapter.run_study(input_data.study)
        require_success(result, context="Failed to run the study")
        data = result.data or {}
        how = " with its mesh settings" if data.get("mesh_settings_kept") else ""
        mesh = (
            f" (meshed again{how} first: the part had changed)"
            if data.get("remeshed_for_new_geometry")
            else " (meshed with the defaults first)"
            if data.get("meshed_with_defaults")
            else f" (meshed{how} first)"
            if how
            else ""
        )
        return _success(
            result,
            f"Solved {data.get('study')!r} in {data.get('solve_seconds')} s{mesh}"
            + (
                "; the solver got stuck once and was started again"
                if data.get("solver_restarted")
                else ""
            ),
        )

    @mcp.tool()
    async def get_study_results(
        input_data: StudyResultsInput | None = None,
    ) -> dict[str, Any]:
        """Read a solved simulation study's key results: displacement and stress, frequencies, buckling factors, temperatures or fatigue life.

        Needs: a solved study; results of an older geometry are refused. Read-only. Returns: `data` with
        `geometry_since_solve` ('unchanged' or 'unknown'), `study_type`, `mesh` and, for a static study, `displacement_mm`
        (`max_resultant`, min/max of `ux`, `uy`, `uz`), `von_mises_mpa`,
        `factor_of_safety` (`min`) and `reaction_force_n` (summed `{x, y, z}`;
        null with `reactions: false`, much quicker on a fine mesh); on an
        assembly also `component_stress` (per component `von_mises_max_mpa`,
        `displacement_max_mm`). Beams add `beam_stress_mpa`, `beam_count` and
        `body_treatment`; with beams only, von Mises and the factor of safety
        are left out (mixed: the solids', `von_mises_scope`). A frequency study gives `modes`
        (`frequency_hz`, `angular_rad_s`, `period_s`, `mass_participation`) and
        `cumulative_mass_participation`. A buckling study gives `modes`
        (`load_factor`) and `critical_load_factor`, the lowest positive: the
        buckling load is the loads times it; negative: only under the reversed
        loads. Thermal: `temperature_c`,
        `heat_flux_w_m2` (transient: `history`).

        Args:
            input_data: Optional: `study` (the active one), `reactions` (true).
                For static solids, supply positive `strength_mpa` for a separate
                factor against peak von Mises stress, also per component.
                `strength_basis` only labels it (yield, ultimate or custom).
                A part with tensile strength but no yield adds `against_ultimate`.

        Returns:
            dict[str, Any]: The results.
        """
        input_data = normalize_input(
            input_data or StudyResultsInput(), StudyResultsInput
        )
        _supports("get_study_results")
        result = await adapter.get_study_results(input_data.study, input_data.reactions)
        require_success(result, context="Failed to read the study results")
        data = result.data or {}
        _compare_strength(data, input_data)
        if data.get("study_type") == "fatigue":
            life = data.get("life_cycles") or {}
            damage = data.get("damage_percent") or {}
            return _success(
                result,
                f"Life {life.get('min')} cycles at the worst node; damage up to "
                f"{damage.get('max')} %",
            )
        if data.get("study_type") == "thermal":
            temp = data.get("temperature_c") or {}
            flux = data.get("heat_flux_w_m2") or {}
            if data.get("solution") == "transient":
                return _success(
                    result,
                    f"At {data.get('time_s')} s: temperature {temp.get('min')} to "
                    f"{temp.get('max')} degC ({len(data.get('history') or [])} steps "
                    "in history)",
                )
            return _success(
                result,
                f"Temperature {temp.get('min')} to {temp.get('max')} degC; max heat "
                f"flux {flux.get('max')} W/m^2",
            )
        if data.get("study_type") == "frequency":
            rows = data.get("modes") or []
            return _success(
                result,
                f"First natural frequency {rows[0]['frequency_hz']} Hz "
                f"({len(rows)} mode(s) found)",
            )
        if data.get("study_type") == "buckling":
            rows = data.get("modes") or []
            factor = data.get("critical_load_factor")
            if factor is None:
                lowest = min(r["load_factor"] for r in rows)
                return _success(
                    result,
                    f"No positive buckling load factor (lowest {lowest}): the part "
                    "buckles only under the reversed loads",
                )
            return _success(
                result,
                f"Critical buckling load factor {factor}: the part buckles at "
                f"{factor} x the applied loads",
            )
        top = (data.get("displacement_mm") or {}).get("max_resultant") or {}
        stress = ((data.get("von_mises_mpa") or {}).get("max") or {}).get("value")
        message = f"Max displacement {top.get('value')} mm"
        if "beam_stress_mpa" in data:
            worst = (data.get("beam_stress_mpa") or {}).get("worst_case") or {}
            values = [abs(v["value"]) for v in worst.values() if v]
            message += (
                f"; max beam stress (worst case) {max(values) if values else None} MPa"
            )
            if "von_mises_mpa" in data:
                message += f"; max von Mises (solid bodies) {stress} MPa"
            return _success(result, message)
        message += f"; max von Mises {stress} MPa"
        if data.get("connector_forces"):
            message += f"; forces in {len(data['connector_forces'])} connector(s)"
        return _success(result, message)

    @mcp.tool()
    async def set_study_beams(input_data: SetStudyBeamsInput) -> dict[str, Any]:
        """Treat bodies of a static simulation study as beams, trusses or solids, for frames such as weldments.

        A new study already meshes weldment members as beams and every other body
        as a solid; call this after `create_study` (and `set_study_material`) to
        make a member a truss ('truss': cables, pin-ended links), turn a body back
        into a solid, give section values, or confirm what the study holds. It
        recalculates the study's joints, which connects each beam end to a solid
        body it touches. Beam ends cannot be fixed or loaded directly: extrude a
        small separate block (`merge_result` false) where a member ends, then
        `add_fixture` / `add_load` on the block's faces. Needs: an open part with
        a static study. Changes: the study's body treatment and joints. Returns:
        `data` with `bodies` (`name`, `study_body`, `element` and, for beams and
        trusses, `torsional_constant_mm4`, `shear_factor_y`, `shear_factor_z`),
        `changed`, `beam_count`, `body_treatment` ('beam', 'mixed' or 'solid')
        and `joints_recalculated`.

        Args:
            input_data: Optional: `bodies` ('all'), `element` ('beam'), section
                values and `study` (the active one).

        Returns:
            dict[str, Any]: Every body of the study and how it is treated.
        """
        input_data = normalize_input(input_data, SetStudyBeamsInput)
        _supports("set_study_beams")
        result = await adapter.set_study_beams(
            input_data.bodies,
            input_data.element,
            input_data.torsional_constant_mm4,
            input_data.shear_factor_y,
            input_data.shear_factor_z,
            input_data.study,
        )
        require_success(result, context="Failed to set the study's beams")
        data = result.data or {}
        rows = data.get("bodies") or []
        counts = {
            kind: sum(1 for row in rows if row.get("element") == kind)
            for kind in ("beam", "truss", "solid")
        }
        held = ", ".join(f"{n} {k}" for k, n in counts.items() if n)
        changed = len(data.get("changed") or [])
        return _success(
            result,
            f"Study {data.get('study')!r} holds {held or 'no bodies'} "
            f"({changed} changed)",
        )

    @mcp.tool()
    async def add_gravity(
        input_data: AddGravityInput | None = None,
    ) -> dict[str, Any]:
        """Add gravity (self-weight) to a simulation study, or change the one it has.

        Gravity pulls against a reference plane's normal: the default 'Top Plane'
        pulls down (-Y) at 9.81 m/s^2; `reverse` pulls along the normal. A study
        holds one gravity: a second call edits it (`replaced` true). Every body
        counts, solids and beams alike, so the summed reaction is the part's mass
        times g. Needs: an open part with a study and a material. Changes: the
        study's gravity. Returns: `data` with `name`, `direction`, `reverse`,
        `acceleration_m_s2`, `vector_m_s2` (as SOLIDWORKS stored it, in the
        plane's axes: the third value is along its normal) and `replaced`.

        Args:
            input_data: Optional: `direction` ('Top Plane'), `reverse` (off),
                `acceleration_m_s2` (9.81) and `study` (the active one).

        Returns:
            dict[str, Any]: The gravity.
        """
        input_data = normalize_input(input_data or AddGravityInput(), AddGravityInput)
        _supports("add_gravity")
        result = await adapter.add_gravity(
            input_data.direction,
            input_data.reverse,
            input_data.acceleration_m_s2,
            input_data.study,
        )
        require_success(result, context="Failed to add gravity")
        data = result.data or {}
        verb = "Changed" if data.get("replaced") else "Added"
        side = "along" if data.get("reverse") else "against"
        return _success(
            result,
            f"{verb} gravity of {data.get('acceleration_m_s2')} m/s^2 {side} "
            f"{data.get('direction')}'s normal in {data.get('study')!r}",
        )

    @mcp.tool()
    async def list_studies() -> dict[str, Any]:
        """List the active part's simulation studies and how far each is set up.

        Check a study before `run_study`: its material, fixture and load counts, mesh
        and whether it has results. Never loads the Simulation add-in (without it the
        list is empty and `simulation_loaded` is false). Needs: an open part.
        Read-only. Returns: `data` with `studies` (`name`, `study_type`, `active`,
        `material`, `fixture_count`, `load_count`, `meshed`, `node_count`,
        `element_count`, `has_results`, `geometry_since_solve` ('changed': the
        results are of an older geometry), `adaptive`, `body_treatment` - 'shell' for
        sheet metal, 'beam' or 'mixed' for frames, with `beam_count`),
        `active_study` and `simulation_loaded`.
        """
        _supports("list_studies")
        result = await adapter.list_studies()
        require_success(result, context="Failed to list the studies")
        data = result.data or {}
        return _success(
            result,
            f"{len(data.get('studies') or [])} study(ies); active: "
            f"{data.get('active_study')}",
        )

    @mcp.tool()
    async def list_study_setup(input_data: StudyInput | None = None) -> dict[str, Any]:
        """List a simulation study's fixtures, loads, contact sets, connectors and mesh controls by name.

        Use it to see what a study holds before changing it, and to get the exact
        names `remove_study_item` takes. Needs: a study. Read-only. Returns: `data`
        with `study`, `items` (`name` as SOLIDWORKS holds it, `kind` - 'fixture',
        'load', 'contact_set', 'connector' or 'mesh_control' - `type` such as
        'fixed', 'symmetry', 'force', 'pressure', 'torque', 'remote', 'gravity',
        'bolt', 'pin', 'no_penetration', `entity_count` and `suppressed`) and
        `counts` per kind.

        Args:
            input_data: Optional: `study` (the active one).

        Returns:
            dict[str, Any]: The study's items.
        """
        input_data = normalize_input(input_data or StudyInput(), StudyInput)
        _supports("list_study_setup")
        result = await adapter.list_study_setup(input_data.study)
        require_success(result, context="Failed to list the study setup")
        data = result.data or {}
        counts = data.get("counts") or {}
        listed = ", ".join(f"{n} {k}" for k, n in counts.items() if n) or "nothing"
        return _success(result, f"Study {data.get('study')!r} holds {listed}")

    @mcp.tool()
    async def remove_study_item(input_data: RemoveStudyItemInput) -> dict[str, Any]:
        """Remove one fixture, load, contact set, connector or mesh control from a simulation study by name.

        Change a setup without starting a new study: remove an item, then add its
        replacement. Take the name from `list_study_setup` (an exact match first,
        else ignoring case); an unknown name is an error listing the study's items,
        and nothing is removed. Results already solved stay until the next solve but
        no longer match the setup (`results_stale`): call `run_study` again before
        reading them. Needs: a study. Changes: deletes the item. Returns: `data` with
        `removed` (`name`, `kind`, `type`), `counts` per kind left and
        `results_stale`.

        Args:
            input_data: `name` (required) and `study` (the active one).

        Returns:
            dict[str, Any]: What was removed and what is left.
        """
        input_data = normalize_input(input_data, RemoveStudyItemInput)
        _supports("remove_study_item")
        result = await adapter.remove_study_item(input_data.name, input_data.study)
        require_success(result, context="Failed to remove the study item")
        data = result.data or {}
        removed = data.get("removed") or {}
        text = f"Removed {removed.get('kind')} {removed.get('name')!r}"
        if data.get("results_stale"):
            text += "; the study's results are stale - call run_study again"
        return _success(result, text)

    @mcp.tool()
    async def create_solid_copy(
        input_data: CreateSolidCopyInput | None = None,
    ) -> dict[str, Any]:
        """Save the active part as a plain solid copy (Parasolid round trip) so Simulation meshes sheet metal as solid.

        Simulation always meshes a sheet-metal part as a shell, and the API has no
        "treat as solid" switch. When a problem says to use a solid mesh on sheet
        metal, call this first: it exports the part to Parasolid (.x_t), imports
        it as a new part without sheet-metal features, re-applies the material,
        saves it and makes it the active document. Then `create_study` on the copy
        (`body_treatment` 'solid'). Face ids from `list_faces` on the original do
        not carry over: list the faces again. Needs: an open part. Changes: writes
        the .x_t and .sldprt, replacing earlier ones of those names, and opens the
        copy. Returns: `data` with `path`,
        `parasolid_path`, `material` and `volume_mm3` (`original`, `copy`; they
        must match).

        Args:
            input_data: Optional: `output_path` ('<name>_solid.sldprt' beside the
                part).

        Returns:
            dict[str, Any]: The solid copy.
        """
        input_data = normalize_input(
            input_data or CreateSolidCopyInput(), CreateSolidCopyInput
        )
        _supports("create_solid_copy")
        result = await adapter.create_solid_copy(input_data.output_path)
        require_success(result, context="Failed to create the solid copy")
        data = result.data or {}
        return _success(
            result,
            f"Opened the solid copy {data.get('path')} (material "
            f"{data.get('material')})",
        )

    @mcp.tool()
    async def create_flow_project(input_data: CreateFlowProjectInput) -> dict[str, Any]:
        """Create a SOLIDWORKS Flow Simulation project for flow inside the open part.

        Use it for a pressure drop or the flow through a pipe, duct or manifold:
        the fluid fills the part's closed inner space, so openings must be closed
        by lids (solid caps) whose inner faces then take the inlet and outlet.
        The default template is water, internal flow. Then `add_flow_boundary`
        (an inlet and a pressure opening), `add_flow_goal`, `run_flow_project`.
        Needs: an open part saved to a file (Flow Simulation keeps its project
        beside it) and Flow Simulation. Changes: adds the project. Returns:
        `data` with `project`, `template` and `projects`.

        Args:
            input_data: `name` required; `template` optional.

        Returns:
            dict[str, Any]: The new project.
        """
        input_data = normalize_input(input_data, CreateFlowProjectInput)
        _supports("create_flow_project")
        result = await adapter.create_flow_project(input_data.name, input_data.template)
        require_success(result, context="Failed to create the flow project")
        data = result.data or {}
        return _success(result, f"Created flow project {data.get('project')!r}")

    @mcp.tool()
    async def add_flow_boundary(input_data: AddFlowBoundaryInput) -> dict[str, Any]:
        """Add an inlet, outlet or pressure opening on faces of a flow project.

        Put conditions on the inner faces of the lids, where the fluid meets
        them. A project needs one pressure opening (environment_pressure,
        101325 Pa is the atmosphere) and usually one inlet (a velocity, volume
        or mass flow). Values are SI; pressures are absolute. Pick faces with
        `list_faces`. Needs: a flow project (create_flow_project). Changes: adds
        the condition. Returns: `data` with `name`, `condition`, `value` and
        `unit` read back, and `faces` as Flow Simulation names them.

        Args:
            input_data: `faces`, `condition` and `value` required; `project`
                optional.

        Returns:
            dict[str, Any]: The condition, read back.
        """
        input_data = normalize_input(input_data, AddFlowBoundaryInput)
        _supports("add_flow_boundary")
        result = await adapter.add_flow_boundary(
            input_data.faces,
            input_data.condition,
            input_data.value,
            input_data.project,
            input_data.temperature_k,
        )
        require_success(result, context="Failed to add the flow boundary")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('name')}: {data.get('value')} {data.get('unit')} on "
            f"{len(data.get('faces') or [])} face(s)",
        )

    @mcp.tool()
    async def add_flow_goal(input_data: AddFlowGoalInput) -> dict[str, Any]:
        """Add a surface goal on faces of a flow project: the value read after the solve.

        A goal is how a result comes back: e.g. the average static pressure on
        the inlet and on the outlet lid gives the pressure drop; volume_flow or
        mass_flow on an outlet gives the flow out (negative = leaving). Pick
        faces with `list_faces`. Needs: a flow project. Changes: adds the goal.
        Returns: `data` with `name`, `parameter`, `calculate`, `unit` and
        `faces`.

        Args:
            input_data: `faces` and `parameter` required; `calculate` and
                `project` optional.

        Returns:
            dict[str, Any]: The goal.
        """
        input_data = normalize_input(input_data, AddFlowGoalInput)
        _supports("add_flow_goal")
        result = await adapter.add_flow_goal(
            input_data.faces,
            input_data.parameter,
            input_data.calculate,
            input_data.project,
        )
        require_success(result, context="Failed to add the flow goal")
        data = result.data or {}
        return _success(
            result,
            f"Added goal {data.get('name')} on {len(data.get('faces') or [])} face(s)",
        )

    @mcp.tool()
    async def run_flow_project(
        input_data: FlowProjectInput | None = None,
    ) -> dict[str, Any]:
        """Solve a flow project and return its goals.

        Saves the part, resets the computational domain and mesh to the current
        geometry, and solves (seconds for a small pipe, much longer for big
        parts). Refuses a project with no pressure opening or no goal. Needs:
        a flow project with conditions and goals. Changes: writes results beside
        the part. Returns: `data` with `project`, `conditions` and `goals`
        (`name`, `value`, `unit`, SI; temperatures in K).

        Args:
            input_data: Optional `project`.

        Returns:
            dict[str, Any]: The goals.
        """
        input_data = normalize_input(input_data or FlowProjectInput(), FlowProjectInput)
        _supports("run_flow_project")
        result = await adapter.run_flow_project(input_data.project)
        require_success(result, context="Failed to run the flow project")
        data = result.data or {}
        return _success(result, f"Solved: {_goals_text(data.get('goals') or [])}")

    @mcp.tool()
    async def get_flow_results(
        input_data: FlowProjectInput | None = None,
    ) -> dict[str, Any]:
        """Read the goals of a flow project's last solve.

        Use it to read results again without solving (run_flow_project already
        returns them). Values are SI: Pa, m/s, m^3/s, kg/s, K; a flow leaving
        the part is negative. Needs: a solved flow project; results of an older
        geometry are refused (`results_outdated`). Changes: nothing. Returns:
        `data` with `project`, `goals` (`name`, `value`, `unit`) and
        `geometry_since_solve` ('unchanged', or 'unknown' when not compared).

        Args:
            input_data: Optional `project`.

        Returns:
            dict[str, Any]: The goals.
        """
        input_data = normalize_input(input_data or FlowProjectInput(), FlowProjectInput)
        _supports("get_flow_results")
        result = await adapter.get_flow_results(input_data.project)
        require_success(result, context="Failed to read the flow results")
        data = result.data or {}
        return _success(result, _goals_text(data.get("goals") or []) or "No goals")

    @mcp.tool()
    async def get_flow_field(
        input_data: GetFlowFieldInput | None = None,
    ) -> dict[str, Any]:
        """Read flow results anywhere in the fluid of a solved flow project.

        Gives each quantity's minimum and maximum over the fluid and where they
        are (mm), and its value at the points you give (model mm), e.g. the
        velocity along a pipe's axis or the pressure at two stations. A point
        in a wall or outside the part comes back `in_fluid` false with no
        values. Values are SI (Pa absolute, m/s, K). Needs: a project solved
        with run_flow_project for the present geometry. Changes: nothing. Returns: `data` with
        `quantities` (`unit`, `min`, `max`, `min_at_mm`, `max_at_mm`) and
        `points` (`point_mm`, `in_fluid` and a value per quantity).

        Args:
            input_data: Optional `quantities`, `points_mm` and `project`.

        Returns:
            dict[str, Any]: The field values.
        """
        input_data = normalize_input(
            input_data or GetFlowFieldInput(), GetFlowFieldInput
        )
        _supports("get_flow_field")
        result = await adapter.get_flow_field(
            input_data.quantities, input_data.points_mm, input_data.project
        )
        require_success(result, context="Failed to read the flow field")
        data = result.data or {}
        ranges = "; ".join(
            f"{name} {q.get('min'):.10g} to {q.get('max'):.10g} {q.get('unit')}"
            for name, q in (data.get("quantities") or {}).items()
        )
        points = data.get("points") or []
        inside = sum(1 for p in points if p.get("in_fluid"))
        tail = f"; {inside} of {len(points)} point(s) in the fluid" if points else ""
        return _success(result, ranges + tail)

    @mcp.tool()
    async def set_flow_heat_transfer(
        input_data: SetFlowHeatTransferInput,
    ) -> dict[str, Any]:
        """Turn heat conduction through the part's solid on or off in a flow project.

        With conduction on, heat put into outer faces (`add_flow_heat_source`)
        travels through the walls into the fluid, and the solid gets
        temperatures too; it needs the solid's material from Flow
        Simulation's engineering database (`solid_material`, e.g.
        'Metals\\Aluminum'). Needs: a flow project. Changes: the project's
        heat settings. Returns: `data` with `conduction` and `solid_material`
        read back.

        Args:
            input_data: `conduction` required; `solid_material` and `project`
                optional.

        Returns:
            dict[str, Any]: The settings, read back.
        """
        input_data = normalize_input(input_data, SetFlowHeatTransferInput)
        _supports("set_flow_heat_transfer")
        result = await adapter.set_flow_heat_transfer(
            input_data.conduction, input_data.solid_material, input_data.project
        )
        require_success(result, context="Failed to set heat transfer")
        data = result.data or {}
        state = "on" if data.get("conduction") else "off"
        return _success(
            result,
            f"Heat conduction in solids {state}; solid {data.get('solid_material')}",
        )

    @mcp.tool()
    async def add_flow_heat_source(
        input_data: AddFlowHeatSourceInput,
    ) -> dict[str, Any]:
        """Put heat into faces of a flow project: a power (W) or a heat flux (W/m^2).

        For a heated pipe, a hot chip or a cooled plate; a negative value takes
        heat out. On an outer face the heat reaches the fluid only through the
        solid, so turn conduction on first (`set_flow_heat_transfer`). Then
        read temperatures with `add_flow_goal` (temperature with calculate
        'bulk_average' on an outlet: the mixed fluid temperature;
        solid_temperature on a face) or `get_flow_field`. Needs: a flow
        project. Changes: adds the source. Returns: `data` with `name`,
        `kind`, `value` and `unit` read back, and `faces`.

        Args:
            input_data: `faces`, `kind` and `value` required; `project` optional.

        Returns:
            dict[str, Any]: The source, read back.
        """
        input_data = normalize_input(input_data, AddFlowHeatSourceInput)
        _supports("add_flow_heat_source")
        result = await adapter.add_flow_heat_source(
            input_data.faces, input_data.kind, input_data.value, input_data.project
        )
        require_success(result, context="Failed to add the heat source")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('name')}: {data.get('value')} {data.get('unit')} on "
            f"{len(data.get('faces') or [])} face(s)",
        )

    @mcp.tool()
    async def set_flow_ambient(input_data: SetFlowAmbientInput) -> dict[str, Any]:
        """Set a flow project's ambient conditions: free-stream velocity, pressure, temperature.

        For external flow (a project from an external template such as
        'external_air') this is the wind or current past the part: e.g. air at
        [10, 0, 0] m/s along X; read drag with a force_x goal on the part's
        faces. For internal flow it sets the starting state. Give any of the
        three; the rest stay. Needs: a flow project. Changes: the project's
        conditions. Returns: `data` with `velocity_mps`, `pressure_pa` and
        `temperature_k` read back.

        Args:
            input_data: `velocity_mps`, `pressure_pa`, `temperature_k`
                (at least one) and optional `project`.

        Returns:
            dict[str, Any]: The conditions, read back.
        """
        input_data = normalize_input(input_data, SetFlowAmbientInput)
        _supports("set_flow_ambient")
        result = await adapter.set_flow_ambient(
            input_data.velocity_mps,
            input_data.pressure_pa,
            input_data.temperature_k,
            input_data.project,
        )
        require_success(result, context="Failed to set the ambient conditions")
        data = result.data or {}
        return _success(
            result,
            f"Ambient {data.get('velocity_mps')} m/s, {data.get('pressure_pa')} Pa, "
            f"{data.get('temperature_k')} K",
        )

    @mcp.tool()
    async def set_flow_mesh(input_data: SetFlowMeshInput) -> dict[str, Any]:
        """Set a flow project's global mesh level, 1 (coarse) to 7 (fine).

        A finer mesh resolves small passages and boundary layers better and
        takes longer (each level roughly doubles the cells in each
        direction). The default 3 is coarse for small bores: velocity peaks
        read low. Check a result by solving at two levels: if it hardly
        changes the mesh is fine enough. Needs: a flow project. Changes: the
        mesh settings (the next run_flow_project remeshes). Returns: `data`
        with `level` read back.

        Args:
            input_data: `level` required; `project` optional.

        Returns:
            dict[str, Any]: The level, read back.
        """
        input_data = normalize_input(input_data, SetFlowMeshInput)
        _supports("set_flow_mesh")
        result = await adapter.set_flow_mesh(input_data.level, input_data.project)
        require_success(result, context="Failed to set the mesh level")
        data = result.data or {}
        return _success(result, f"Global mesh level {data.get('level')}")

    @mcp.tool()
    async def export_flow_plot(input_data: ExportFlowPlotInput) -> dict[str, Any]:
        """Write a colour map of a solved flow result on a plane to a PNG file.

        Samples the quantity on a grid across a plane through the part (e.g.
        the xy plane at z = 0 through a pipe's axis) and draws it blue (low)
        to red (high), grey outside the fluid, with a colour bar on the right
        (top = max). Use it to see where flow speeds up, separates or heats.
        Needs: a project solved with run_flow_project for the present
        geometry. Changes: writes the
        PNG. Returns: `data` with `path`, `quantity`, `unit`, `min` and `max`
        drawn, `in_fluid_fraction`, the plane and the image size.

        Args:
            input_data: `quantity`, `plane`, `offset_mm`, `bounds_mm` and
                `output_path` required; `pixels` and `project` optional.

        Returns:
            dict[str, Any]: The image and its range.
        """
        input_data = normalize_input(input_data, ExportFlowPlotInput)
        _supports("export_flow_plot")
        result = await adapter.export_flow_plot(
            input_data.quantity,
            input_data.plane,
            input_data.offset_mm,
            input_data.bounds_mm,
            input_data.output_path,
            input_data.pixels,
            input_data.project,
        )
        require_success(result, context="Failed to export the flow plot")
        data = result.data or {}
        return _success(
            result,
            f"Wrote {data.get('path')}: {data.get('quantity')} {data.get('min'):.6g} "
            f"to {data.get('max'):.6g} {data.get('unit')}",
        )

    @mcp.tool()
    async def add_flow_lids(input_data: AddFlowLidsInput) -> dict[str, Any]:
        """Close a part's openings with lids (solid caps) so it holds a fluid for internal flow.

        Internal flow needs a closed space: give a point on each flat face around
        an opening (a pipe's ring-shaped end face). Each lid covers that whole
        face and grows outward by `thickness_mm`; its inner face, where the
        fluid starts, is then where you put inlets and outlets (the opening's
        old plane). Checked: the part stays one body and grows outward. Needs:
        an open part. Changes: adds an extrusion per lid. Returns: `data` with
        `lids` (`face_point_mm`, `feature`, `volume_added_mm3`).

        Args:
            input_data: `face_points_mm` required; `thickness_mm` optional.

        Returns:
            dict[str, Any]: The lids.
        """
        input_data = normalize_input(input_data, AddFlowLidsInput)
        _supports("add_flow_lids")
        result = await adapter.add_flow_lids(
            input_data.face_points_mm, input_data.thickness_mm
        )
        require_success(result, context="Failed to add the lids")
        data = result.data or {}
        lids = data.get("lids") or []
        return _success(
            result,
            f"Added {len(lids)} lid(s), {data.get('thickness_mm')} mm thick",
        )

    return 37
