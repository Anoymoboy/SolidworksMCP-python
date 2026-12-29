"""Circuit breaker adapter for SolidWorks operations.

Implements the circuit breaker pattern to prevent cascading failures when SolidWorks
operations fail repeatedly.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from enum import Enum
from typing import Any, TypeVar, cast

from loguru import logger

from .base import (
    AdapterHealth,
    AdapterResult,
    AdapterResultStatus,
    ExtrusionParameters,
    LoftParameters,
    MassProperties,
    RevolveParameters,
    SolidWorksAdapter,
    SolidWorksFeature,
    SolidWorksModel,
    SweepParameters,
)
from .solidworks.document_identity import is_conflict

T = TypeVar("T")


def _to_input_dict(params: Any) -> dict[str, Any]:
    """Convert a Pydantic model or plain dict to a flat dict for SoC logging."""
    if hasattr(params, "model_dump"):
        return cast(dict[str, Any], params.model_dump())
    return cast(dict[str, Any], params) if isinstance(params, dict) else {}


class CircuitState(Enum):
    """Circuit breaker states.

    Attributes:
        CLOSED (Any): The closed value.
        HALF_OPEN (Any): The half open value.
        OPEN (Any): The open value.
    """

    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Circuit is open, blocking requests
    HALF_OPEN = "half_open"  # Testing if service is back


class _BreakerBucket:
    """Per-operation circuit breaker state.

    Attributes:
        state (CircuitState): The current state of this bucket.
        failure_count (int): Consecutive failures recorded in ``CLOSED``/``OPEN``.
        last_failure_time (float): ``time.time()`` of the most recent failure.
        half_open_calls (int): Calls let through since entering ``HALF_OPEN``.
    """

    __slots__ = ("state", "failure_count", "last_failure_time", "half_open_calls")

    def __init__(self) -> None:
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time: float = 0.0
        self.half_open_calls = 0


class CircuitBreakerAdapter(SolidWorksAdapter):
    """Circuit breaker wrapper for SolidWorks adapters.

    Each named operation (``create_cut_extrude``, ``list_features``, ...) gets
    its own independent breaker bucket, keyed by the ``operation_name`` passed
    to ``_execute_with_circuit_breaker``. A run of failures on one tool (e.g.
    every ``create_cut_extrude`` attempt failing while a wrong argument count
    is being worked out) trips only that tool's breaker — unrelated read-only
    tools like ``list_features`` or ``get_model_info`` keep working. Before
    this, a single shared ``CircuitState`` meant one failing tool blocked
    every other tool on the adapter, including reads, until the shared
    recovery timeout elapsed.

    Args:
        adapter (SolidWorksAdapter | None): Adapter instance used for the operation.
                                            Defaults to None.
        failure_threshold (int): The failure threshold value. Defaults to 5.
        recovery_timeout (int): The recovery timeout value. Defaults to 60.
        half_open_max_calls (int): The half open max calls value. Defaults to 3.
        config (dict[str, object] | None): Configuration values for the operation. Defaults
                                           to None.

    Attributes:
        adapter (Any): The adapter value.
        failure_threshold (Any): The failure threshold value.
        half_open_max_calls (Any): The half open max calls value.
        recovery_timeout (Any): The recovery timeout value.
    """

    def __init__(
        self,
        adapter: SolidWorksAdapter | None = None,
        failure_threshold: int = 5,
        recovery_timeout: int = 60,
        half_open_max_calls: int = 3,
        config: dict[str, object] | None = None,
    ) -> None:
        """Initialize the circuit breaker adapter.

        Args:
            adapter (SolidWorksAdapter | None): Adapter instance used for the operation.
                                                Defaults to None.
            failure_threshold (int): The failure threshold value. Defaults to 5.
            recovery_timeout (int): The recovery timeout value. Defaults to 60.
            half_open_max_calls (int): The half open max calls value. Defaults to 3.
            config (dict[str, object] | None): Configuration values for the operation. Defaults
                                               to None.

        Returns:
            None: None.
        """
        if adapter is None:
            from .mock_adapter import MockSolidWorksAdapter

            adapter = MockSolidWorksAdapter(config or {})
        super().__init__(config)
        self.adapter = adapter
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max_calls = half_open_max_calls

        # Legacy/default bucket, used by connect() and the generic call() API.
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time: float = 0.0
        self.half_open_calls = 0

        # Per-operation buckets, keyed by operation_name, used by every named
        # method that goes through _execute_with_circuit_breaker.
        self._buckets: dict[str, _BreakerBucket] = {}

    def _get_bucket(self, operation_name: str) -> _BreakerBucket:
        """Get (creating if needed) the breaker bucket for one operation name.

        Args:
            operation_name (str): The operation name value.

        Returns:
            _BreakerBucket: That operation's independent breaker state.
        """
        bucket = self._buckets.get(operation_name)
        if bucket is None:
            bucket = _BreakerBucket()
            self._buckets[operation_name] = bucket
        return bucket

    async def _invoke_with_optional_args(
        self,
        method: Callable[..., Awaitable[T]],
        *args: object,
    ) -> T:
        """Invoke adapter method with args, retrying without args on signature mismatch.

        Args:
            method (Callable[..., Awaitable[T]]): The method value.
            *args (object): Additional positional arguments forwarded to the call.

        Returns:
            T: The result produced by the operation.
        """
        try:
            return await method(*args)
        except TypeError:
            return await method()

    def _should_allow_request(self, bucket: Any = None) -> bool:
        """Check if request should be allowed through circuit breaker.

        Args:
            bucket (Any): The breaker bucket to check. Defaults to ``self``
                (the legacy/default bucket used by ``connect()``/``call()``).

        Returns:
            bool: True if should allow request, otherwise False.
        """
        if bucket is None:
            bucket = self
        if bucket.state == CircuitState.CLOSED:
            return True
        elif bucket.state == CircuitState.OPEN:
            # Check if enough time has passed to try again
            if time.time() - bucket.last_failure_time >= self.recovery_timeout:
                bucket.state = CircuitState.HALF_OPEN
                bucket.half_open_calls = 0
                return True
            return False
        elif bucket.state == CircuitState.HALF_OPEN:
            return bucket.half_open_calls < self.half_open_max_calls

    def _record_success(self, bucket: Any = None) -> None:
        """Record successful operation.

        Args:
            bucket (Any): The breaker bucket to update. Defaults to ``self``.

        Returns:
            None: None.
        """
        if bucket is None:
            bucket = self
        if bucket.state == CircuitState.HALF_OPEN:
            # Reset circuit breaker on success in half-open state
            bucket.state = CircuitState.CLOSED
            bucket.failure_count = 0
            bucket.half_open_calls = 0
        elif bucket.state == CircuitState.CLOSED:
            # Reset failure count on success
            bucket.failure_count = 0

    def _record_failure(self, bucket: Any = None) -> None:
        """Record failed operation.

        Args:
            bucket (Any): The breaker bucket to update. Defaults to ``self``.

        Returns:
            None: None.
        """
        if bucket is None:
            bucket = self
        bucket.failure_count += 1
        bucket.last_failure_time = time.time()

        if bucket.state == CircuitState.HALF_OPEN:
            # Go back to open state
            bucket.state = CircuitState.OPEN
        elif (
            bucket.state == CircuitState.CLOSED
            and bucket.failure_count >= self.failure_threshold
        ):
            # Open circuit breaker
            bucket.state = CircuitState.OPEN
            logger.warning(
                f"Circuit breaker opened after {bucket.failure_count} failures"
            )

    async def _execute_with_circuit_breaker(
        self,
        operation_name: str,
        operation: Callable[[], Awaitable[AdapterResult[T]]],
        input_dict: dict[str, Any] | None = None,
        error_results_are_failures: bool = True,
    ) -> AdapterResult[T]:
        """Build internal execute with circuit breaker.

        Args:
            operation_name (str): The operation name value.
            operation (Callable[[], Awaitable[AdapterResult[T]]]): Callable object executed by
                                                                   the helper.
            input_dict (dict | None): Input parameters for SoC logging. Defaults to None.
            error_results_are_failures (bool): When False, an ERROR result
                returned by the operation counts as a healthy round trip, not a
                breaker failure - only exceptions trip the breaker. For
                diagnostic/lookup operations whose ERROR is an expected answer
                ("the model has rebuild errors", "no such feature"); otherwise
                they would lock themselves out exactly when needed.

        Returns:
            AdapterResult[T]: The result produced by the operation.
        """
        bucket = self._get_bucket(operation_name)
        if not self._should_allow_request(bucket):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Circuit breaker is {bucket.state.value} for {operation_name}",
                metadata={"circuit_state": bucket.state.value},
            )

        if bucket.state == CircuitState.HALF_OPEN:
            bucket.half_open_calls += 1

        t0 = time.time()
        try:
            result = await operation()
            latency_ms = (time.time() - t0) * 1000.0
            if is_conflict(result):
                # Refused before SolidWorks did anything: says nothing about its
                # health, and must not block the call after activate_document.
                if bucket.state == CircuitState.HALF_OPEN:
                    bucket.half_open_calls -= 1
            elif result.is_success or not error_results_are_failures:
                self._record_success(bucket)
            else:
                self._record_failure(bucket)
            self._soc_log(operation_name, input_dict, result, latency_ms)
            return result
        except Exception as e:
            latency_ms = (time.time() - t0) * 1000.0
            self._record_failure(bucket)
            err_result: AdapterResult[T] = AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Circuit breaker caught exception in {operation_name}: {e}",
                metadata={"circuit_state": bucket.state.value},
            )
            self._soc_log(operation_name, input_dict, err_result, latency_ms)
            return err_result

    def _soc_log(
        self,
        tool_name: str,
        input_dict: dict[str, Any] | None,
        result: AdapterResult[Any],
        latency_ms: float,
    ) -> None:
        """Write a ToolCallRecord if soc_session_id is set."""
        if not self.soc_session_id or input_dict is None:
            return
        try:
            from solidworks_mcp.agents.history_db import insert_tool_call_record

            output_data: dict[str, Any] = {}
            if result.data is not None:
                output_data = {"data": result.data}

            insert_tool_call_record(
                session_id=self.soc_session_id,
                tool_name=tool_name,
                input_json=json.dumps(input_dict, default=str),
                output_json=json.dumps(output_data, default=str),
                success=result.is_success,
                latency_ms=latency_ms,
                db_path=self.soc_db_path,
            )
        except Exception as exc:
            logger.debug(
                f"[soc_log] failed to write ToolCallRecord for {tool_name}: {exc}"
            )

    # Adapter interface implementation

    def reset(self, operation: str | None = None) -> list[str]:
        """Close the breaker for one operation, or for all of them.

        Args:
            operation: The operation to reset; ``None`` resets every one.

        Returns:
            list[str]: The operations that were open or half-open.
        """
        if operation is None:
            buckets = dict(self._buckets)
        else:
            buckets = (
                {operation: self._buckets[operation]}
                if operation in self._buckets
                else {}
            )
        was_open = [
            name
            for name, bucket in buckets.items()
            if bucket.state != CircuitState.CLOSED
        ]
        for bucket in buckets.values():
            bucket.state = CircuitState.CLOSED
            bucket.failure_count = 0
            bucket.half_open_calls = 0
        if operation is None:
            self.state = CircuitState.CLOSED
            self.failure_count = 0
            self.half_open_calls = 0
        return sorted(was_open)

    async def reset_circuit_breakers(
        self, operation: str | None = None
    ) -> AdapterResult[dict[str, list[str]]]:
        """Reset breakers through the adapter interface (see :meth:`reset`).

        Args:
            operation: The operation to reset; ``None`` resets every one.

        Returns:
            AdapterResult[dict[str, list[str]]]: ``reset``, the operations that were open.
        """
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"reset": self.reset(operation)}
        )

    async def connect(self) -> None:
        """Connect through circuit breaker.

        Returns:
            None: None.

        Raises:
            Exception: If the operation cannot be completed.
        """
        if not self._should_allow_request():
            raise Exception(f"Circuit breaker is {self.state.value}")

        try:
            await self.adapter.connect()
            self._record_success()
        except Exception:
            self._record_failure()
            raise

    async def disconnect(self) -> None:
        """Disconnect - always allowed.

        Returns:
            None: None.
        """
        await self.adapter.disconnect()

    def is_connected(self) -> bool:
        """Check connection status.

        Returns:
            bool: True if connected, otherwise False.
        """
        return self.adapter.is_connected()

    async def health_check(self) -> AdapterHealth:
        """Get health check with circuit breaker status.

        ``circuit_breaker`` reports the legacy/default bucket (used by
        ``connect()``), which is what "connection health" means here.
        ``circuit_breaker_operations`` reports every per-tool bucket, so a
        tripped tool-specific breaker is visible even while the connection
        itself is healthy.

        Returns:
            AdapterHealth: The result produced by the operation.
        """
        base_health = await self.adapter.health_check()
        if base_health.metrics is None:
            base_health.metrics = {}
        base_health.metrics["circuit_breaker"] = {
            "state": self.state.value,
            "failure_count": self.failure_count,
            "last_failure_time": self.last_failure_time,
            "half_open_calls": self.half_open_calls,
        }
        base_health.metrics["circuit_breaker_operations"] = {
            name: {
                "state": bucket.state.value,
                "failure_count": bucket.failure_count,
                "last_failure_time": bucket.last_failure_time,
                "half_open_calls": bucket.half_open_calls,
            }
            for name, bucket in self._buckets.items()
        }

        # Consider circuit as unhealthy if the connection breaker or any
        # per-operation breaker is open.
        open_operations = [
            name
            for name, bucket in self._buckets.items()
            if bucket.state == CircuitState.OPEN
        ]
        if self.state == CircuitState.OPEN:
            base_health.healthy = False
            base_health.connection_status = "circuit_breaker_open"
        elif open_operations:
            base_health.healthy = False
            base_health.connection_status = (
                f"circuit_breaker_open_for: {', '.join(sorted(open_operations))}"
            )

        return base_health

    # Model operations

    async def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Open model through circuit breaker.

        Args:
            file_path (str): Path to the target file.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "open_model",
            lambda: self.adapter.open_model(file_path),
            input_dict={"file_path": file_path},
        )

    async def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Close model through circuit breaker.

        Args:
            save (bool): The save value. Defaults to False.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "close_model",
            lambda: self.adapter.close_model(save),
            input_dict={"save": save},
        )

    async def save_file(self, file_path: str | None = None) -> AdapterResult[None]:
        """Save model through circuit breaker.

        Args:
            file_path (str | None): Path to the target file. Defaults to None.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "save_file",
            lambda: self.adapter.save_file(file_path),
            input_dict={"file_path": file_path},
        )

    async def execute_macro(
        self, params: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Provide execute macro support for the circuit breaker adapter.

        Args:
            params (dict[str, Any]): The params value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "execute_macro",
            lambda: self.adapter.execute_macro(params),  # type: ignore[attr-defined]
            input_dict=params,
        )

    async def create_part(
        self,
        name: str | None = None,
        units: str | None = None,
        template: str | None = None,
    ) -> AdapterResult[SolidWorksModel]:
        """Create part through circuit breaker.

        Args:
            name (str | None): The name value. Defaults to None.
            units (str | None): The units value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """

        async def _op() -> AdapterResult[SolidWorksModel]:
            """Build internal op.

            Returns:
                AdapterResult[SolidWorksModel]: The result produced by the operation.
            """
            if template is not None:
                # No zero-arg retry: dropping the template would silently
                # build the document from a different one.
                return await self.adapter.create_part(name, units, template)
            if name is None and units is None:
                return await self.adapter.create_part()
            return await self._invoke_with_optional_args(
                self.adapter.create_part,
                name,
                units,
            )

        return await self._execute_with_circuit_breaker(
            "create_part",
            _op,
            input_dict={"name": name, "units": units, "template": template},
        )

    async def call(self, operation: Callable[[], object | Awaitable[object]]) -> object:
        """Legacy call API used by tests.

        Args:
            operation (Callable[[], object | Awaitable[object]]): Callable object executed by
                                                                  the helper.

        Returns:
            object: The result produced by the operation.

        Raises:
            RuntimeError: If the operation cannot be completed.
            Exception: Circuit breaker is open.
        """
        if not self._should_allow_request():
            raise Exception("Circuit breaker is open")
        try:
            result = operation()
            if asyncio.iscoroutine(result):
                result = await result
            self._record_success()
            return result
        except Exception as exc:
            self._record_failure()
            raise RuntimeError(str(exc)) from exc

    async def create_assembly(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create assembly through circuit breaker.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """

        async def _op() -> AdapterResult[SolidWorksModel]:
            """Build internal op.

            Returns:
                AdapterResult[SolidWorksModel]: The result produced by the operation.
            """
            if template is not None:
                return await self.adapter.create_assembly(name, template)
            if name is None:
                return await self.adapter.create_assembly()
            return await self._invoke_with_optional_args(
                self.adapter.create_assembly,
                name,
            )

        return await self._execute_with_circuit_breaker(
            "create_assembly", _op, input_dict={"name": name, "template": template}
        )

    async def create_drawing(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create drawing through circuit breaker.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_drawing",
            lambda: self.adapter.create_drawing(name, template),
            input_dict={"name": name, "template": template},
        )

    # Feature operations

    async def create_extrusion(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create extrusion through circuit breaker.

        Args:
            params (ExtrusionParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_extrusion",
            lambda: self.adapter.create_extrusion(params),
            input_dict=_to_input_dict(params),
        )

    async def create_cut_extrude(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create cut-extrude through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_cut_extrude",
            lambda: self.adapter.create_cut_extrude(params),
            input_dict=_to_input_dict(params),
        )

    async def add_fillet(
        self, radius: float, edge_names: list[str]
    ) -> AdapterResult[SolidWorksFeature]:
        """Add fillet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_fillet",
            lambda: self.adapter.add_fillet(radius, edge_names),
            input_dict={"radius": radius, "edge_names": edge_names},
        )

    async def add_chamfer(
        self,
        distance: float,
        edge_names: list[str],
        angle: float = 45.0,
        flip: bool = False,
    ) -> AdapterResult[SolidWorksFeature]:
        """Add chamfer through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_chamfer",
            lambda: self.adapter.add_chamfer(distance, edge_names, angle, flip),
            input_dict={
                "distance": distance,
                "edge_names": edge_names,
                "angle": angle,
                "flip": flip,
            },
        )

    async def get_selected_entities(self) -> AdapterResult[list[dict[str, Any]]]:
        """Report the current UI selection through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_selected_entities",
            lambda: self.adapter.get_selected_entities(),
            input_dict={},
        )

    async def select_feature(
        self, feature_name: str, append: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Select a named feature through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "select_feature",
            lambda: self.adapter.select_feature(feature_name, append),
            input_dict={"feature_name": feature_name, "append": append},
            error_results_are_failures=False,
        )

    async def select_face_edges(
        self,
        point: list[float] | None = None,
        side: str | None = None,
        plane: str | None = None,
        edge_type: str = "all",
        append: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Multi-select a face's edges through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "select_face_edges",
            lambda: self.adapter.select_face_edges(
                point, side, plane, edge_type, append
            ),
            input_dict={
                "point": point,
                "side": side,
                "plane": plane,
                "edge_type": edge_type,
                "append": append,
            },
            error_results_are_failures=False,
        )

    async def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = 200,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Describe the active part's faces through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_faces",
            lambda: self.adapter.list_faces(
                surface_type, min_area_mm2, limit, component
            ),
            input_dict={
                "surface_type": surface_type,
                "min_area_mm2": min_area_mm2,
                "limit": limit,
                "component": component,
            },
            error_results_are_failures=False,
        )

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict[str, Any]]:
        """Resolve a list_faces face_id through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "resolve_face_id",
            lambda: self.adapter.resolve_face_id(face_id),
            input_dict={"face_id": face_id},
            error_results_are_failures=False,
        )

    # Simulation: setup errors (no fixture, unknown study, bad face) are the
    # caller's to fix, so an ERROR result does not trip the breaker.

    async def create_study(
        self,
        name: str,
        study_type: str = "static",
        adaptive: str = "none",
        modes: int | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a simulation study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_study",
            lambda: self.adapter.create_study(name, study_type, adaptive, modes),
            input_dict={
                "name": name,
                "study_type": study_type,
                "adaptive": adaptive,
                "modes": modes,
            },
            error_results_are_failures=False,
        )

    async def set_study_material(
        self,
        material_name: str,
        database: str | None = None,
        study: str | None = None,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a study's material through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_study_material",
            lambda: self.adapter.set_study_material(
                material_name, database, study, component
            ),
            input_dict={
                "material_name": material_name,
                "database": database,
                "study": study,
                "component": component,
            },
            error_results_are_failures=False,
        )

    async def add_fixture(
        self,
        faces: list[Any],
        fixture_type: str = "fixed",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation fixture through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_fixture",
            lambda: self.adapter.add_fixture(faces, fixture_type, study),
            input_dict={"faces": faces, "fixture_type": fixture_type, "study": study},
            error_results_are_failures=False,
        )

    async def add_contact_set(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        contact_type: str = "no_penetration",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation contact set through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_contact_set",
            lambda: self.adapter.add_contact_set(faces_a, faces_b, contact_type, study),
            input_dict={
                "faces_a": faces_a,
                "faces_b": faces_b,
                "contact_type": contact_type,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_bolt_connector(
        self,
        head_edge: Any,
        nut_edge: Any,
        shank_diameter_mm: float,
        head_diameter_mm: float | None = None,
        preload_n: float = 1.0,
        material: str = "Alloy Steel",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation bolt connector through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_bolt_connector",
            lambda: self.adapter.add_bolt_connector(
                head_edge,
                nut_edge,
                shank_diameter_mm,
                head_diameter_mm,
                preload_n,
                material,
                study,
            ),
            input_dict={
                "head_edge": head_edge,
                "nut_edge": nut_edge,
                "shank_diameter_mm": shank_diameter_mm,
                "head_diameter_mm": head_diameter_mm,
                "preload_n": preload_n,
                "material": material,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_pin_connector(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        keyed: bool = False,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation pin connector through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_pin_connector",
            lambda: self.adapter.add_pin_connector(faces_a, faces_b, keyed, study),
            input_dict={
                "faces_a": faces_a,
                "faces_b": faces_b,
                "keyed": keyed,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_load(
        self,
        faces: list[Any] | None,
        load_type: str,
        value: float,
        direction: str = "normal",
        reverse: bool = False,
        study: str | None = None,
        beams: Any = None,
        per_length: bool = False,
        axis: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation load through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_load",
            lambda: self.adapter.add_load(
                faces,
                load_type,
                value,
                direction,
                reverse,
                study,
                beams,
                per_length,
                axis,
            ),
            input_dict={
                "faces": faces,
                "load_type": load_type,
                "value": value,
                "direction": direction,
                "reverse": reverse,
                "study": study,
                "beams": beams,
                "per_length": per_length,
                "axis": axis,
            },
            error_results_are_failures=False,
        )

    async def add_thermal_load(
        self,
        faces: list[Any],
        load_type: str,
        value: float,
        ambient_c: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_thermal_load through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_thermal_load",
            lambda: self.adapter.add_thermal_load(
                faces, load_type, value, ambient_c, study
            ),
            input_dict={"load_type": load_type, "value": value, "study": study},
            error_results_are_failures=False,
        )

    async def set_thermal_transient(
        self,
        total_time_s: float,
        time_step_s: float,
        initial_temperature_c: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_thermal_transient through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_thermal_transient",
            lambda: self.adapter.set_thermal_transient(
                total_time_s, time_step_s, initial_temperature_c, study
            ),
            input_dict={
                "total_time_s": total_time_s,
                "time_step_s": time_step_s,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_fatigue_event(
        self,
        static_study: str,
        cycles: int,
        loading: str = "fully_reversed",
        loading_ratio: float | None = None,
        scale: float = 1.0,
        strength_reduction_factor: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_fatigue_event through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_fatigue_event",
            lambda: self.adapter.add_fatigue_event(
                static_study,
                cycles,
                loading,
                loading_ratio,
                scale,
                strength_reduction_factor,
                study,
            ),
            input_dict={
                "static_study": static_study,
                "cycles": cycles,
                "loading": loading,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def create_route(
        self,
        connector_path: str,
        points_mm: list[list[float]],
        configuration: str = "",
        relative_to_stub: bool = True,
        end_component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a harness in a saved assembly and return its measured length in mm."""
        return await self._execute_with_circuit_breaker(
            "create_route",
            lambda: self.adapter.create_route(
                connector_path,
                points_mm,
                configuration,
                relative_to_stub,
                end_component,
            ),
        )

    async def list_routes(self) -> AdapterResult[dict[str, Any]]:
        """Read top-level electrical routes, their segments and wires."""
        return await self._execute_with_circuit_breaker(
            "list_routes", lambda: self.adapter.list_routes()
        )

    async def create_motion_study(
        self, name: str, duration_s: float, gravity: str | None = "-y"
    ) -> AdapterResult[dict[str, Any]]:
        """create_motion_study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_motion_study",
            lambda: self.adapter.create_motion_study(name, duration_s, gravity),
            input_dict={"name": name, "duration_s": duration_s, "gravity": gravity},
            error_results_are_failures=False,
        )

    async def add_motion_motor(
        self,
        component_name: str,
        face_point_mm: list[float],
        speed_rpm: float | None = None,
        study: str | None = None,
        profile: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_motor through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_motion_motor",
            lambda: self.adapter.add_motion_motor(
                component_name, face_point_mm, speed_rpm, study, profile
            ),
            input_dict={
                "component": component_name,
                "speed_rpm": speed_rpm,
                "study": study,
                "profile": profile,
            },
            error_results_are_failures=False,
        )

    async def add_motion_spring(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        stiffness_n_mm: float,
        free_length_mm: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_spring through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_motion_spring",
            lambda: self.adapter.add_motion_spring(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                stiffness_n_mm,
                free_length_mm,
                study,
            ),
            input_dict={
                "component_a": component_a,
                "component_b": component_b,
                "stiffness_n_mm": stiffness_n_mm,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_motion_force(
        self,
        component_name: str,
        face_point_mm: list[float],
        force_n: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_force through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_motion_force",
            lambda: self.adapter.add_motion_force(
                component_name, face_point_mm, force_n, study
            ),
            input_dict={
                "component": component_name,
                "force_n": force_n,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_motion_torque(
        self,
        component_name: str,
        face_point_mm: list[float],
        torque_n_m: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_torque through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_motion_torque",
            lambda: self.adapter.add_motion_torque(
                component_name, face_point_mm, torque_n_m, study
            ),
            input_dict={
                "component": component_name,
                "torque_n_m": torque_n_m,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_motion_damper(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        damping_n_s_mm: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_damper through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_motion_damper",
            lambda: self.adapter.add_motion_damper(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                damping_n_s_mm,
                study,
            ),
            input_dict={
                "component_a": component_a,
                "component_b": component_b,
                "damping_n_s_mm": damping_n_s_mm,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def run_motion_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """run_motion_study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "run_motion_study",
            lambda: self.adapter.run_motion_study(study),
            input_dict={"study": study},
            error_results_are_failures=False,
        )

    async def get_motion_results(
        self,
        components: list[str],
        study: str | None = None,
        max_samples: int = 50,
    ) -> AdapterResult[dict[str, Any]]:
        """get_motion_results through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_motion_results",
            lambda: self.adapter.get_motion_results(components, study, max_samples),
            input_dict={"components": components, "study": study},
            error_results_are_failures=False,
        )

    async def trace_motion_point(
        self,
        component_name: str,
        point_mm: list[float] | None = None,
        study: str | None = None,
        samples: int | None = None,
        reference_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """trace_motion_point through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "trace_motion_point",
            lambda: self.adapter.trace_motion_point(
                component_name, point_mm, study, samples, reference_mm
            ),
            input_dict={"component": component_name, "study": study},
            error_results_are_failures=False,
        )

    async def create_flow_project(
        self,
        name: str,
        template: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_flow_project through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_flow_project",
            lambda: self.adapter.create_flow_project(name, template),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def add_flow_boundary(
        self,
        faces: list[Any],
        condition: str,
        value: float,
        project: str | None = None,
        temperature_k: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_boundary through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_flow_boundary",
            lambda: self.adapter.add_flow_boundary(
                faces, condition, value, project, temperature_k
            ),
            input_dict={"condition": condition, "value": value, "project": project},
            error_results_are_failures=False,
        )

    async def add_flow_goal(
        self,
        faces: list[Any],
        parameter: str,
        calculate: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_goal through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_flow_goal",
            lambda: self.adapter.add_flow_goal(faces, parameter, calculate, project),
            input_dict={
                "parameter": parameter,
                "calculate": calculate,
                "project": project,
            },
            error_results_are_failures=False,
        )

    async def run_flow_project(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """run_flow_project through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "run_flow_project",
            lambda: self.adapter.run_flow_project(project),
            input_dict={"project": project},
            error_results_are_failures=False,
        )

    async def get_flow_results(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """get_flow_results through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_flow_results",
            lambda: self.adapter.get_flow_results(project),
            input_dict={"project": project},
            error_results_are_failures=False,
        )

    async def get_flow_field(
        self,
        quantities: list[str] | None = None,
        points_mm: list[list[float]] | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """get_flow_field through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_flow_field",
            lambda: self.adapter.get_flow_field(quantities, points_mm, project),
            input_dict={"quantities": quantities, "project": project},
            error_results_are_failures=False,
        )

    async def set_flow_heat_transfer(
        self,
        conduction: bool,
        solid_material: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_heat_transfer through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_flow_heat_transfer",
            lambda: self.adapter.set_flow_heat_transfer(
                conduction, solid_material, project
            ),
            input_dict={"conduction": conduction, "solid_material": solid_material},
            error_results_are_failures=False,
        )

    async def add_flow_heat_source(
        self,
        faces: list[Any],
        kind: str,
        value: float,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_heat_source through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_flow_heat_source",
            lambda: self.adapter.add_flow_heat_source(faces, kind, value, project),
            input_dict={"kind": kind, "value": value, "project": project},
            error_results_are_failures=False,
        )

    async def set_flow_ambient(
        self,
        velocity_mps: list[float] | None = None,
        pressure_pa: float | None = None,
        temperature_k: float | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_ambient through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_flow_ambient",
            lambda: self.adapter.set_flow_ambient(
                velocity_mps, pressure_pa, temperature_k, project
            ),
            input_dict={"velocity_mps": velocity_mps, "project": project},
            error_results_are_failures=False,
        )

    async def set_flow_mesh(
        self, level: int, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_mesh through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_flow_mesh",
            lambda: self.adapter.set_flow_mesh(level, project),
            input_dict={"level": level, "project": project},
            error_results_are_failures=False,
        )

    async def export_flow_plot(
        self,
        quantity: str,
        plane: str,
        offset_mm: float,
        bounds_mm: list[float],
        output_path: str,
        pixels: int | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """export_flow_plot through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "export_flow_plot",
            lambda: self.adapter.export_flow_plot(
                quantity, plane, offset_mm, bounds_mm, output_path, pixels, project
            ),
            input_dict={"quantity": quantity, "plane": plane, "project": project},
            error_results_are_failures=False,
        )

    async def add_flow_lids(
        self, face_points_mm: list[list[float]], thickness_mm: float = 3.0
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_lids through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_flow_lids",
            lambda: self.adapter.add_flow_lids(face_points_mm, thickness_mm),
            input_dict={"face_points_mm": face_points_mm, "thickness_mm": thickness_mm},
            error_results_are_failures=False,
        )

    async def add_remote_load(
        self,
        faces: list[Any],
        force_n: list[float],
        location_mm: list[float],
        connection: str,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation remote load through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_remote_load",
            lambda: self.adapter.add_remote_load(
                faces, force_n, location_mm, connection, study
            ),
            input_dict={
                "faces": faces,
                "force_n": force_n,
                "location_mm": location_mm,
                "connection": connection,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def mesh_study(
        self,
        quality: str = "high",
        element_size_mm: float | None = None,
        study: str | None = None,
        mesher: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mesh a simulation study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "mesh_study",
            lambda: self.adapter.mesh_study(quality, element_size_mm, study, mesher),
            input_dict={
                "quality": quality,
                "element_size_mm": element_size_mm,
                "study": study,
                "mesher": mesher,
            },
            error_results_are_failures=False,
        )

    async def run_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Run a simulation study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "run_study",
            lambda: self.adapter.run_study(study),
            input_dict={"study": study},
            error_results_are_failures=False,
        )

    async def get_study_results(
        self, study: str | None = None, reactions: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Read a simulation study's results through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_study_results",
            lambda: self.adapter.get_study_results(study, reactions),
            input_dict={"study": study, "reactions": reactions},
            error_results_are_failures=False,
        )

    async def set_study_beams(
        self,
        bodies: Any = "all",
        element: str = "beam",
        torsional_constant_mm4: float | None = None,
        shear_factor_y: float | None = None,
        shear_factor_z: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a study's beam treatment through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_study_beams",
            lambda: self.adapter.set_study_beams(
                bodies,
                element,
                torsional_constant_mm4,
                shear_factor_y,
                shear_factor_z,
                study,
            ),
            input_dict={
                "bodies": bodies,
                "element": element,
                "torsional_constant_mm4": torsional_constant_mm4,
                "shear_factor_y": shear_factor_y,
                "shear_factor_z": shear_factor_z,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def add_gravity(
        self,
        direction: str = "Top Plane",
        reverse: bool = False,
        acceleration_m_s2: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add gravity to a study through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_gravity",
            lambda: self.adapter.add_gravity(
                direction, reverse, acceleration_m_s2, study
            ),
            input_dict={
                "direction": direction,
                "reverse": reverse,
                "acceleration_m_s2": acceleration_m_s2,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def list_studies(self) -> AdapterResult[dict[str, Any]]:
        """List simulation studies through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_studies",
            lambda: self.adapter.list_studies(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def list_study_setup(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """List a study's items through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_study_setup",
            lambda: self.adapter.list_study_setup(study),
            input_dict={"study": study},
            error_results_are_failures=False,
        )

    async def add_mesh_control(
        self,
        faces: list[Any] | None = None,
        edges: list[Any] | None = None,
        element_size_mm: float = 0.0,
        ratio: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a mesh control through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_mesh_control",
            lambda: self.adapter.add_mesh_control(
                faces, edges, element_size_mm, ratio, study
            ),
            input_dict={
                "faces": faces,
                "edges": edges,
                "element_size_mm": element_size_mm,
                "ratio": ratio,
                "study": study,
            },
            error_results_are_failures=False,
        )

    async def scale_body(
        self, factor: Any, about: str = "origin"
    ) -> AdapterResult[dict[str, Any]]:
        """scale_body through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "scale_body",
            lambda: self.adapter.scale_body(factor, about),
            input_dict={"factor": factor, "about": about},
            error_results_are_failures=False,
        )

    async def combine_bodies(
        self,
        operation: str,
        bodies: list[Any],
        main_body: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """combine_bodies through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "combine_bodies",
            lambda: self.adapter.combine_bodies(operation, bodies, main_body),
            input_dict={
                "operation": operation,
                "bodies": bodies,
                "main_body": main_body,
            },
            error_results_are_failures=False,
        )

    async def split_body(self, plane: str) -> AdapterResult[dict[str, Any]]:
        """split_body through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "split_body",
            lambda: self.adapter.split_body(plane),
            input_dict={"plane": plane},
            error_results_are_failures=False,
        )

    async def add_configuration(
        self,
        name: str,
        copy_from: str | None = None,
        description: str | None = None,
        activate: bool = True,
        derived: bool = False,
        comment: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_configuration through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_configuration",
            lambda: self.adapter.add_configuration(
                name, copy_from, description, activate, derived, comment
            ),
            input_dict={
                "name": name,
                "copy_from": copy_from,
                "description": description,
                "activate": activate,
                "derived": derived,
                "comment": comment,
            },
            error_results_are_failures=False,
        )

    async def activate_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """activate_configuration through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "activate_configuration",
            lambda: self.adapter.activate_configuration(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def delete_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_configuration through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_configuration",
            lambda: self.adapter.delete_configuration(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def get_dimension_in_configuration(
        self, name: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """get_dimension_in_configuration through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_dimension_in_configuration",
            lambda: self.adapter.get_dimension_in_configuration(name, configuration),
            input_dict={"name": name, "configuration": configuration},
            error_results_are_failures=False,
        )

    async def set_dimension_in_configurations(
        self, name: str, value: float, configurations: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_dimension_in_configurations through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_dimension_in_configurations",
            lambda: self.adapter.set_dimension_in_configurations(
                name, value, configurations
            ),
            input_dict={
                "name": name,
                "value": value,
                "configurations": configurations,
            },
            error_results_are_failures=False,
        )

    async def list_equations(self) -> AdapterResult[dict[str, Any]]:
        """list_equations through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_equations",
            lambda: self.adapter.list_equations(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def add_equation(self, equation: str) -> AdapterResult[dict[str, Any]]:
        """add_equation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_equation",
            lambda: self.adapter.add_equation(equation),
            input_dict={"equation": equation},
            error_results_are_failures=False,
        )

    async def edit_equation(
        self, equation: str, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """edit_equation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_equation",
            lambda: self.adapter.edit_equation(equation, index, name),
            input_dict={"equation": equation, "index": index, "name": name},
            error_results_are_failures=False,
        )

    async def delete_equation(
        self, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_equation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_equation",
            lambda: self.adapter.delete_equation(index, name),
            input_dict={"index": index, "name": name},
            error_results_are_failures=False,
        )

    async def link_equation_file(
        self, file_path: str | None = None, link: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """link_equation_file through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "link_equation_file",
            lambda: self.adapter.link_equation_file(file_path, link),
            input_dict={"file_path": file_path, "link": link},
            error_results_are_failures=False,
        )

    async def create_section_view(
        self,
        view: str,
        through_mm: list[float],
        direction: str = "vertical",
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_section_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_section_view",
            lambda: self.adapter.create_section_view(
                view, through_mm, direction, label, flip, position_mm
            ),
            input_dict={
                "view": view,
                "through_mm": through_mm,
                "direction": direction,
                "label": label,
                "flip": flip,
                "position_mm": position_mm,
            },
            error_results_are_failures=False,
        )

    async def create_break_view(
        self,
        view: str,
        from_mm: list[float],
        to_mm: list[float],
        direction: str = "vertical",
        style: str = "zigzag",
    ) -> AdapterResult[dict[str, Any]]:
        """create_break_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_break_view",
            lambda: self.adapter.create_break_view(
                view, from_mm, to_mm, direction, style
            ),
            input_dict={"view": view, "direction": direction},
            error_results_are_failures=False,
        )

    async def crop_view(
        self, view: str, center_mm: list[float], radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """crop_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "crop_view",
            lambda: self.adapter.crop_view(view, center_mm, radius_mm),
            input_dict={"view": view, "radius_mm": radius_mm},
            error_results_are_failures=False,
        )

    async def add_centerlines(self, view: str) -> AdapterResult[dict[str, Any]]:
        """add_centerlines through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_centerlines",
            lambda: self.adapter.add_centerlines(view),
            input_dict={"view": view},
            error_results_are_failures=False,
        )

    async def add_weld_symbol(
        self,
        view: str,
        edge_point_mm: list[float],
        symbol: str,
        size: Any = None,
        length: Any = None,
        side: str = "arrow",
        field_weld: bool = False,
        all_around: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_weld_symbol through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_weld_symbol",
            lambda: self.adapter.add_weld_symbol(
                view,
                edge_point_mm,
                symbol,
                size,
                length,
                side,
                field_weld,
                all_around,
            ),
            input_dict={"view": view, "symbol": symbol, "side": side},
            error_results_are_failures=False,
        )

    async def add_datum_target(
        self, view: str, point_mm: list[float], label: str
    ) -> AdapterResult[dict[str, Any]]:
        """add_datum_target through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_datum_target",
            lambda: self.adapter.add_datum_target(view, point_mm, label),
            input_dict={"view": view, "label": label},
            error_results_are_failures=False,
        )

    async def add_drawing_layer(
        self,
        name: str,
        description: str | None = None,
        color: list[int] | None = None,
        visible: bool = True,
        current: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_drawing_layer through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_drawing_layer",
            lambda: self.adapter.add_drawing_layer(
                name, description, color, visible, current
            ),
            input_dict={"name": name, "visible": visible, "current": current},
            error_results_are_failures=False,
        )

    async def list_drawing_layers(self) -> AdapterResult[dict[str, Any]]:
        """list_drawing_layers through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_drawing_layers",
            lambda: self.adapter.list_drawing_layers(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def create_detail_view(
        self,
        view: str,
        center_mm: list[float],
        radius_mm: float,
        scale: Any = None,
        label: str | None = None,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_detail_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_detail_view",
            lambda: self.adapter.create_detail_view(
                view, center_mm, radius_mm, scale, label, position_mm
            ),
            input_dict={
                "view": view,
                "center_mm": center_mm,
                "radius_mm": radius_mm,
                "scale": scale,
                "label": label,
                "position_mm": position_mm,
            },
            error_results_are_failures=False,
        )

    async def create_auxiliary_view(
        self,
        view: str,
        edge_point_mm: list[float],
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_auxiliary_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_auxiliary_view",
            lambda: self.adapter.create_auxiliary_view(
                view, edge_point_mm, label, flip, position_mm
            ),
            input_dict={
                "view": view,
                "edge_point_mm": edge_point_mm,
                "label": label,
                "flip": flip,
                "position_mm": position_mm,
            },
            error_results_are_failures=False,
        )

    async def add_balloons(
        self, view: str, layout: str = "square", ignore_multiple: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """add_balloons through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_balloons",
            lambda: self.adapter.add_balloons(view, layout, ignore_multiple),
            input_dict={
                "view": view,
                "layout": layout,
                "ignore_multiple": ignore_multiple,
            },
            error_results_are_failures=False,
        )

    async def create_projected_view(
        self, view: str, side: str, position_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """create_projected_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_projected_view",
            lambda: self.adapter.create_projected_view(view, side, position_mm),
            input_dict={"view": view, "side": side, "position_mm": position_mm},
            error_results_are_failures=False,
        )

    async def analyze_drawing_views(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_views through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "analyze_drawing_views",
            lambda: self.adapter.analyze_drawing_views(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def add_dimension(
        self,
        view: str,
        kind: str,
        points_mm: list[list[float]],
        offset_mm: float = 10.0,
        arc_condition: str | list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_dimension through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_dimension",
            lambda: self.adapter.add_dimension(
                view, kind, points_mm, offset_mm, arc_condition
            ),
            input_dict={
                "view": view,
                "kind": kind,
                "points_mm": points_mm,
                "offset_mm": offset_mm,
                "arc_condition": arc_condition,
            },
            error_results_are_failures=False,
        )

    async def auto_dimension_view(
        self, view: str, scheme: str = "baseline"
    ) -> AdapterResult[dict[str, Any]]:
        """auto_dimension_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "auto_dimension_view",
            lambda: self.adapter.auto_dimension_view(view, scheme),
            input_dict={"view": view, "scheme": scheme},
            error_results_are_failures=False,
        )

    async def add_hole_callout(
        self, view: str, point_mm: list[float], offset_mm: float = 10.0
    ) -> AdapterResult[dict[str, Any]]:
        """add_hole_callout through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_hole_callout",
            lambda: self.adapter.add_hole_callout(view, point_mm, offset_mm),
            input_dict={"view": view, "point_mm": point_mm, "offset_mm": offset_mm},
            error_results_are_failures=False,
        )

    async def analyze_drawing_dimensions(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_dimensions through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "analyze_drawing_dimensions",
            lambda: self.adapter.analyze_drawing_dimensions(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def update_sheet_format(
        self,
        paper_size: str | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        scale: Any = None,
        projection: str | None = None,
        format_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """update_sheet_format through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "update_sheet_format",
            lambda: self.adapter.update_sheet_format(
                paper_size, width_mm, height_mm, scale, projection, format_file
            ),
            input_dict={
                "paper_size": paper_size,
                "width_mm": width_mm,
                "height_mm": height_mm,
                "scale": scale,
                "projection": projection,
                "format_file": format_file,
            },
            error_results_are_failures=False,
        )

    async def list_sheets(self) -> AdapterResult[dict[str, Any]]:
        """list_sheets through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_sheets",
            lambda: self.adapter.list_sheets(),
            error_results_are_failures=False,
        )

    async def add_sheet(
        self,
        name: str | None = None,
        paper_size: str | None = None,
        scale: Any = None,
        projection: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_sheet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_sheet",
            lambda: self.adapter.add_sheet(name, paper_size, scale, projection),
            input_dict={
                "name": name,
                "paper_size": paper_size,
                "scale": scale,
                "projection": projection,
            },
            error_results_are_failures=False,
        )

    async def activate_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """activate_sheet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "activate_sheet",
            lambda: self.adapter.activate_sheet(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def rename_sheet(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """rename_sheet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "rename_sheet",
            lambda: self.adapter.rename_sheet(name, new_name),
            input_dict={"name": name, "new_name": new_name},
            error_results_are_failures=False,
        )

    async def reorder_sheets(self, order: list[str]) -> AdapterResult[dict[str, Any]]:
        """reorder_sheets through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "reorder_sheets",
            lambda: self.adapter.reorder_sheets(order),
            input_dict={"order": order},
            error_results_are_failures=False,
        )

    async def add_general_table(
        self, rows: list[list[Any]], position_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """add_general_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_general_table",
            lambda: self.adapter.add_general_table(rows, position_mm),
            input_dict={"position_mm": position_mm},
            error_results_are_failures=False,
        )

    async def delete_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_sheet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_sheet",
            lambda: self.adapter.delete_sheet(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def add_surface_finish(
        self,
        view: str,
        edge_point_mm: list[float],
        roughness: float,
        roughness_min: float | None = None,
        machining: str = "required",
        method: str | None = None,
        allowance: str | None = None,
        sampling_length: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_surface_finish through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_surface_finish",
            lambda: self.adapter.add_surface_finish(
                view,
                edge_point_mm,
                roughness,
                roughness_min,
                machining,
                method,
                allowance,
                sampling_length,
            ),
            input_dict={
                "view": view,
                "edge_point_mm": edge_point_mm,
                "roughness": roughness,
                "machining": machining,
            },
            error_results_are_failures=False,
        )

    async def move_drawing_view(
        self, view: str, position_mm: list[float], break_alignment: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """move_drawing_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "move_drawing_view",
            lambda: self.adapter.move_drawing_view(view, position_mm, break_alignment),
            input_dict={"view": view, "position_mm": position_mm},
            error_results_are_failures=False,
        )

    async def align_drawing_view(
        self, view: str, to_view: str | None = None, direction: str = "horizontal"
    ) -> AdapterResult[dict[str, Any]]:
        """align_drawing_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "align_drawing_view",
            lambda: self.adapter.align_drawing_view(view, to_view, direction),
            input_dict={"view": view, "to_view": to_view, "direction": direction},
            error_results_are_failures=False,
        )

    async def set_view_scale(
        self, view: str, scale: Any
    ) -> AdapterResult[dict[str, Any]]:
        """set_view_scale through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_view_scale",
            lambda: self.adapter.set_view_scale(view, scale),
            input_dict={"view": view, "scale": scale},
            error_results_are_failures=False,
        )

    async def edit_drawing_annotation(
        self,
        name: str,
        view: str | None = None,
        text: str | None = None,
        position_mm: list[float] | None = None,
        dimension_text: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_drawing_annotation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_drawing_annotation",
            lambda: self.adapter.edit_drawing_annotation(
                name, view, text, position_mm, dimension_text
            ),
            input_dict={"name": name, "view": view},
            error_results_are_failures=False,
        )

    async def delete_drawing_annotation(
        self, name: str, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_drawing_annotation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_drawing_annotation",
            lambda: self.adapter.delete_drawing_annotation(name, view),
            input_dict={"name": name, "view": view},
            error_results_are_failures=False,
        )

    async def set_drawing_view_exploded(
        self, view: str, exploded: bool
    ) -> AdapterResult[dict[str, Any]]:
        """set_drawing_view_exploded through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_drawing_view_exploded",
            lambda: self.adapter.set_drawing_view_exploded(view, exploded),
            input_dict={"view": view, "exploded": exploded},
            error_results_are_failures=False,
        )

    async def list_revisions(self) -> AdapterResult[dict[str, Any]]:
        """list_revisions through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_revisions",
            lambda: self.adapter.list_revisions(),
            error_results_are_failures=False,
        )

    async def add_revision(
        self,
        description: str,
        revision: str | None = None,
        date: str | None = None,
        approved: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_revision through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_revision",
            lambda: self.adapter.add_revision(description, revision, date, approved),
            input_dict={
                "description": description,
                "revision": revision,
                "date": date,
                "approved": approved,
            },
            error_results_are_failures=False,
        )

    async def update_title_block(
        self, fields: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """update_title_block through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "update_title_block",
            lambda: self.adapter.update_title_block(fields),
            input_dict={"fields": fields},
            error_results_are_failures=False,
        )

    async def analyze_drawing_annotations(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_annotations through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "analyze_drawing_annotations",
            lambda: self.adapter.analyze_drawing_annotations(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def validate_drawing_completeness(self) -> AdapterResult[dict[str, Any]]:
        """validate_drawing_completeness through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "validate_drawing_completeness",
            lambda: self.adapter.validate_drawing_completeness(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def sketch_trim(
        self,
        entity: str,
        point_mm: list[float],
        mode: str = "closest",
        other: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_trim through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_trim",
            lambda: self.adapter.sketch_trim(entity, point_mm, mode, other),
            input_dict={
                "entity": entity,
                "point_mm": point_mm,
                "mode": mode,
                "other": other,
            },
            error_results_are_failures=False,
        )

    async def sketch_extend(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_extend through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_extend",
            lambda: self.adapter.sketch_extend(entity, point_mm),
            input_dict={"entity": entity, "point_mm": point_mm},
            error_results_are_failures=False,
        )

    async def sketch_fillet(
        self, entity: str, other: str, radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_fillet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_fillet",
            lambda: self.adapter.sketch_fillet(entity, other, radius_mm),
            input_dict={"entity": entity, "other": other, "radius_mm": radius_mm},
            error_results_are_failures=False,
        )

    async def sketch_chamfer(
        self,
        entity: str,
        other: str,
        distance_mm: float,
        angle_deg: float | None = None,
        distance2_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_chamfer through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_chamfer",
            lambda: self.adapter.sketch_chamfer(
                entity, other, distance_mm, angle_deg, distance2_mm
            ),
            input_dict={
                "entity": entity,
                "other": other,
                "distance_mm": distance_mm,
                "angle_deg": angle_deg,
                "distance2_mm": distance2_mm,
            },
            error_results_are_failures=False,
        )

    async def sketch_split(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_split through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_split",
            lambda: self.adapter.sketch_split(entity, point_mm),
            input_dict={"entity": entity, "point_mm": point_mm},
            error_results_are_failures=False,
        )

    async def add_sketch_text(
        self,
        text: str,
        x: float,
        y: float,
        height: float | None = None,
        font: str | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_sketch_text through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_sketch_text",
            lambda: self.adapter.add_sketch_text(
                text, x, y, height, font, bold, italic
            ),
            input_dict={"text": text, "x": x, "y": y, "height": height, "font": font},
            error_results_are_failures=False,
        )

    async def add_arc_3_point(
        self, start_mm: list[float], end_mm: list[float], through_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """add_arc_3_point through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_arc_3_point",
            lambda: self.adapter.add_arc_3_point(start_mm, end_mm, through_mm),
            input_dict={
                "start_mm": start_mm,
                "end_mm": end_mm,
                "through_mm": through_mm,
            },
            error_results_are_failures=False,
        )

    async def sketch_intersection_curve(
        self, face_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_intersection_curve through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_intersection_curve",
            lambda: self.adapter.sketch_intersection_curve(face_points_mm),
            input_dict={"face_points_mm": face_points_mm},
            error_results_are_failures=False,
        )

    async def sketch_convert_entities(
        self,
        face_point_mm: list[float] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_convert_entities through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_convert_entities",
            lambda: self.adapter.sketch_convert_entities(face_point_mm, edge_points_mm),
            input_dict={
                "face_point_mm": face_point_mm,
                "edge_points_mm": edge_points_mm,
            },
            error_results_are_failures=False,
        )

    async def add_hole(
        self,
        points: list[Any],
        hole_type: str = "simple",
        size: str | None = None,
        diameter_mm: float | None = None,
        end: str | None = None,
        depth_mm: float | None = None,
        thread_depth_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_hole through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_hole",
            lambda: self.adapter.add_hole(
                points, hole_type, size, diameter_mm, end, depth_mm, thread_depth_mm
            ),
            input_dict={
                "points": points,
                "hole_type": hole_type,
                "size": size,
                "diameter_mm": diameter_mm,
                "end": end,
                "depth_mm": depth_mm,
                "thread_depth_mm": thread_depth_mm,
            },
            error_results_are_failures=False,
        )

    async def add_cosmetic_thread(
        self, edge: list[float], size: str, length_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """add_cosmetic_thread through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_cosmetic_thread",
            lambda: self.adapter.add_cosmetic_thread(edge, size, length_mm),
            input_dict={"edge": edge, "size": size, "length_mm": length_mm},
            error_results_are_failures=False,
        )

    async def pattern_linear(
        self,
        features: list[str],
        direction: Any,
        count: int,
        spacing_mm: float,
        reverse: bool = False,
        direction2: Any = None,
        count2: int | None = None,
        spacing2_mm: float | None = None,
        reverse2: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """pattern_linear through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pattern_linear",
            lambda: self.adapter.pattern_linear(
                features,
                direction,
                count,
                spacing_mm,
                reverse,
                direction2,
                count2,
                spacing2_mm,
                reverse2,
            ),
            input_dict={
                "features": features,
                "direction": direction,
                "count": count,
                "spacing_mm": spacing_mm,
                "reverse": reverse,
                "direction2": direction2,
                "count2": count2,
                "spacing2_mm": spacing2_mm,
                "reverse2": reverse2,
            },
            error_results_are_failures=False,
        )

    async def add_shell(
        self,
        faces_to_remove: list[Any] | None,
        thickness_mm: float,
        outward: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_shell through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_shell",
            lambda: self.adapter.add_shell(faces_to_remove, thickness_mm, outward),
            input_dict={
                "faces_to_remove": faces_to_remove,
                "thickness_mm": thickness_mm,
                "outward": outward,
            },
            error_results_are_failures=False,
        )

    async def add_draft(
        self,
        faces: list[Any],
        neutral: Any,
        angle_deg: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_draft through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_draft",
            lambda: self.adapter.add_draft(faces, neutral, angle_deg, reverse),
            input_dict={
                "faces": faces,
                "neutral": neutral,
                "angle_deg": angle_deg,
                "reverse": reverse,
            },
            error_results_are_failures=False,
        )

    async def add_rib(
        self,
        thickness_mm: float,
        both_sides: bool = True,
        direction: str = "parallel",
        reverse_material: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_rib through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_rib",
            lambda: self.adapter.add_rib(
                thickness_mm, both_sides, direction, reverse_material, sketch
            ),
            input_dict={
                "thickness_mm": thickness_mm,
                "both_sides": both_sides,
                "direction": direction,
                "reverse_material": reverse_material,
                "sketch": sketch,
            },
            error_results_are_failures=False,
        )

    async def add_wrap(
        self,
        face: Any,
        kind: str = "emboss",
        thickness_mm: float = 1.0,
        reverse: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_wrap through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_wrap",
            lambda: self.adapter.add_wrap(face, kind, thickness_mm, reverse, sketch),
            input_dict={
                "face": face,
                "kind": kind,
                "thickness_mm": thickness_mm,
                "reverse": reverse,
                "sketch": sketch,
            },
            error_results_are_failures=False,
        )

    async def create_cut_revolve(
        self,
        angle_deg: float = 360.0,
        sketch: str | None = None,
        both_directions: bool = False,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_revolve through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_cut_revolve",
            lambda: self.adapter.create_cut_revolve(
                angle_deg, sketch, both_directions, reverse
            ),
            input_dict={
                "angle_deg": angle_deg,
                "sketch": sketch,
                "both_directions": both_directions,
                "reverse": reverse,
            },
            error_results_are_failures=False,
        )

    async def create_cut_sweep(
        self,
        path: str,
        profile: str | None = None,
        circular_diameter_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_sweep through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_cut_sweep",
            lambda: self.adapter.create_cut_sweep(path, profile, circular_diameter_mm),
            input_dict={
                "path": path,
                "profile": profile,
                "circular_diameter_mm": circular_diameter_mm,
            },
            error_results_are_failures=False,
        )

    async def create_cut_loft(
        self, profiles: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_loft through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_cut_loft",
            lambda: self.adapter.create_cut_loft(profiles),
            input_dict={"profiles": profiles},
            error_results_are_failures=False,
        )

    async def probe_study_results(
        self, points: list[Any], study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Read results at points through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "probe_study_results",
            lambda: self.adapter.probe_study_results(points, study),
            input_dict={"points": points, "study": study},
            error_results_are_failures=False,
        )

    async def remove_study_item(
        self, name: str, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Remove a study item through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "remove_study_item",
            lambda: self.adapter.remove_study_item(name, study),
            input_dict={"name": name, "study": study},
            error_results_are_failures=False,
        )

    async def create_solid_copy(
        self, output_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Re-import the active part as a solid through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_solid_copy",
            lambda: self.adapter.create_solid_copy(output_path),
            input_dict={"output_path": output_path},
            error_results_are_failures=False,
        )

    async def rebuild_model(
        self, top_level_only: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Force a rebuild through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "rebuild_model",
            lambda: self.adapter.rebuild_model(top_level_only),
            input_dict={"top_level_only": top_level_only},
            error_results_are_failures=False,
        )

    async def create_reference_plane(
        self,
        reference: str,
        offset: float = 0.0,
        angle: float = 0.0,
        flip: bool = False,
        axis: str | None = None,
        face_point: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create reference plane through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_reference_plane",
            lambda: self.adapter.create_reference_plane(
                reference, offset, angle, flip, axis, face_point
            ),
            input_dict={
                "reference": reference,
                "offset": offset,
                "angle": angle,
                "flip": flip,
                "axis": axis,
                "face_point": face_point,
            },
        )

    async def create_axis(
        self,
        reference: str | None = None,
        through_mm: list[float] | None = None,
        direction: list[float] | None = None,
        to_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create reference axis through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_axis",
            lambda: self.adapter.create_axis(reference, through_mm, direction, to_mm),
            input_dict={
                "reference": reference,
                "through_mm": through_mm,
                "direction": direction,
                "to_mm": to_mm,
            },
        )

    async def create_reference_point(
        self,
        mode: str,
        x: float,
        y: float,
        z: float,
        distance: float | None = None,
        percent: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a reference point through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_reference_point",
            lambda: self.adapter.create_reference_point(
                mode, x, y, z, distance, percent
            ),
            input_dict={
                "mode": mode,
                "x": x,
                "y": y,
                "z": z,
                "distance": distance,
                "percent": percent,
            },
        )

    async def mirror_feature(
        self,
        features: list[str],
        mirror_plane: str,
        merge: bool = True,
        mirror_bodies: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror solid bodies or features through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "mirror_feature",
            lambda: self.adapter.mirror_feature(
                features, mirror_plane, merge, mirror_bodies
            ),
            input_dict={
                "features": features,
                "mirror_plane": mirror_plane,
                "merge": merge,
                "mirror_bodies": mirror_bodies,
            },
        )

    async def pattern_circular(
        self,
        features: list[str],
        axis: str,
        count: int,
        angle: float = 360.0,
        equal_spacing: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern features around an axis through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pattern_circular",
            lambda: self.adapter.pattern_circular(
                features, axis, count, angle, equal_spacing
            ),
            input_dict={
                "features": features,
                "axis": axis,
                "count": count,
                "angle": angle,
                "equal_spacing": equal_spacing,
            },
        )

    async def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create revolve through circuit breaker.

        Args:
            params (RevolveParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_revolve",
            lambda: self.adapter.create_revolve(params),
            input_dict=_to_input_dict(params),
        )

    async def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create sweep through circuit breaker.

        Args:
            params (SweepParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_sweep",
            lambda: self.adapter.create_sweep(params),
            input_dict=_to_input_dict(params),
        )

    async def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create loft through circuit breaker.

        Args:
            params (LoftParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_loft",
            lambda: self.adapter.create_loft(params),
            input_dict=_to_input_dict(params),
        )

    # Sketch operations

    async def create_sketch(self, plane: str) -> AdapterResult[str]:
        """Create sketch through circuit breaker.

        Args:
            plane (str): The plane value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_sketch",
            lambda: self.adapter.create_sketch(plane),
            input_dict={"plane": plane},
        )

    async def add_line(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add line through circuit breaker.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_line",
            lambda: self.adapter.add_line(x1, y1, x2, y2, construction),
            input_dict={
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "construction": construction,
            },
        )

    async def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add centerline through circuit breaker.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_centerline",
            lambda: self.adapter.add_centerline(x1, y1, x2, y2),
            input_dict={"x1": x1, "y1": y1, "x2": x2, "y2": y2},
        )

    async def add_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Add circle through circuit breaker.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_circle",
            lambda: self.adapter.add_circle(center_x, center_y, radius, construction),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "radius": radius,
                "construction": construction,
            },
        )

    async def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add rectangle through circuit breaker.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_rectangle",
            lambda: self.adapter.add_rectangle(x1, y1, x2, y2, construction),
            input_dict={
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "construction": construction,
            },
        )

    async def add_arc(
        self,
        center_x: float,
        center_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
        direction: str = "counterclockwise",
    ) -> AdapterResult[str]:
        """Add arc through circuit breaker.

        Args:
            center_x (float): Arc center X coordinate.
            center_y (float): Arc center Y coordinate.
            start_x (float): Arc start X coordinate.
            start_y (float): Arc start Y coordinate.
            end_x (float): Arc end X coordinate.
            end_y (float): Arc end Y coordinate.
            direction (str): ``counterclockwise`` or ``clockwise``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_arc",
            lambda: self.adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
                direction,
            ),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "start_x": start_x,
                "start_y": start_y,
                "end_x": end_x,
                "end_y": end_y,
            },
        )

    async def add_spline(
        self, points: list[dict[str, float]], closed: bool = False
    ) -> AdapterResult[str]:
        """Add spline through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_spline",
            lambda: self.adapter.add_spline(points, closed),
            input_dict={"points": points, "closed": closed},
        )

    async def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        """Add polygon through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_polygon",
            lambda: self.adapter.add_polygon(center_x, center_y, radius, sides),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "radius": radius,
                "sides": sides,
            },
        )

    async def add_parabola(
        self,
        focus_x: float,
        focus_y: float,
        apex_x: float,
        apex_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a parabola through the circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_parabola",
            lambda: self.adapter.add_parabola(
                focus_x, focus_y, apex_x, apex_y, start_x, start_y, end_x, end_y
            ),
            input_dict={
                "focus_x": focus_x,
                "focus_y": focus_y,
                "apex_x": apex_x,
                "apex_y": apex_y,
                "start_x": start_x,
                "start_y": start_y,
                "end_x": end_x,
                "end_y": end_y,
            },
        )

    async def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:
        """Add ellipse through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_ellipse",
            lambda: self.adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis, angle_deg
            ),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "major_axis": major_axis,
                "minor_axis": minor_axis,
                "angle_deg": angle_deg,
            },
        )

    async def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        """Sketch linear pattern through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_linear_pattern",
            lambda: self.adapter.sketch_linear_pattern(
                entities, direction_x, direction_y, spacing, count
            ),
            input_dict={
                "entities": entities,
                "direction_x": direction_x,
                "direction_y": direction_y,
                "spacing": spacing,
                "count": count,
            },
        )

    async def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        """Sketch circular pattern through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_circular_pattern",
            lambda: self.adapter.sketch_circular_pattern(entities, angle, count),
            input_dict={"entities": entities, "angle": angle, "count": count},
        )

    async def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        """Sketch mirror through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_mirror",
            lambda: self.adapter.sketch_mirror(entities, mirror_line),
            input_dict={"entities": entities, "mirror_line": mirror_line},
        )

    async def sketch_offset(
        self,
        entities: list[str],
        offset_distance: float,
        reverse_direction: bool,
    ) -> AdapterResult[str]:
        """Sketch offset through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "sketch_offset",
            lambda: self.adapter.sketch_offset(
                entities, offset_distance, reverse_direction
            ),
            input_dict={
                "entities": entities,
                "offset_distance": offset_distance,
                "reverse_direction": reverse_direction,
            },
        )

    async def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        """Add sketch constraint through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_sketch_constraint",
            lambda: self.adapter.add_sketch_constraint(
                entity1,
                entity2,
                relation_type,
                entity3,
            ),
            input_dict={
                "entity1": entity1,
                "entity2": entity2,
                "relation_type": relation_type,
                "entity3": entity3,
            },
        )

    async def add_sketch_dimension(
        self,
        entity1: str,
        entity2: str | None,
        dimension_type: str,
        value: float,
    ) -> AdapterResult[str]:
        """Add sketch dimension through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_sketch_dimension",
            lambda: self.adapter.add_sketch_dimension(
                entity1,
                entity2,
                dimension_type,
                value,
            ),
            input_dict={
                "entity1": entity1,
                "entity2": entity2,
                "dimension_type": dimension_type,
                "value": value,
            },
        )

    async def fully_define_sketch(
        self,
        sketch_name: str | None = None,
        relations: bool = True,
        dimensions: bool = True,
        datum: str = "origin",
    ) -> AdapterResult[dict[str, Any]]:
        """Add constraints and report the change in sketch definition."""
        return await self._execute_with_circuit_breaker(
            "fully_define_sketch",
            lambda: self.adapter.fully_define_sketch(
                sketch_name, relations, dimensions, datum
            ),
            input_dict={
                "sketch_name": sketch_name,
                "relations": relations,
                "dimensions": dimensions,
                "datum": datum,
            },
        )

    async def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check sketch definition status through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "check_sketch_fully_defined",
            lambda: self.adapter.check_sketch_fully_defined(sketch_name),
            input_dict={"sketch_name": sketch_name},
        )

    async def exit_sketch(self) -> AdapterResult[None]:
        """Exit sketch through circuit breaker.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "exit_sketch",
            lambda: self.adapter.exit_sketch(),
            input_dict={},
        )

    # Analysis operations

    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Get mass properties through circuit breaker.

        Returns:
            AdapterResult[MassProperties]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "get_mass_properties",
            lambda: self.adapter.get_mass_properties(),
            input_dict={},
        )

    async def get_model_info(self) -> AdapterResult[dict[str, object]]:
        """Get active model metadata through circuit breaker.

        Returns:
            AdapterResult[dict[str, object]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "get_model_info",
            lambda: self.adapter.get_model_info(),
            input_dict={},
        )

    async def list_features(
        self, include_suppressed: bool = False, max_assembly_depth: int = 2
    ) -> AdapterResult[list[dict[str, object]]]:
        """List model features through circuit breaker.

        Args:
            include_suppressed (bool): The include suppressed value. Defaults to False.
            max_assembly_depth (int): Sub-assembly recursion depth. Defaults to 2.

        Returns:
            AdapterResult[list[dict[str, object]]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "list_features",
            lambda: self.adapter.list_features(include_suppressed, max_assembly_depth),
            input_dict={
                "include_suppressed": include_suppressed,
                "max_assembly_depth": max_assembly_depth,
            },
        )

    async def list_configurations(self) -> AdapterResult[list[str]]:
        """List model configurations through circuit breaker.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "list_configurations",
            lambda: self.adapter.list_configurations(),
            input_dict={},
        )

    # Export operations

    async def pack_and_go_assembly(
        self, source_path: str, target_dir: str
    ) -> AdapterResult[dict[str, Any]]:
        """Pack and Go an assembly through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pack_and_go_assembly",
            lambda: self.adapter.pack_and_go_assembly(source_path, target_dir),
            input_dict={"source_path": source_path, "target_dir": target_dir},
        )

    async def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Export viewport image through circuit breaker.

        Args:
            payload (dict): The payload value.

        Returns:
            AdapterResult[dict]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "export_image",
            lambda: self.adapter.export_image(payload),
            input_dict=payload,
        )

    async def print_document(
        self,
        printer: str | None = None,
        sheets: Any = "all",
        copies: int = 1,
        output_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """print_document through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "print_document",
            lambda: self.adapter.print_document(printer, sheets, copies, output_file),
            input_dict={"printer": printer, "sheets": sheets, "copies": copies},
            error_results_are_failures=False,
        )

    async def export_file(
        self,
        file_path: str,
        format_type: str,
        *,
        selected_only: bool = False,
        stl_options: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, float] | None]:
        """Export file through circuit breaker.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.
            selected_only: Keep and require a nonempty selection.
            stl_options: Validated STL settings for export and readback.

        Returns:
            AdapterResult[dict[str, float] | None]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "export_file",
            lambda: self.adapter.export_file(
                file_path,
                format_type,
                **({"selected_only": True} if selected_only else {}),
                **({"stl_options": stl_options} if stl_options is not None else {}),
            ),
            input_dict={"file_path": file_path, "format_type": format_type},
        )

    # Dimension operations

    async def get_dimension(self, name: str) -> AdapterResult[float]:
        """Get dimension through circuit breaker.

        Args:
            name (str): The name value.

        Returns:
            AdapterResult[float]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "get_dimension",
            lambda: self.adapter.get_dimension(name),
            input_dict={"name": name},
        )

    async def set_dimension(
        self, name: str, value: float
    ) -> AdapterResult[dict[str, Any]]:
        """Set dimension through circuit breaker.

        Args:
            name (str): The name value.
            value (float): The value value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "set_dimension",
            lambda: self.adapter.set_dimension(name, value),
            input_dict={"name": name, "value": value},
        )

    async def set_units(self, unit_system: str) -> AdapterResult[dict[str, Any]]:
        """Set document units through circuit breaker.

        Args:
            unit_system (str): One of ``mm``, ``cm``, ``m``, ``in``, ``ft``.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "set_units",
            lambda: self.adapter.set_units(unit_system),
            input_dict={"unit_system": unit_system},
        )

    async def get_solidworks_options(self) -> AdapterResult[dict[str, Any]]:
        """Get solidworks options."""
        return await self._execute_with_circuit_breaker(
            "get_solidworks_options",
            lambda: self.adapter.get_solidworks_options(),
            input_dict={},
        )

    async def set_solidworks_options(
        self, options: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Set solidworks options."""
        return await self._execute_with_circuit_breaker(
            "set_solidworks_options",
            lambda: self.adapter.set_solidworks_options(options),
            input_dict={"options": options},
        )

    async def list_addins(self) -> AdapterResult[dict[str, Any]]:
        """List addins."""
        return await self._execute_with_circuit_breaker(
            "list_addins", lambda: self.adapter.list_addins(), input_dict={}
        )

    async def set_addin(
        self, clsid: str, loaded: bool | None, load_at_startup: bool | None
    ) -> AdapterResult[dict[str, Any]]:
        """Set addin."""
        return await self._execute_with_circuit_breaker(
            "set_addin",
            lambda: self.adapter.set_addin(clsid, loaded, load_at_startup),
            input_dict={
                "clsid": clsid,
                "loaded": loaded,
                "load_at_startup": load_at_startup,
            },
        )

    async def clear_selection(self) -> AdapterResult[dict[str, Any]]:
        """Clear the active selection and verify the count."""
        return await self._execute_with_circuit_breaker(
            "clear_selection", lambda: self.adapter.clear_selection(), input_dict={}
        )

    async def list_unsaved_documents(self) -> AdapterResult[dict[str, Any]]:
        """List modified and never-saved documents."""
        return await self._execute_with_circuit_breaker(
            "list_unsaved_documents",
            lambda: self.adapter.list_unsaved_documents(),
            input_dict={},
        )

    async def get_solidworks_health(self) -> AdapterResult[dict[str, Any]]:
        """Read process and document health."""
        return await self._execute_with_circuit_breaker(
            "get_solidworks_health",
            lambda: self.adapter.get_solidworks_health(),
            input_dict={},
        )

    async def restart_solidworks(
        self, reopen: bool = True, timeout_seconds: float = 300.0
    ) -> AdapterResult[dict[str, Any]]:
        """Restart SolidWorks through the circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "restart_solidworks",
            lambda: self.adapter.restart_solidworks(reopen, timeout_seconds),
            input_dict={"reopen": reopen, "timeout_seconds": timeout_seconds},
        )

    async def list_open_documents(self) -> AdapterResult[list[dict[str, Any]]]:
        """List open documents through circuit breaker.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the
            operation.
        """
        return await self._execute_with_circuit_breaker(
            "list_open_documents",
            lambda: self.adapter.list_open_documents(),
            input_dict={},
        )

    async def activate_document(
        self, title_or_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Activate an open document through circuit breaker.

        Args:
            title_or_path (str): Title, full path, or file name of an open
                document.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "activate_document",
            lambda: self.adapter.activate_document(title_or_path),
            input_dict={"title_or_path": title_or_path},
        )

    # Assembly operations

    async def insert_components(
        self, items: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Insert 1 to 100 components by origin and return their measured positions."""
        return await self._execute_with_circuit_breaker(
            "insert_components",
            lambda: self.adapter.insert_components(items),
            input_dict={"items": items},
            error_results_are_failures=False,
        )

    async def insert_component(
        self,
        file_path: str,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        rotation: list[float] | None = None,
        anchor: str = "center",
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert component through circuit breaker.

        Args:
            file_path (str): Path to the target file.
            x (float): X position in millimetres. Defaults to 0.0.
            y (float): Y position in millimetres. Defaults to 0.0.
            z (float): Z position in millimetres. Defaults to 0.0.
            rotation (list[float] | None): Degrees about the assembly X, Y, Z.
            anchor (str): ``center`` (bounding-box centre) or ``origin``.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "insert_component",
            lambda: self.adapter.insert_component(
                file_path, x, y, z, rotation, anchor, configuration
            ),
            input_dict={
                "file_path": file_path,
                "x": x,
                "y": y,
                "z": z,
                "rotation": rotation,
                "anchor": anchor,
                "configuration": configuration,
            },
        )

    async def set_component_configuration(
        self, component: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """set_component_configuration through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_component_configuration",
            lambda: self.adapter.set_component_configuration(component, configuration),
            input_dict={"component": component, "configuration": configuration},
            error_results_are_failures=False,
        )

    async def verify_configuration_poses(
        self, tolerance_mm: float | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """verify_configuration_poses through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "verify_configuration_poses",
            lambda: self.adapter.verify_configuration_poses(tolerance_mm),
            input_dict={"tolerance_mm": tolerance_mm},
            error_results_are_failures=False,
        )

    async def get_component_transform(
        self, component: str
    ) -> AdapterResult[dict[str, Any]]:
        """get_component_transform through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_component_transform",
            lambda: self.adapter.get_component_transform(component),
            input_dict={"component": component},
            error_results_are_failures=False,
        )

    async def set_component_transform(
        self,
        component: str,
        position_mm: list[float] | None = None,
        rotation_deg: list[float] | None = None,
        anchor: str = "center",
    ) -> AdapterResult[dict[str, Any]]:
        """set_component_transform through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_component_transform",
            lambda: self.adapter.set_component_transform(
                component, position_mm, rotation_deg, anchor
            ),
            input_dict={
                "component": component,
                "position_mm": position_mm,
                "rotation_deg": rotation_deg,
                "anchor": anchor,
            },
            error_results_are_failures=False,
        )

    async def list_components(self) -> AdapterResult[list[str]]:
        """List components through circuit breaker.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "list_components",
            lambda: self.adapter.list_components(),
            input_dict={},
        )

    async def get_model_geometry_summary(self) -> AdapterResult[dict[str, Any]]:
        """Summarise the active document through circuit breaker.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "get_model_geometry_summary",
            lambda: self.adapter.get_model_geometry_summary(),
            input_dict={},
        )

    async def create_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Create a drawing view through circuit breaker.

        Args:
            payload (Any): Tool payload for the drawing view.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_drawing_view",
            lambda: self.adapter.create_drawing_view(payload),
            input_dict=payload if isinstance(payload, dict) else {},
        )

    async def add_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Add a drawing view through circuit breaker.

        Args:
            payload (Any): Tool payload for the drawing view.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_drawing_view",
            lambda: self.adapter.add_drawing_view(payload),
            input_dict=payload if isinstance(payload, dict) else {},
        )

    async def create_technical_drawing(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Create standard views through circuit breaker.

        Args:
            payload (Any): Tool payload for the technical drawing.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "create_technical_drawing",
            lambda: self.adapter.create_technical_drawing(payload),
            input_dict=payload if isinstance(payload, dict) else {},
        )

    async def add_note(self, payload: Any = None) -> AdapterResult[dict[str, Any]]:
        """Add a drawing note through circuit breaker.

        Args:
            payload (Any): Tool payload for the note.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_note",
            lambda: self.adapter.add_note(payload),
            input_dict=payload if isinstance(payload, dict) else {},
        )

    async def list_drawing_views(self) -> AdapterResult[list[str]]:
        """List drawing views through circuit breaker.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "list_drawing_views",
            lambda: self.adapter.list_drawing_views(),
            input_dict={},
        )

    async def auto_center_marks(
        self,
        view_name: str,
        mark_holes: bool = True,
        mark_fillets: bool = False,
        mark_slots: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Auto-insert drawing centre marks through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "auto_center_marks",
            lambda: self.adapter.auto_center_marks(
                view_name, mark_holes, mark_fillets, mark_slots
            ),
            input_dict={
                "view_name": view_name,
                "mark_holes": mark_holes,
                "mark_fillets": mark_fillets,
                "mark_slots": mark_slots,
            },
        )

    async def save_body_as_part(
        self, body_name: str, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Save a body to a new part through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "save_body_as_part",
            lambda: self.adapter.save_body_as_part(body_name, file_path),
            input_dict={"body_name": body_name, "file_path": file_path},
        )

    async def check_interference(
        self, params: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check interference through circuit breaker.

        Args:
            params (Any): Optional interference-detection settings.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "check_interference",
            lambda: self.adapter.check_interference(params),
            input_dict=params if isinstance(params, dict) else {},
        )

    async def delete_feature(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete a feature through circuit breaker.

        Args:
            name (str): Feature or sketch name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "delete_feature",
            lambda: self.adapter.delete_feature(name),
            input_dict={"name": name},
        )

    async def suppress_feature(
        self, name: str, suppress: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Suppress or unsuppress a feature through circuit breaker.

        Args:
            name (str): Feature name.
            suppress (bool): True to suppress, False to unsuppress.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "suppress_feature",
            lambda: self.adapter.suppress_feature(name, suppress),
            input_dict={"name": name, "suppress": suppress},
        )

    async def rename_feature(
        self, old_name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Rename a feature through circuit breaker.

        Args:
            old_name (str): Current feature name.
            new_name (str): New feature name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "rename_feature",
            lambda: self.adapter.rename_feature(old_name, new_name),
            input_dict={"old_name": old_name, "new_name": new_name},
        )

    async def undo(self, count: int = 1) -> AdapterResult[dict[str, Any]]:
        """Undo through circuit breaker.

        Args:
            count (int): Number of steps to undo.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "undo",
            lambda: self.adapter.undo(count),
            input_dict={"count": count},
        )

    async def create_design_table(
        self, parameters: list[str], rows: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """create_design_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_design_table",
            lambda: self.adapter.create_design_table(parameters, rows),
            input_dict={"parameters": parameters, "rows": rows},
            error_results_are_failures=False,
        )

    async def read_design_table(self) -> AdapterResult[dict[str, Any]]:
        """read_design_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "read_design_table",
            lambda: self.adapter.read_design_table(),
            error_results_are_failures=False,
        )

    async def edit_design_table(
        self,
        cells: dict[str, dict[str, float]] | None = None,
        add_rows: list[dict[str, Any]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_design_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_design_table",
            lambda: self.adapter.edit_design_table(cells, add_rows),
            input_dict={"cells": cells, "add_rows": add_rows},
            error_results_are_failures=False,
        )

    async def delete_design_table(self) -> AdapterResult[dict[str, Any]]:
        """delete_design_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_design_table",
            lambda: self.adapter.delete_design_table(),
            error_results_are_failures=False,
        )

    async def list_references(
        self, document_path: str, all_levels: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """list_references through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_references",
            lambda: self.adapter.list_references(document_path, all_levels),
            input_dict={"document_path": document_path, "all_levels": all_levels},
            error_results_are_failures=False,
        )

    async def replace_references(
        self,
        document_path: str,
        replacements: list[dict[str, str]] | None = None,
        folder_map: dict[str, str] | None = None,
        all_levels: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Validate and repoint references across closed files."""
        return await self._execute_with_circuit_breaker(
            "replace_references",
            lambda: self.adapter.replace_references(
                document_path, replacements, folder_map, all_levels
            ),
            input_dict={
                "document_path": document_path,
                "replacements": replacements,
                "folder_map": folder_map,
                "all_levels": all_levels,
            },
            error_results_are_failures=False,
        )

    async def save_assembly_references(
        self, file_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Save the assembly and its modified references silently."""
        return await self._execute_with_circuit_breaker(
            "save_assembly_references",
            lambda: self.adapter.save_assembly_references(file_path),
            input_dict={"file_path": file_path},
            error_results_are_failures=False,
        )

    async def replace_reference(
        self, document_path: str, old_reference: str, new_reference: str
    ) -> AdapterResult[dict[str, Any]]:
        """replace_reference through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "replace_reference",
            lambda: self.adapter.replace_reference(
                document_path, old_reference, new_reference
            ),
            input_dict={
                "document_path": document_path,
                "old_reference": old_reference,
                "new_reference": new_reference,
            },
            error_results_are_failures=False,
        )

    async def import_dxf(
        self, file_path: str, unit: str = "mm", save_as: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """import_dxf through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "import_dxf",
            lambda: self.adapter.import_dxf(file_path, unit, save_as),
            input_dict={"file_path": file_path, "unit": unit},
            error_results_are_failures=False,
        )

    async def validate_export(
        self,
        file_path: str,
        expected: dict[str, Any] | None = None,
        volume_tolerance_pct: float = 0.5,
    ) -> AdapterResult[dict[str, Any]]:
        """Compare exported geometry with expected measurements or the active model."""
        return await self._execute_with_circuit_breaker(
            "validate_export",
            lambda: self.adapter.validate_export(
                file_path, expected, volume_tolerance_pct
            ),
            input_dict={
                "file_path": file_path,
                "expected": expected,
                "volume_tolerance_pct": volume_tolerance_pct,
            },
            error_results_are_failures=False,
        )

    async def import_model(
        self,
        file_path: str,
        save_as: str | None = None,
        bodies: list[str | int] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """import_model through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "import_model",
            lambda: self.adapter.import_model(file_path, save_as, bodies),
            input_dict={"file_path": file_path, "save_as": save_as, "bodies": bodies},
            error_results_are_failures=False,
        )

    async def create_mold_cavity(
        self,
        mold_component: str,
        core_components: list[str],
        scale_percent: float = 0,
        scale_about: str = "centroid",
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the cores into the mold part and report the feature and volumes in mm^3."""
        return await self._execute_with_circuit_breaker(
            "create_mold_cavity",
            lambda: self.adapter.create_mold_cavity(
                mold_component, core_components, scale_percent, scale_about
            ),
            input_dict={
                "mold_component": mold_component,
                "core_components": core_components,
            },
            error_results_are_failures=False,
        )

    async def pattern_components_linear(
        self,
        components: list[str],
        edge_point_mm: list[float],
        count: int,
        spacing_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """pattern_components_linear through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pattern_components_linear",
            lambda: self.adapter.pattern_components_linear(
                components, edge_point_mm, count, spacing_mm, reverse
            ),
            input_dict={"components": components, "count": count},
            error_results_are_failures=False,
        )

    async def pattern_components_circular(
        self,
        components: list[str],
        axis_edge_point_mm: list[float],
        count: int,
        angle_deg: float = 360.0,
    ) -> AdapterResult[dict[str, Any]]:
        """pattern_components_circular through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pattern_components_circular",
            lambda: self.adapter.pattern_components_circular(
                components, axis_edge_point_mm, count, angle_deg
            ),
            input_dict={"components": components, "count": count},
            error_results_are_failures=False,
        )

    async def mirror_components(
        self, components: list[str], plane: str
    ) -> AdapterResult[dict[str, Any]]:
        """mirror_components through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "mirror_components",
            lambda: self.adapter.mirror_components(components, plane),
            input_dict={"components": components, "plane": plane},
            error_results_are_failures=False,
        )

    async def add_explode_step(
        self, components: list[str], axis: str, distance_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """add_explode_step through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_explode_step",
            lambda: self.adapter.add_explode_step(components, axis, distance_mm),
            input_dict={
                "components": components,
                "axis": axis,
                "distance_mm": distance_mm,
            },
            error_results_are_failures=False,
        )

    async def list_explode_steps(self) -> AdapterResult[dict[str, Any]]:
        """list_explode_steps through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_explode_steps",
            lambda: self.adapter.list_explode_steps(),
            error_results_are_failures=False,
        )

    async def delete_explode_step(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_explode_step through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_explode_step",
            lambda: self.adapter.delete_explode_step(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def list_display_states(self) -> AdapterResult[dict[str, Any]]:
        """list_display_states through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_display_states",
            lambda: self.adapter.list_display_states(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def add_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """add_display_state through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_display_state",
            lambda: self.adapter.add_display_state(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def rename_display_state(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """rename_display_state through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "rename_display_state",
            lambda: self.adapter.rename_display_state(name, new_name),
            input_dict={"name": name, "new_name": new_name},
            error_results_are_failures=False,
        )

    async def apply_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """apply_display_state through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "apply_display_state",
            lambda: self.adapter.apply_display_state(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def auto_explode(self) -> AdapterResult[dict[str, Any]]:
        """auto_explode through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "auto_explode",
            lambda: self.adapter.auto_explode(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def set_exploded(
        self, exploded: bool, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_exploded through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_exploded",
            lambda: self.adapter.set_exploded(exploded, view),
            input_dict={"exploded": exploded, "view": view},
            error_results_are_failures=False,
        )

    async def add_exploded_view(self) -> AdapterResult[dict[str, Any]]:
        """add_exploded_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_exploded_view",
            lambda: self.adapter.add_exploded_view(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def measure_clearance(
        self, component_a: str, component_b: str | list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Find the nearest component and the two closest points in mm."""
        return await self._execute_with_circuit_breaker(
            "measure_clearance",
            lambda: self.adapter.measure_clearance(component_a, component_b),
            input_dict={"component_a": component_a, "component_b": component_b},
            error_results_are_failures=False,
        )

    async def sweep_mate(
        self,
        name: str,
        start: float,
        end: float,
        steps: int,
        components: list[str] | None = None,
        clearance_pairs: list[tuple[str, str]] | None = None,
        count_contact: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Sample a mate in mm or degrees, then restore its value.

        With ``count_contact`` false only overlaps are collisions, so parts
        that slide on each other can be swept.
        """
        return await self._execute_with_circuit_breaker(
            "sweep_mate",
            lambda: self.adapter.sweep_mate(
                name, start, end, steps, components, clearance_pairs, count_contact
            ),
            input_dict={
                "name": name,
                "start": start,
                "end": end,
                "steps": steps,
                "components": components,
                "clearance_pairs": clearance_pairs,
                "count_contact": count_contact,
            },
            error_results_are_failures=False,
        )

    async def list_mates(
        self, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """list_mates through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_mates",
            lambda: self.adapter.list_mates(subassembly),
            error_results_are_failures=False,
        )

    async def edit_mate(
        self,
        name: str,
        distance_mm: float | None = None,
        angle_deg: float | None = None,
        flip: bool = False,
        configurations: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_mate through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_mate",
            lambda: self.adapter.edit_mate(
                name, distance_mm, angle_deg, flip, configurations
            ),
            input_dict={
                "name": name,
                "distance_mm": distance_mm,
                "angle_deg": angle_deg,
                "flip": flip,
                "configurations": configurations,
            },
            error_results_are_failures=False,
        )

    async def delete_mate(
        self, name: str, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_mate through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_mate",
            lambda: self.adapter.delete_mate(name, subassembly),
            input_dict={"name": name, "subassembly": subassembly},
            error_results_are_failures=False,
        )

    async def set_component_state(
        self,
        component: str,
        fixed: bool | None = None,
        flexible: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a component's state through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_component_state",
            lambda: self.adapter.set_component_state(component, fixed, flexible),
            input_dict={"component": component, "fixed": fixed, "flexible": flexible},
        )

    async def add_mate(
        self,
        component_a: str,
        component_b: str,
        entity_a: str = "Front Plane",
        entity_b: str = "Front Plane",
        mate_type: str = "coincident",
        alignment: str = "aligned",
        distance: float = 0.0,
        angle: float = 0.0,
        face_a: list[float] | None = None,
        face_b: list[float] | None = None,
        limits: list[float] | None = None,
        subassembly: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add mate through circuit breaker.

        Args:
            component_a (str): First component instance name.
            component_b (str): Second component instance name.
            entity_a (str): Named feature on the first component. Defaults to
                "Front Plane".
            entity_b (str): Named feature on the second component. Defaults to
                "Front Plane".
            mate_type (str): Mate type. Defaults to "coincident".
            alignment (str): Mate alignment. Defaults to "aligned".
            distance (float): Distance in millimetres. Defaults to 0.0.
            angle (float): Angle in degrees. Defaults to 0.0.
            face_a (list[float] | None): A point on a face of the first
                component, in its part coordinates (mm), instead of entity_a.
            face_b (list[float] | None): The same for the second component.
            limits (list[float] | None): ``[min, max]`` for a limit mate.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(
            "add_mate",
            lambda: self.adapter.add_mate(
                component_a,
                component_b,
                entity_a,
                entity_b,
                mate_type,
                alignment,
                distance,
                angle,
                face_a,
                face_b,
                limits,
                subassembly,
            ),
            input_dict={
                "component_a": component_a,
                "component_b": component_b,
                "entity_a": entity_a,
                "entity_b": entity_b,
                "mate_type": mate_type,
                "alignment": alignment,
                "distance": distance,
                "angle": angle,
                "face_a": face_a,
                "face_b": face_b,
                "limits": limits,
                "subassembly": subassembly,
            },
        )

    # SolidWorks-as-Code checkpoint

    async def soc_create_checkpoint(
        self,
        label: str,
        file_path: str,
        *,
        feature_tree: list[dict[str, Any]] | None = None,
    ) -> int | None:
        """Create a named SoC checkpoint after saving the model.

        Records a SoCCheckpoint row and a ModelStateSnapshot.  Call this
        immediately after ``save_file`` to mark a stable rollback point.

        Args:
            label (str): Short human name (e.g. "base-extrude").
            file_path (str): Path of the .sldprt that was just saved.
            feature_tree (list | None): Optional feature list from list_features().

        Returns:
            int | None: The new SoCCheckpoint.id, or None if soc_session_id is unset.
        """
        if not self.soc_session_id:
            return None
        try:
            from solidworks_mcp.agents.history_db import (
                create_soc_checkpoint,
                insert_model_state_snapshot,
                list_tool_call_records,
            )

            records = list_tool_call_records(
                self.soc_session_id, db_path=self.soc_db_path
            )
            last_id = records[-1]["id"] if records else None

            snapshot_id: int | None = None
            if feature_tree is not None:
                import json as _json

                insert_model_state_snapshot(
                    session_id=self.soc_session_id,
                    model_path=file_path,
                    feature_tree_json=_json.dumps(feature_tree, default=str),
                    db_path=self.soc_db_path,
                )
                from solidworks_mcp.agents.history_db import list_model_state_snapshots

                snaps = list_model_state_snapshots(
                    self.soc_session_id, db_path=self.soc_db_path
                )
                if snaps:
                    snapshot_id = snaps[0]["id"]

            return create_soc_checkpoint(
                session_id=self.soc_session_id,
                label=label,
                file_path=file_path,
                last_record_id=last_id,
                snapshot_id=snapshot_id,
                db_path=self.soc_db_path,
            )
        except Exception as exc:
            logger.debug(
                f"[soc_checkpoint] failed to create checkpoint {label!r}: {exc}"
            )
            return None

    # --- Engineering-data and drawing-documentation methods ---

    async def list_model_dimensions(
        self,
        feature_name: str | None = None,
    ) -> AdapterResult[list[dict[str, Any]]]:
        """List every dimension in the active part or assembly through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_model_dimensions",
            lambda: self.adapter.list_model_dimensions(feature_name),
            input_dict={"feature_name": feature_name},
            error_results_are_failures=False,
        )

    async def measure_entities(
        self,
        entities: list[str],
    ) -> AdapterResult[dict[str, Any]]:
        """Measure one or two selected entities through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "measure_entities",
            lambda: self.adapter.measure_entities(entities),
            input_dict={"entities": entities},
            error_results_are_failures=False,
        )

    async def get_material(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the material assigned to the active part through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_material",
            lambda: self.adapter.get_material(configuration),
            input_dict={"configuration": configuration},
            error_results_are_failures=False,
        )

    async def add_model_note(
        self,
        text: str,
        position_mm: list[float],
        face_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_model_note through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_model_note",
            lambda: self.adapter.add_model_note(text, position_mm, face_point_mm),
            input_dict={"text": text, "position_mm": position_mm},
            error_results_are_failures=False,
        )

    async def list_model_annotations(self) -> AdapterResult[dict[str, Any]]:
        """list_model_annotations through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_model_annotations",
            lambda: self.adapter.list_model_annotations(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def delete_model_annotation(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_model_annotation through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_model_annotation",
            lambda: self.adapter.delete_model_annotation(name),
            input_dict={"name": name},
            error_results_are_failures=False,
        )

    async def set_appearance(
        self,
        color: Any,
        scope: str = "part",
        point_mm: list[float] | None = None,
        transparency: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """set_appearance through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_appearance",
            lambda: self.adapter.set_appearance(color, scope, point_mm, transparency),
            input_dict={"color": color, "scope": scope, "point_mm": point_mm},
            error_results_are_failures=False,
        )

    async def set_material(
        self,
        material_name: str,
        database: str | None = None,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Assign a material to the active part through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_material",
            lambda: self.adapter.set_material(material_name, database, configuration),
            input_dict={
                "material_name": material_name,
                "database": database,
                "configuration": configuration,
            },
        )

    async def remove_material(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """remove_material through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "remove_material",
            lambda: self.adapter.remove_material(configuration),
            input_dict={"configuration": configuration},
            error_results_are_failures=False,
        )

    async def convert_file_format(
        self,
        source_file: str,
        target_format: str,
        target_file: str | None = None,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """convert_file_format through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "convert_file_format",
            lambda: self.adapter.convert_file_format(
                source_file,
                target_format,
                target_file,
                **({"selected_only": True} if selected_only else {}),
            ),
            input_dict={
                "source_file": source_file,
                "target_format": target_format,
                "target_file": target_file,
            },
            error_results_are_failures=False,
        )

    async def batch_export(
        self,
        source_directory: str,
        output_directory: str,
        target_format: str,
        patterns: list[str] | None = None,
        recursive: bool = False,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """batch_export through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "batch_export",
            lambda: self.adapter.batch_export(
                source_directory,
                output_directory,
                target_format,
                patterns,
                recursive,
                **({"selected_only": True} if selected_only else {}),
            ),
            input_dict={
                "source_directory": source_directory,
                "output_directory": output_directory,
                "target_format": target_format,
                "patterns": patterns,
                "recursive": recursive,
            },
            error_results_are_failures=False,
        )

    async def analyze_geometry(
        self,
        analysis_type: str,
        pull_direction: list[float] | None = None,
        min_draft_deg: float = 1.0,
        min_thickness_mm: float | None = None,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """analyze_geometry through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "analyze_geometry",
            lambda: self.adapter.analyze_geometry(
                analysis_type, pull_direction, min_draft_deg, min_thickness_mm, limit
            ),
            input_dict={
                "analysis_type": analysis_type,
                "pull_direction": pull_direction,
                "min_draft_deg": min_draft_deg,
                "min_thickness_mm": min_thickness_mm,
                "limit": limit,
            },
            error_results_are_failures=False,
        )

    async def get_material_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """get_material_properties through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_material_properties",
            lambda: self.adapter.get_material_properties(configuration),
            input_dict={"configuration": configuration},
            error_results_are_failures=False,
        )

    async def find_appearances(
        self, search: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """find_appearances through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "find_appearances",
            lambda: self.adapter.find_appearances(search),
            input_dict={"search": search},
            error_results_are_failures=False,
        )

    async def apply_appearance(
        self, appearance: str, scope: str = "part", point_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """apply_appearance through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "apply_appearance",
            lambda: self.adapter.apply_appearance(appearance, scope, point_mm),
            input_dict={"appearance": appearance, "scope": scope, "point_mm": point_mm},
            error_results_are_failures=False,
        )

    async def list_appearances(self) -> AdapterResult[dict[str, Any]]:
        """list_appearances through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_appearances",
            lambda: self.adapter.list_appearances(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def remove_appearance(
        self, appearance: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """remove_appearance through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "remove_appearance",
            lambda: self.adapter.remove_appearance(appearance),
            input_dict={"appearance": appearance},
            error_results_are_failures=False,
        )

    async def cast_rays(
        self, rays: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """cast_rays through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "cast_rays",
            lambda: self.adapter.cast_rays(rays),
            input_dict={"rays": rays},
            error_results_are_failures=False,
        )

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
        """create_material through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_material",
            lambda: self.adapter.create_material(
                name, properties, classification, library, based_on, apply, replace
            ),
            input_dict={
                "name": name,
                "properties": properties,
                "classification": classification,
                "library": library,
                "based_on": based_on,
                "apply": apply,
                "replace": replace,
            },
            error_results_are_failures=False,
        )

    async def delete_material(
        self, name: str, library: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_material through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_material",
            lambda: self.adapter.delete_material(name, library),
            input_dict={"name": name, "library": library},
            error_results_are_failures=False,
        )

    async def list_available_materials(
        self,
        search: str | None = None,
    ) -> AdapterResult[list[dict[str, str]]]:
        """List materials from the configured material libraries through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_available_materials",
            lambda: self.adapter.list_available_materials(search),
            input_dict={"search": search},
            error_results_are_failures=False,
        )

    async def get_custom_properties(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the custom properties of the active document through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_custom_properties",
            lambda: self.adapter.get_custom_properties(configuration),
            input_dict={"configuration": configuration},
            error_results_are_failures=False,
        )

    async def get_cut_list_properties(self) -> AdapterResult[dict[str, Any]]:
        """Read the cut-list properties through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_cut_list_properties",
            lambda: self.adapter.get_cut_list_properties(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def set_custom_property(
        self,
        name: str,
        value: str,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create or overwrite one custom property through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_custom_property",
            lambda: self.adapter.set_custom_property(name, value, configuration),
            input_dict={"name": name, "value": value, "configuration": configuration},
        )

    async def export_flat_pattern(
        self,
        file_path: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Export the active sheet-metal part's flat pattern through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "export_flat_pattern",
            lambda: self.adapter.export_flat_pattern(file_path),
            input_dict={"file_path": file_path},
        )

    async def create_base_flange(
        self,
        sketch_name: str,
        thickness_mm: float | None = None,
        bend_radius_mm: float | None = None,
        k_factor: float | None = None,
        depth_mm: float | None = None,
        reverse_thickness: bool = False,
        bend_calculation: str = "k_factor",
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
        gauge_table_path: str | None = None,
        gauge: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_base_flange through circuit breaker."""
        inputs = {
            "sketch_name": sketch_name,
            "thickness_mm": thickness_mm,
            "bend_radius_mm": bend_radius_mm,
            "k_factor": k_factor,
            "depth_mm": depth_mm,
            "reverse_thickness": reverse_thickness,
            "bend_calculation": bend_calculation,
            "bend_allowance_mm": bend_allowance_mm,
            "bend_deduction_mm": bend_deduction_mm,
            "bend_table_path": bend_table_path,
            "gauge_table_path": gauge_table_path,
            "gauge": gauge,
        }
        return await self._execute_with_circuit_breaker(
            "create_base_flange",
            lambda: self.adapter.create_base_flange(
                sketch_name,
                thickness_mm,
                bend_radius_mm,
                k_factor,
                depth_mm,
                reverse_thickness,
                bend_calculation,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
                gauge_table_path,
                gauge,
            ),
            input_dict=inputs,
        )

    async def get_sheet_metal_parameters(self) -> AdapterResult[dict[str, Any]]:
        """Run get_sheet_metal_parameters through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_sheet_metal_parameters",
            lambda: self.adapter.get_sheet_metal_parameters(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def set_sheet_metal_bend_parameters(
        self,
        bend_calculation: str,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run set_sheet_metal_bend_parameters through circuit breaker."""
        inputs = {
            "bend_calculation": bend_calculation,
            "k_factor": k_factor,
            "bend_allowance_mm": bend_allowance_mm,
            "bend_deduction_mm": bend_deduction_mm,
            "bend_table_path": bend_table_path,
        }
        return await self._execute_with_circuit_breaker(
            "set_sheet_metal_bend_parameters",
            lambda: self.adapter.set_sheet_metal_bend_parameters(
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            ),
            input_dict=inputs,
        )

    async def set_sheet_metal_flat(self, flat: bool) -> AdapterResult[dict[str, Any]]:
        """Run set_sheet_metal_flat through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_sheet_metal_flat",
            lambda: self.adapter.set_sheet_metal_flat(flat),
            input_dict={"flat": flat},
        )

    async def add_edge_flange(
        self,
        edge_points_mm: list[list[float]],
        length_mm: float,
        angle_deg: float = 90.0,
        length_reference: str = "outer_virtual_sharp",
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
        one_feature: bool = False,
        gap_mm: float | None = None,
        trim_side_bends: bool | None = None,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_edge_flange through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_edge_flange",
            lambda: self.adapter.add_edge_flange(
                edge_points_mm,
                length_mm,
                angle_deg,
                length_reference,
                position,
                bend_radius_mm,
                one_feature,
                gap_mm,
                trim_side_bends,
                start_offset_mm,
                end_offset_mm,
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "length_mm": length_mm,
                "angle_deg": angle_deg,
                "length_reference": length_reference,
                "position": position,
                "one_feature": one_feature,
                "gap_mm": gap_mm,
                "trim_side_bends": trim_side_bends,
                "bend_radius_mm": bend_radius_mm,
                "start_offset_mm": start_offset_mm,
                "end_offset_mm": end_offset_mm,
            },
        )

    async def add_hem(
        self,
        edge_points_mm: list[list[float]],
        hem_type: str = "closed",
        position: str = "inside",
        length_mm: float = 0.0,
        gap_mm: float = 0.0,
        angle_deg: float = 0.0,
        radius_mm: float = 0.0,
        inset_start_mm: float = 0.0,
        inset_end_mm: float = 0.0,
        miter_gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_hem through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_hem",
            lambda: self.adapter.add_hem(
                edge_points_mm,
                hem_type,
                position,
                length_mm,
                gap_mm,
                angle_deg,
                radius_mm,
                inset_start_mm,
                inset_end_mm,
                miter_gap_mm,
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "hem_type": hem_type,
                "position": position,
                "length_mm": length_mm,
                "gap_mm": gap_mm,
                "angle_deg": angle_deg,
                "radius_mm": radius_mm,
                "inset_start_mm": inset_start_mm,
                "inset_end_mm": inset_end_mm,
                "miter_gap_mm": miter_gap_mm,
            },
        )

    async def add_miter_flange(
        self,
        edge_points_mm: list[list[float]],
        profile_mm: list[list[float]],
        gap_mm: float = 0.1,
        trim_side_bends: bool = False,
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_miter_flange through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_miter_flange",
            lambda: self.adapter.add_miter_flange(
                edge_points_mm,
                profile_mm,
                gap_mm,
                trim_side_bends,
                position,
                bend_radius_mm,
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "profile_mm": profile_mm,
                "gap_mm": gap_mm,
                "trim_side_bends": trim_side_bends,
                "position": position,
                "bend_radius_mm": bend_radius_mm,
            },
        )

    async def add_closed_corner(
        self,
        face_points_mm: list[list[float]],
        corner_type: str = "overlap",
        gap_mm: float = 0.1,
        overlap_ratio: float | None = None,
        open_bend_region: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_closed_corner through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_closed_corner",
            lambda: self.adapter.add_closed_corner(
                face_points_mm, corner_type, gap_mm, overlap_ratio, open_bend_region
            ),
            input_dict={
                "face_points_mm": face_points_mm,
                "corner_type": corner_type,
                "gap_mm": gap_mm,
                "overlap_ratio": overlap_ratio,
                "open_bend_region": open_bend_region,
            },
        )

    async def add_sketched_bend(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        angle_deg: float = 90.0,
        position: str = "bend_centerline",
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_sketched_bend through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_sketched_bend",
            lambda: self.adapter.add_sketched_bend(
                face_point_mm,
                line_mm,
                fixed_point_mm,
                angle_deg,
                position,
                bend_radius_mm,
                flip_direction,
            ),
            input_dict={
                "face_point_mm": face_point_mm,
                "line_mm": line_mm,
                "fixed_point_mm": fixed_point_mm,
                "angle_deg": angle_deg,
                "position": position,
                "bend_radius_mm": bend_radius_mm,
                "flip_direction": flip_direction,
            },
        )

    async def add_jog(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        offset_mm: float,
        offset_reference: str = "outside",
        position: str = "material_inside",
        angle_deg: float = 90.0,
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_jog through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_jog",
            lambda: self.adapter.add_jog(
                face_point_mm,
                line_mm,
                fixed_point_mm,
                offset_mm,
                offset_reference,
                position,
                angle_deg,
                bend_radius_mm,
                flip_direction,
            ),
            input_dict={
                "face_point_mm": face_point_mm,
                "line_mm": line_mm,
                "fixed_point_mm": fixed_point_mm,
                "offset_mm": offset_mm,
                "offset_reference": offset_reference,
                "position": position,
                "angle_deg": angle_deg,
                "bend_radius_mm": bend_radius_mm,
                "flip_direction": flip_direction,
            },
        )

    async def create_3d_sketch(self) -> AdapterResult[str]:
        """Run create_3d_sketch through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_3d_sketch",
            lambda: self.adapter.create_3d_sketch(),
            input_dict={},
        )

    async def add_3d_line(
        self, start_mm: list[float], end_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_3d_line through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_3d_line",
            lambda: self.adapter.add_3d_line(start_mm, end_mm),
            input_dict={"start_mm": start_mm, "end_mm": end_mm},
        )

    async def list_weldment_profiles(
        self, standard: str | None = None, profile_type: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_weldment_profiles through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_weldment_profiles",
            lambda: self.adapter.list_weldment_profiles(standard, profile_type),
            input_dict={"standard": standard, "profile_type": profile_type},
            error_results_are_failures=False,
        )

    async def add_structural_member(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str | None,
        groups: list[dict[str, Any]],
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_structural_member through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_structural_member",
            lambda: self.adapter.add_structural_member(
                sketch_name, standard, profile_type, size, groups, pierce_point
            ),
            input_dict={
                "sketch_name": sketch_name,
                "standard": standard,
                "profile_type": profile_type,
                "size": size,
                "groups": groups,
                "pierce_point": pierce_point,
            },
        )

    async def trim_extend_members(
        self,
        corner_type: str,
        trim_points_mm: list[list[float]],
        boundary_points_mm: list[list[float]],
        boundary: str = "bodies",
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trim_extend_members through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "trim_extend_members",
            lambda: self.adapter.trim_extend_members(
                corner_type, trim_points_mm, boundary_points_mm, boundary, gap_mm
            ),
            input_dict={
                "corner_type": corner_type,
                "trim_points_mm": trim_points_mm,
                "boundary_points_mm": boundary_points_mm,
                "boundary": boundary,
                "gap_mm": gap_mm,
            },
        )

    async def add_end_cap(
        self,
        face_point_mm: list[float],
        thickness_mm: float,
        direction: str = "outward",
        offset_mm: float | None = None,
        thickness_ratio: float = 0.5,
        chamfer_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_end_cap through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_end_cap",
            lambda: self.adapter.add_end_cap(
                face_point_mm,
                thickness_mm,
                direction,
                offset_mm,
                thickness_ratio,
                chamfer_mm,
            ),
            input_dict={
                "face_point_mm": face_point_mm,
                "thickness_mm": thickness_mm,
                "direction": direction,
                "offset_mm": offset_mm,
                "thickness_ratio": thickness_ratio,
                "chamfer_mm": chamfer_mm,
            },
        )

    async def add_gusset(
        self,
        face_points_mm: list[list[float]],
        leg1_mm: float,
        leg2_mm: float,
        thickness_mm: float,
        profile: str = "triangular",
        polygon_edge_mm: float | None = None,
        thickness_side: str = "both",
        location: str = "mid",
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_gusset through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_gusset",
            lambda: self.adapter.add_gusset(
                face_points_mm,
                leg1_mm,
                leg2_mm,
                thickness_mm,
                profile,
                polygon_edge_mm,
                thickness_side,
                location,
            ),
            input_dict={
                "face_points_mm": face_points_mm,
                "leg1_mm": leg1_mm,
                "leg2_mm": leg2_mm,
                "thickness_mm": thickness_mm,
                "profile": profile,
                "polygon_edge_mm": polygon_edge_mm,
                "thickness_side": thickness_side,
                "location": location,
            },
        )

    async def get_structural_member(
        self, feature_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_structural_member through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_structural_member",
            lambda: self.adapter.get_structural_member(feature_name),
            input_dict={"feature_name": feature_name},
            error_results_are_failures=False,
        )

    async def edit_structural_member(
        self,
        feature_name: str,
        size: str | None = None,
        standard: str | None = None,
        profile_type: str | None = None,
        groups: list[dict[str, Any]] | None = None,
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run edit_structural_member through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_structural_member",
            lambda: self.adapter.edit_structural_member(
                feature_name, size, standard, profile_type, groups, pierce_point
            ),
            input_dict={
                "feature_name": feature_name,
                "size": size,
                "standard": standard,
                "profile_type": profile_type,
                "groups": groups,
                "pierce_point": pierce_point,
            },
        )

    async def create_weldment_profile(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str,
        description: str | None = None,
        overwrite: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_weldment_profile through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_weldment_profile",
            lambda: self.adapter.create_weldment_profile(
                sketch_name, standard, profile_type, size, description, overwrite
            ),
            input_dict={
                "sketch_name": sketch_name,
                "standard": standard,
                "profile_type": profile_type,
                "size": size,
                "description": description,
                "overwrite": overwrite,
            },
        )

    async def manage_cut_list(
        self,
        folder: str | None = None,
        rename_to: str | None = None,
        properties: dict[str, str] | None = None,
        exclude: bool | None = None,
        automatic: bool | None = None,
        automatic_update: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run manage_cut_list through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "manage_cut_list",
            lambda: self.adapter.manage_cut_list(
                folder, rename_to, properties, exclude, automatic, automatic_update
            ),
            input_dict={
                "folder": folder,
                "rename_to": rename_to,
                "properties": properties,
                "exclude": exclude,
                "automatic": automatic,
                "automatic_update": automatic_update,
            },
        )

    async def insert_weldment_cut_list(
        self,
        view_name: str,
        template_path: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run insert_weldment_cut_list through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "insert_weldment_cut_list",
            lambda: self.adapter.insert_weldment_cut_list(
                view_name, template_path, x_mm, y_mm
            ),
            input_dict={
                "view_name": view_name,
                "template_path": template_path,
                "x_mm": x_mm,
                "y_mm": y_mm,
            },
        )

    async def add_3d_arc(
        self,
        start_mm: list[float],
        through_mm: list[float],
        end_mm: list[float],
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_3d_arc through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_3d_arc",
            lambda: self.adapter.add_3d_arc(start_mm, through_mm, end_mm),
            input_dict={
                "start_mm": start_mm,
                "through_mm": through_mm,
                "end_mm": end_mm,
            },
        )

    async def get_sketch_lengths(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_sketch_lengths through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_sketch_lengths",
            lambda: self.adapter.get_sketch_lengths(sketch_name),
            input_dict={"sketch_name": sketch_name},
        )

    async def trim_members_to_plane(
        self,
        member_points_mm: list[list[float]],
        face_point_mm: list[float] | None = None,
        point_mm: list[float] | None = None,
        normal: list[float] | None = None,
        extend: bool = False,
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trim_members_to_plane through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "trim_members_to_plane",
            lambda: self.adapter.trim_members_to_plane(
                member_points_mm, face_point_mm, point_mm, normal, extend, gap_mm
            ),
            input_dict={
                "member_points_mm": member_points_mm,
                "face_point_mm": face_point_mm,
                "point_mm": point_mm,
                "normal": normal,
                "extend": extend,
                "gap_mm": gap_mm,
            },
        )

    async def miter_corner(
        self,
        sketch_name: str,
        segments: list[str],
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run miter_corner through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "miter_corner",
            lambda: self.adapter.miter_corner(sketch_name, segments, gap_mm),
            input_dict={
                "sketch_name": sketch_name,
                "segments": segments,
                "gap_mm": gap_mm,
            },
        )

    async def get_component_mass_properties(
        self, components: list[str] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """get_component_mass_properties through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_component_mass_properties",
            lambda: self.adapter.get_component_mass_properties(components),
            input_dict={"components": components},
            error_results_are_failures=False,
        )

    async def override_mass_properties(
        self,
        mass_kg: float | None = None,
        center_of_mass_mm: list[float] | None = None,
        clear: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """override_mass_properties through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "override_mass_properties",
            lambda: self.adapter.override_mass_properties(
                mass_kg, center_of_mass_mm, clear
            ),
            input_dict={
                "mass_kg": mass_kg,
                "center_of_mass_mm": center_of_mass_mm,
                "clear": clear,
            },
            error_results_are_failures=False,
        )

    async def add_bounding_box(
        self,
        plane: str | None = None,
        include_hidden_bodies: bool = False,
        include_surfaces: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_bounding_box through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_bounding_box",
            lambda: self.adapter.add_bounding_box(
                plane, include_hidden_bodies, include_surfaces
            ),
            input_dict={
                "plane": plane,
                "include_hidden_bodies": include_hidden_bodies,
                "include_surfaces": include_surfaces,
            },
            error_results_are_failures=False,
        )

    async def set_model_section(
        self, plane: str, offset_mm: float = 0.0, reverse: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """set_model_section through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_model_section",
            lambda: self.adapter.set_model_section(plane, offset_mm, reverse),
            input_dict={"plane": plane, "offset_mm": offset_mm, "reverse": reverse},
            error_results_are_failures=False,
        )

    async def clear_model_section(self) -> AdapterResult[dict[str, Any]]:
        """clear_model_section through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "clear_model_section",
            lambda: self.adapter.clear_model_section(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def set_view(
        self,
        orientation: str | None = None,
        zoom_to_fit: bool = True,
        display_mode: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_view",
            lambda: self.adapter.set_view(orientation, zoom_to_fit, display_mode),
            input_dict={
                "orientation": orientation,
                "zoom_to_fit": zoom_to_fit,
                "display_mode": display_mode,
            },
            error_results_are_failures=False,
        )

    async def get_view(self) -> AdapterResult[dict[str, Any]]:
        """get_view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_view",
            lambda: self.adapter.get_view(),
            input_dict={},
            error_results_are_failures=False,
        )

    async def get_body_mass_properties(
        self,
        body_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_body_mass_properties through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_body_mass_properties",
            lambda: self.adapter.get_body_mass_properties(body_points_mm),
            input_dict={"body_points_mm": body_points_mm},
        )

    async def create_extruded_surface(
        self,
        sketch_name: str,
        depth_mm: float,
        end_condition: str = "blind",
        reverse: bool = False,
        depth2_mm: float | None = None,
        cap_ends: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_extruded_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_extruded_surface",
            lambda: self.adapter.create_extruded_surface(
                sketch_name, depth_mm, end_condition, reverse, depth2_mm, cap_ends
            ),
            input_dict={
                "sketch_name": sketch_name,
                "depth_mm": depth_mm,
                "end_condition": end_condition,
                "reverse": reverse,
                "depth2_mm": depth2_mm,
                "cap_ends": cap_ends,
            },
        )

    async def create_revolved_surface(
        self,
        sketch_name: str,
        angle_deg: float = 360.0,
        reverse: bool = False,
        mid_plane: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_revolved_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_revolved_surface",
            lambda: self.adapter.create_revolved_surface(
                sketch_name, angle_deg, reverse, mid_plane
            ),
            input_dict={
                "sketch_name": sketch_name,
                "angle_deg": angle_deg,
                "reverse": reverse,
                "mid_plane": mid_plane,
            },
        )

    async def create_planar_surface(
        self,
        sketch_name: str | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_planar_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_planar_surface",
            lambda: self.adapter.create_planar_surface(sketch_name, edge_points_mm),
            input_dict={"sketch_name": sketch_name, "edge_points_mm": edge_points_mm},
        )

    async def create_lofted_surface(
        self,
        profiles: list[str],
        guide_curves: list[str] | None = None,
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_lofted_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_lofted_surface",
            lambda: self.adapter.create_lofted_surface(profiles, guide_curves, closed),
            input_dict={
                "profiles": profiles,
                "guide_curves": guide_curves,
                "closed": closed,
            },
        )

    async def create_boundary_boss(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_boss through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_boundary_boss",
            lambda: self.adapter.create_boundary_boss(direction1, direction2),
            input_dict={
                "direction1": direction1,
                "direction2": direction2,
            },
        )

    async def create_boundary_cut(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_cut through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_boundary_cut",
            lambda: self.adapter.create_boundary_cut(direction1, direction2),
            input_dict={
                "direction1": direction1,
                "direction2": direction2,
            },
        )

    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_boundary_surface",
            lambda: self.adapter.create_boundary_surface(
                direction1, direction2, end_conditions
            ),
            input_dict={
                "direction1": direction1,
                "direction2": direction2,
                "end_conditions": end_conditions,
            },
        )

    async def create_curve_through_points(
        self,
        points_mm: list[list[float]],
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_curve_through_points through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_curve_through_points",
            lambda: self.adapter.create_curve_through_points(points_mm, closed),
            input_dict={"points_mm": points_mm, "closed": closed},
        )

    async def create_projected_curve(
        self,
        sketch_name: str,
        onto_sketch: str | None = None,
        face_points_mm: list[list[float]] | None = None,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_projected_curve through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_projected_curve",
            lambda: self.adapter.create_projected_curve(
                sketch_name, onto_sketch, face_points_mm, reverse
            ),
            input_dict={
                "sketch_name": sketch_name,
                "onto_sketch": onto_sketch,
                "face_points_mm": face_points_mm,
                "reverse": reverse,
            },
        )

    async def create_composite_curve(
        self,
        sketch_names: list[str] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_composite_curve through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_composite_curve",
            lambda: self.adapter.create_composite_curve(sketch_names, edge_points_mm),
            input_dict={"sketch_names": sketch_names, "edge_points_mm": edge_points_mm},
        )

    async def create_helix(
        self,
        sketch_name: str,
        defined_by: str = "pitch_and_revolutions",
        height_mm: float | None = None,
        pitch_mm: float | None = None,
        revolutions: float | None = None,
        clockwise: bool = False,
        reverse: bool = False,
        start_angle_deg: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_helix through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_helix",
            lambda: self.adapter.create_helix(
                sketch_name,
                defined_by,
                height_mm,
                pitch_mm,
                revolutions,
                clockwise,
                reverse,
                start_angle_deg,
            ),
            input_dict={
                "sketch_name": sketch_name,
                "defined_by": defined_by,
                "height_mm": height_mm,
                "pitch_mm": pitch_mm,
                "revolutions": revolutions,
                "clockwise": clockwise,
                "reverse": reverse,
                "start_angle_deg": start_angle_deg,
            },
        )

    async def list_surface_bodies(
        self,
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_surface_bodies through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_surface_bodies",
            lambda: self.adapter.list_surface_bodies(),
            input_dict={},
        )

    async def knit_surfaces(
        self,
        surface_names: list[str],
        create_solid: bool = False,
        merge_entities: bool = True,
        gap_tolerance_mm: float = 0.0025,
    ) -> AdapterResult[dict[str, Any]]:
        """Run knit_surfaces through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "knit_surfaces",
            lambda: self.adapter.knit_surfaces(
                surface_names, create_solid, merge_entities, gap_tolerance_mm
            ),
            input_dict={
                "surface_names": surface_names,
                "create_solid": create_solid,
                "merge_entities": merge_entities,
                "gap_tolerance_mm": gap_tolerance_mm,
            },
        )

    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_filled_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_filled_surface",
            lambda: self.adapter.create_filled_surface(
                edge_points_mm, curvature_control, optimize_surface
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "curvature_control": curvature_control,
                "optimize_surface": optimize_surface,
            },
        )

    async def thicken_surface(
        self,
        surface_name: str,
        thickness_mm: float,
        side: str = "side1",
        fill_volume: bool = False,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run thicken_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "thicken_surface",
            lambda: self.adapter.thicken_surface(
                surface_name, thickness_mm, side, fill_volume, merge_result
            ),
            input_dict={
                "surface_name": surface_name,
                "thickness_mm": thickness_mm,
                "side": side,
                "fill_volume": fill_volume,
                "merge_result": merge_result,
            },
        )

    async def trim_surface(
        self,
        pieces_mm: list[list[float]],
        trim_tool: str | None = None,
        mutual_surfaces: list[str] | None = None,
        keep_pieces: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trim_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "trim_surface",
            lambda: self.adapter.trim_surface(
                pieces_mm, trim_tool, mutual_surfaces, keep_pieces
            ),
            input_dict={
                "pieces_mm": pieces_mm,
                "trim_tool": trim_tool,
                "mutual_surfaces": mutual_surfaces,
                "keep_pieces": keep_pieces,
            },
        )

    async def untrim_surface(
        self,
        face_point_mm: list[float],
        edges: str = "all",
        distance_pct: float = 0.0,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run untrim_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "untrim_surface",
            lambda: self.adapter.untrim_surface(
                face_point_mm, edges, distance_pct, merge_result
            ),
            input_dict={
                "face_point_mm": face_point_mm,
                "edges": edges,
                "distance_pct": distance_pct,
                "merge_result": merge_result,
            },
        )

    async def extend_surface(
        self,
        distance_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face_point_mm: list[float] | None = None,
        extend_type: str = "same_surface",
    ) -> AdapterResult[dict[str, Any]]:
        """Run extend_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "extend_surface",
            lambda: self.adapter.extend_surface(
                distance_mm, edge_points_mm, face_point_mm, extend_type
            ),
            input_dict={
                "distance_mm": distance_mm,
                "edge_points_mm": edge_points_mm,
                "face_point_mm": face_point_mm,
                "extend_type": extend_type,
            },
        )

    async def offset_surface(
        self,
        face_points_mm: list[list[float]],
        distance_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run offset_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "offset_surface",
            lambda: self.adapter.offset_surface(face_points_mm, distance_mm, reverse),
            input_dict={
                "face_points_mm": face_points_mm,
                "distance_mm": distance_mm,
                "reverse": reverse,
            },
        )

    async def move_face(
        self,
        face_points_mm: list[list[float]],
        move_type: str = "offset",
        distance_mm: float | None = None,
        translate_mm: list[float] | None = None,
        origin_mm: list[float] | None = None,
        angles_deg: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run move_face through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "move_face",
            lambda: self.adapter.move_face(
                face_points_mm,
                move_type,
                distance_mm,
                translate_mm,
                origin_mm,
                angles_deg,
            ),
            input_dict={
                "face_points_mm": face_points_mm,
                "move_type": move_type,
                "distance_mm": distance_mm,
                "translate_mm": translate_mm,
                "origin_mm": origin_mm,
                "angles_deg": angles_deg,
            },
        )

    async def delete_face(
        self,
        face_points_mm: list[list[float]],
        mode: str = "delete",
    ) -> AdapterResult[dict[str, Any]]:
        """Run delete_face through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_face",
            lambda: self.adapter.delete_face(face_points_mm, mode),
            input_dict={"face_points_mm": face_points_mm, "mode": mode},
        )

    async def cut_with_surface(
        self,
        surface_name: str,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run cut_with_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "cut_with_surface",
            lambda: self.adapter.cut_with_surface(surface_name, flip),
            input_dict={"surface_name": surface_name, "flip": flip},
        )

    async def create_swept_surface(
        self,
        profile: str,
        path: str,
        guide_curves: list[str] | None = None,
        guide_edge_points_mm: list[list[float]] | None = None,
        orientation: str = "follow_path",
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_swept_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_swept_surface",
            lambda: self.adapter.create_swept_surface(
                profile, path, guide_curves, guide_edge_points_mm, orientation
            ),
            input_dict={
                "profile": profile,
                "path": path,
                "guide_curves": guide_curves,
                "guide_edge_points_mm": guide_edge_points_mm,
                "orientation": orientation,
            },
        )

    async def add_surface_fillet(
        self,
        radius_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face1_points_mm: list[list[float]] | None = None,
        face2_points_mm: list[list[float]] | None = None,
        side_point_mm: list[float] | None = None,
        profile: str = "circular",
        rho: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_surface_fillet through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_surface_fillet",
            lambda: self.adapter.add_surface_fillet(
                radius_mm,
                edge_points_mm,
                face1_points_mm,
                face2_points_mm,
                side_point_mm,
                profile,
                rho,
            ),
            input_dict={
                "radius_mm": radius_mm,
                "edge_points_mm": edge_points_mm,
                "face1_points_mm": face1_points_mm,
                "face2_points_mm": face2_points_mm,
                "side_point_mm": side_point_mm,
                "profile": profile,
                "rho": rho,
            },
        )

    async def list_edges(
        self,
        body: str | None = None,
        open_only: bool = False,
        samples: int = 0,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_edges through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "list_edges",
            lambda: self.adapter.list_edges(body, open_only, samples, limit),
            input_dict={
                "body": body,
                "open_only": open_only,
                "samples": samples,
                "limit": limit,
            },
        )

    async def mirror_surface(
        self,
        surface_names: list[str],
        mirror_plane: str,
        knit: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run mirror_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "mirror_surface",
            lambda: self.adapter.mirror_surface(surface_names, mirror_plane, knit),
            input_dict={
                "surface_names": surface_names,
                "mirror_plane": mirror_plane,
                "knit": knit,
            },
        )

    async def trace_sketch_picture(
        self,
        sketch_name: str,
        side: str = "bottom",
        threshold: int = 600,
        pixel_box: list[int] | None = None,
        max_points: int = 60,
        picture_index: int = 0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trace_sketch_picture through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "trace_sketch_picture",
            lambda: self.adapter.trace_sketch_picture(
                sketch_name, side, threshold, pixel_box, max_points, picture_index
            ),
            input_dict={
                "sketch_name": sketch_name,
                "side": side,
                "threshold": threshold,
                "pixel_box": pixel_box,
                "max_points": max_points,
                "picture_index": picture_index,
            },
        )

    async def get_sketch_geometry(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_sketch_geometry through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "get_sketch_geometry",
            lambda: self.adapter.get_sketch_geometry(sketch_name),
            input_dict={"sketch_name": sketch_name},
        )

    async def create_ruled_surface(
        self,
        edge_points_mm: list[list[float]],
        ruled_type: str,
        distance_mm: float,
        reference_plane: str | None = None,
        angle_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_ruled_surface through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_ruled_surface",
            lambda: self.adapter.create_ruled_surface(
                edge_points_mm,
                ruled_type,
                distance_mm,
                reference_plane,
                angle_deg,
                flip,
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "ruled_type": ruled_type,
                "distance_mm": distance_mm,
                "reference_plane": reference_plane,
                "angle_deg": angle_deg,
                "flip": flip,
            },
        )

    async def delete_hole(
        self,
        edge_points_mm: list[list[float]],
    ) -> AdapterResult[dict[str, Any]]:
        """Run delete_hole through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "delete_hole",
            lambda: self.adapter.delete_hole(edge_points_mm),
            input_dict={"edge_points_mm": edge_points_mm},
        )

    async def measure_cavity_volume(
        self,
        level_mm: float,
        axis: str = "y",
    ) -> AdapterResult[dict[str, Any]]:
        """Run measure_cavity_volume through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "measure_cavity_volume",
            lambda: self.adapter.measure_cavity_volume(level_mm, axis),
            input_dict={"level_mm": level_mm, "axis": axis},
        )

    async def add_unfold(
        self,
        fixed_face_point_mm: list[float],
        bend_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_unfold through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_unfold",
            lambda: self.adapter.add_unfold(fixed_face_point_mm, bend_points_mm),
            input_dict={
                "fixed_face_point_mm": fixed_face_point_mm,
                "bend_points_mm": bend_points_mm,
            },
        )

    async def add_fold(
        self,
        fixed_face_point_mm: list[float],
        bend_names: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_fold through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_fold",
            lambda: self.adapter.add_fold(fixed_face_point_mm, bend_names),
            input_dict={
                "fixed_face_point_mm": fixed_face_point_mm,
                "bend_names": bend_names,
            },
        )

    async def convert_to_sheet_metal(
        self,
        fixed_face_point_mm: list[float],
        thickness_mm: float,
        bend_radius_mm: float,
        bend_edge_points_mm: list[list[float]],
        reverse_thickness: bool = False,
        rip_gap_mm: float = 0.1,
        corner_type: str = "open_butt",
        overlap_ratio: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run convert_to_sheet_metal through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "convert_to_sheet_metal",
            lambda: self.adapter.convert_to_sheet_metal(
                fixed_face_point_mm,
                thickness_mm,
                bend_radius_mm,
                bend_edge_points_mm,
                reverse_thickness,
                rip_gap_mm,
                corner_type,
                overlap_ratio,
            ),
            input_dict={
                "fixed_face_point_mm": fixed_face_point_mm,
                "thickness_mm": thickness_mm,
                "bend_radius_mm": bend_radius_mm,
                "bend_edge_points_mm": bend_edge_points_mm,
                "reverse_thickness": reverse_thickness,
                "rip_gap_mm": rip_gap_mm,
                "corner_type": corner_type,
                "overlap_ratio": overlap_ratio,
            },
        )

    async def insert_forming_tool(
        self,
        tool: str,
        face_point_mm: list[float],
        rotation_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run insert_forming_tool through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "insert_forming_tool",
            lambda: self.adapter.insert_forming_tool(
                tool, face_point_mm, rotation_deg, flip
            ),
            input_dict={
                "tool": tool,
                "face_point_mm": face_point_mm,
                "rotation_deg": rotation_deg,
                "flip": flip,
            },
        )

    async def pattern_forming_tool(
        self,
        feature_name: str,
        direction: list[float],
        spacing_mm: float,
        count: int,
    ) -> AdapterResult[dict[str, Any]]:
        """Run pattern_forming_tool through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "pattern_forming_tool",
            lambda: self.adapter.pattern_forming_tool(
                feature_name, direction, spacing_mm, count
            ),
            input_dict={
                "feature_name": feature_name,
                "direction": direction,
                "spacing_mm": spacing_mm,
                "count": count,
            },
        )

    async def edit_flange_profile(
        self,
        feature_name: str,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
        length_mm: float | None = None,
        profile_mm: list[list[float]] | None = None,
        relief_type: str | None = None,
        relief_width_mm: float | None = None,
        relief_depth_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run edit_flange_profile through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "edit_flange_profile",
            lambda: self.adapter.edit_flange_profile(
                feature_name,
                start_offset_mm,
                end_offset_mm,
                length_mm,
                profile_mm,
                relief_type,
                relief_width_mm,
                relief_depth_mm,
            ),
            input_dict={
                "feature_name": feature_name,
                "start_offset_mm": start_offset_mm,
                "end_offset_mm": end_offset_mm,
                "length_mm": length_mm,
                "profile_mm": profile_mm,
                "relief_type": relief_type,
                "relief_width_mm": relief_width_mm,
                "relief_depth_mm": relief_depth_mm,
            },
        )

    async def set_bend_radius(
        self,
        feature_name: str,
        radius_mm: float,
        bend_calculation: str | None = None,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run set_bend_radius through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_bend_radius",
            lambda: self.adapter.set_bend_radius(
                feature_name,
                radius_mm,
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            ),
            input_dict={
                "feature_name": feature_name,
                "radius_mm": radius_mm,
                "bend_calculation": bend_calculation,
                "k_factor": k_factor,
                "bend_allowance_mm": bend_allowance_mm,
                "bend_deduction_mm": bend_deduction_mm,
                "bend_table_path": bend_table_path,
            },
        )

    async def apply_gauge_table(
        self,
        gauge_table_path: str,
        gauge: str,
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run apply_gauge_table through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "apply_gauge_table",
            lambda: self.adapter.apply_gauge_table(
                gauge_table_path, gauge, bend_radius_mm
            ),
            input_dict={
                "gauge_table_path": gauge_table_path,
                "gauge": gauge,
                "bend_radius_mm": bend_radius_mm,
            },
        )

    async def check_flat_pattern(self) -> AdapterResult[dict[str, Any]]:
        """Run check_flat_pattern through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "check_flat_pattern", self.adapter.check_flat_pattern
        )

    async def insert_model_dimensions(
        self,
        view_name: str | None = None,
        include_hole_wizard: bool = True,
        features: list[str] | None = None,
        marked_only: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Bring model dimensions into drawing views through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "insert_model_dimensions",
            lambda: self.adapter.insert_model_dimensions(
                view_name, include_hole_wizard, features, marked_only
            ),
            input_dict={
                "view_name": view_name,
                "include_hole_wizard": include_hole_wizard,
                "features": features,
                "marked_only": marked_only,
            },
        )

    async def arrange_dimensions(
        self,
        view_name: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Move drawing dimensions so none overlaps, then verify through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "arrange_dimensions",
            lambda: self.adapter.arrange_dimensions(view_name),
            input_dict={"view_name": view_name},
        )

    async def insert_bom_table(
        self,
        view_name: str,
        template_path: str | None = None,
        bom_type: str = "top_level_only",
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a BOM table anchored to an assembly drawing view through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "insert_bom_table",
            lambda: self.adapter.insert_bom_table(
                view_name, template_path, bom_type, x_mm, y_mm
            ),
            input_dict={
                "view_name": view_name,
                "template_path": template_path,
                "bom_type": bom_type,
                "x_mm": x_mm,
                "y_mm": y_mm,
            },
        )

    async def set_sheet_scale(
        self,
        numerator: float,
        denominator: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Set the active drawing sheet's scale through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "set_sheet_scale",
            lambda: self.adapter.set_sheet_scale(numerator, denominator),
            input_dict={"numerator": numerator, "denominator": denominator},
        )

    async def add_gtol(
        self,
        characteristic: str,
        tolerance: float,
        x_mm: float,
        y_mm: float,
        diameter_zone: bool = False,
        material_condition: str = "none",
        datums: list[str] | None = None,
        attach_at_mm: tuple[float, float] | None = None,
        dimension: tuple[str, str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a GD&T feature control frame through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_gtol",
            lambda: self.adapter.add_gtol(
                characteristic,
                tolerance,
                x_mm,
                y_mm,
                diameter_zone,
                material_condition,
                datums,
                attach_at_mm,
                dimension,
            ),
            input_dict={
                "characteristic": characteristic,
                "tolerance": tolerance,
                "x_mm": x_mm,
                "y_mm": y_mm,
                "diameter_zone": diameter_zone,
                "material_condition": material_condition,
                "datums": datums,
                "attach_at_mm": attach_at_mm,
                "dimension": dimension,
            },
        )

    async def add_datum_tag(
        self,
        label: str,
        attach_at_mm: tuple[float, float],
        x_mm: float,
        y_mm: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a datum feature symbol through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "add_datum_tag",
            lambda: self.adapter.add_datum_tag(label, attach_at_mm, x_mm, y_mm),
            input_dict={
                "label": label,
                "attach_at_mm": attach_at_mm,
                "x_mm": x_mm,
                "y_mm": y_mm,
            },
        )

    async def create_standard_drawing(
        self,
        model_path: str,
        output_dir: str | None = None,
        title: str | None = None,
        subtitle: str | None = None,
        drawing_number: str | None = None,
        author: str = "",
        revision: str = "A",
        company: str = "",
        drawn_date: str | None = None,
        notes: list[str] | None = None,
        include_isometric: bool = True,
        write_model_properties: bool = True,
        title_block_text_height_mm: float | None = None,
        include_bom: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a complete standard A3 drawing through circuit breaker."""
        return await self._execute_with_circuit_breaker(
            "create_standard_drawing",
            lambda: self.adapter.create_standard_drawing(
                model_path,
                output_dir,
                title,
                subtitle,
                drawing_number,
                author,
                revision,
                company,
                drawn_date,
                notes,
                include_isometric,
                write_model_properties,
                title_block_text_height_mm,
                include_bom,
            ),
            input_dict={
                "model_path": model_path,
                "output_dir": output_dir,
                "title": title,
                "subtitle": subtitle,
                "drawing_number": drawing_number,
                "author": author,
                "revision": revision,
                "company": company,
                "drawn_date": drawn_date,
                "notes": notes,
                "include_isometric": include_isometric,
                "write_model_properties": write_model_properties,
                "title_block_text_height_mm": title_block_text_height_mm,
                "include_bom": include_bom,
            },
        )


class CircuitBreaker:
    """Legacy standalone circuit breaker class expected by tests.

    Args:
        failure_threshold (int): The failure threshold value. Defaults to 5.
        recovery_timeout (float): The recovery timeout value. Defaults to 60.0.
        expected_exception (type[Exception]): The expected exception value. Defaults to
                                              Exception.

    Attributes:
        expected_exception (Any): The expected exception value.
        failure_count (Any): The failure count value.
        failure_threshold (Any): The failure threshold value.
        last_failure_time (Any): The last failure time value.
        recovery_timeout (Any): The recovery timeout value.
        state (Any): The state value.
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
        expected_exception: type[Exception] = Exception,
    ) -> None:
        """Initialize the circuit breaker.

        Args:
            failure_threshold (int): The failure threshold value. Defaults to 5.
            recovery_timeout (float): The recovery timeout value. Defaults to 60.0.
            expected_exception (type[Exception]): The expected exception value. Defaults to
                                                  Exception.

        Returns:
            None: None.
        """
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_failure_time = 0.0

    async def call(self, operation: Callable[[], object | Awaitable[object]]) -> object:
        """Provide call support for the circuit breaker.

        Args:
            operation (Callable[[], object | Awaitable[object]]): Callable object executed by
                                                                  the helper.

        Returns:
            object: The result produced by the operation.

        Raises:
            Exception: Circuit breaker is open.
        """
        if self.state == CircuitState.OPEN:
            if time.time() - self.last_failure_time < self.recovery_timeout:
                raise Exception("Circuit breaker is open")
            self.state = CircuitState.HALF_OPEN

        try:
            result = operation()
            if asyncio.iscoroutine(result):
                result = await result
            self.state = CircuitState.CLOSED
            self.failure_count = 0
            return result
        except self.expected_exception:
            self.failure_count += 1
            self.last_failure_time = time.time()
            if self.failure_count >= self.failure_threshold:
                self.state = CircuitState.OPEN
            raise
