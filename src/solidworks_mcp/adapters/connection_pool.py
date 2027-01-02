"""Connection pool adapter over several adapters of the same kind.

The server does not use it: it has one connection to one SolidWorks, and
``AdapterFactory`` refuses ``enable_connection_pooling`` for it. A pool only
helps when ``adapter_factory`` makes independent adapters.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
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

T = TypeVar("T")


class ConnectionPoolAdapter(SolidWorksAdapter):
    """Connection pool wrapper for SolidWorks adapters.

    Args:
        adapter_factory (Callable[[], SolidWorksAdapter] | None): Factory callable used to
                                                                  create adapter instances.
                                                                  Defaults to None.
        pool_size (int): Number of adapters to maintain in the pool. Defaults to 3.
        max_retries (int): Maximum number of retry attempts. Defaults to 3.
        create_connection (Callable[[], SolidWorksAdapter] | None): Factory callable used to
                                                                    create a connection.
                                                                    Defaults to None.
        max_size (int | None): Maximum number of items allowed in the pool. Defaults to
                               None.
        timeout (float | None): Maximum time to wait in seconds. Defaults to None.
        config (dict[str, object] | None): Configuration values for the operation. Defaults
                                           to None.

    Attributes:
        _lock (Any): The lock value.
        adapter_factory (Any): The adapter factory value.
        max_retries (Any): The max retries value.
        pool_initialized (Any): The pool initialized value.
        pool_size (Any): The pool size value.
        timeout (Any): The timeout value.
    """

    def __init__(
        self,
        adapter_factory: Callable[[], SolidWorksAdapter] | None = None,
        pool_size: int = 3,
        max_retries: int = 3,
        create_connection: Callable[[], SolidWorksAdapter] | None = None,
        max_size: int | None = None,
        timeout: float | None = None,
        config: dict[str, object] | None = None,
    ) -> None:
        """Initialize the connection pool adapter.

        Args:
            adapter_factory (Callable[[], SolidWorksAdapter] | None): Factory callable used to
                                                                      create adapter instances.
                                                                      Defaults to None.
            pool_size (int): Number of adapters to maintain in the pool. Defaults to 3.
            max_retries (int): Maximum number of retry attempts. Defaults to 3.
            create_connection (Callable[[], SolidWorksAdapter] | None): Factory callable used to
                                                                        create a connection.
                                                                        Defaults to None.
            max_size (int | None): Maximum number of items allowed in the pool. Defaults to
                                   None.
            timeout (float | None): Maximum time to wait in seconds. Defaults to None.
            config (dict[str, object] | None): Configuration values for the operation. Defaults
                                               to None.

        Returns:
            None: None.
        """
        if adapter_factory is None and create_connection is not None:
            adapter_factory = create_connection
        if max_size is not None:
            pool_size = max_size
        if adapter_factory is None:
            from .mock_adapter import MockSolidWorksAdapter

            def adapter_factory() -> MockSolidWorksAdapter:
                """Provide adapter factory support for the connection pool adapter.

                Returns:
                    MockSolidWorksAdapter: The result produced by the operation.
                """

                return MockSolidWorksAdapter(config or {})

        super().__init__(config)
        self.adapter_factory = adapter_factory
        self.pool_size = pool_size
        self.max_retries = max_retries

        self.pool: list[SolidWorksAdapter] = []
        self.available_adapters: asyncio.Queue[SolidWorksAdapter] = asyncio.Queue()
        self.pool_initialized = False
        self._lock = asyncio.Lock()
        self.timeout = timeout if timeout is not None else 30.0

    async def _attempt_async(
        self, operation: Callable[[], Awaitable[T]], default: T | None = None
    ) -> T | None:
        """Run an async operation and return default on failure.

        Args:
            operation (Callable[[], Awaitable[T]]): Callable object executed by the helper.
            default (T | None): Fallback value returned when the operation fails. Defaults to
                                None.

        Returns:
            T | None: The result produced by the operation.
        """
        try:
            return await operation()
        except Exception:
            return default

    async def _attempt_async_with_error(
        self, operation: Callable[[], Awaitable[T]]
    ) -> tuple[T | None, Exception | None]:
        """Run an async operation and return (result, error).

        Args:
            operation (Callable[[], Awaitable[T]]): Callable object executed by the helper.

        Returns:
            tuple[T | None, Exception | None]: A tuple containing the resulting values.
        """
        try:
            return await operation(), None
        except Exception as exc:
            return None, exc

    def _attempt_sync(
        self, operation: Callable[[], T], default: T | None = None
    ) -> T | None:
        """Run a sync operation and return default on failure.

        Args:
            operation (Callable[[], T]): Callable object executed by the helper.
            default (T | None): Fallback value returned when the operation fails. Defaults to
                                None.

        Returns:
            T | None: The result produced by the operation.
        """
        try:
            return operation()
        except Exception:
            return default

    async def _invoke_with_optional_args(
        self,
        adapter: SolidWorksAdapter,
        method_name: str,
        *args: object,
    ) -> object:
        """Invoke adapter method with args, retrying without args on signature mismatch.

        Args:
            adapter (SolidWorksAdapter): Adapter instance used for the operation.
            method_name (str): Name of the method to invoke.
            *args (object): Additional positional arguments forwarded to the call.

        Returns:
            object: The result produced by the operation.
        """
        method = getattr(adapter, method_name)
        try:
            return await method(*args)
        except TypeError:
            return await method()

    async def _replace_failed_adapter(self) -> Exception | None:
        """Create, connect, and return a replacement adapter.

        Returns None on success, or the captured exception on failure.

        Returns:
            Exception | None: The result produced by the operation.
        """
        try:
            new_adapter = self.adapter_factory()
            await new_adapter.connect()
            await self._return_adapter(new_adapter)
            return None
        except Exception as exc:
            return exc

    @property
    def size(self) -> int:
        """Provide size support for the connection pool adapter.

        Returns:
            int: The computed numeric result.
        """
        return len(self.pool)

    @property
    def active_connections(self) -> int:
        """Provide active connections support for the connection pool adapter.

        Returns:
            int: The computed numeric result.
        """
        return max(0, len(self.pool) - self.available_adapters.qsize())

    async def acquire(self) -> SolidWorksAdapter:
        """Provide acquire support for the connection pool adapter.

        Returns:
            SolidWorksAdapter: The result produced by the operation.
        """
        return await self._get_adapter(timeout=self.timeout)

    async def release(self, adapter: SolidWorksAdapter) -> None:
        """Provide release support for the connection pool adapter.

        Args:
            adapter (SolidWorksAdapter): Adapter instance used for the operation.

        Returns:
            None: None.
        """
        await self._return_adapter(adapter)

    async def cleanup(self) -> None:
        """Provide cleanup support for the connection pool adapter.

        Returns:
            None: None.
        """
        await self.disconnect()

    async def _initialize_pool(self) -> None:
        """Initialize the connection pool.

        Returns:
            None: None.
        """
        if self.pool_initialized:
            return

        async with self._lock:
            if self.pool_initialized:
                return  # type: ignore[unreachable]  # double-check locking pattern

            logger.info(f"Initializing connection pool with {self.pool_size} adapters")

            for i in range(self.pool_size):
                try:
                    adapter = self.adapter_factory()
                    await adapter.connect()
                    self.pool.append(adapter)
                    await self.available_adapters.put(adapter)
                    logger.debug(f"Initialized adapter {i + 1}/{self.pool_size}")
                except Exception as e:
                    logger.warning(f"Failed to initialize adapter {i + 1}: {e}")

            self.pool_initialized = True
            logger.info(f"Connection pool initialized with {len(self.pool)} adapters")

    async def _get_adapter(self, timeout: float = 30.0) -> SolidWorksAdapter:
        """Get an available adapter from the pool.

        Args:
            timeout (float): Maximum time to wait in seconds. Defaults to 30.0.

        Returns:
            SolidWorksAdapter: The result produced by the operation.

        Raises:
            Exception: If the operation cannot be completed.
        """
        await self._initialize_pool()

        try:
            adapter = await asyncio.wait_for(
                self.available_adapters.get(), timeout=timeout
            )
            return adapter
        except TimeoutError as err:
            raise Exception(f"No adapter available within {timeout} seconds") from err

    async def _return_adapter(self, adapter: SolidWorksAdapter) -> None:
        """Return an adapter to the pool.

        Args:
            adapter (SolidWorksAdapter): Adapter instance used for the operation.

        Returns:
            None: None.
        """
        await self.available_adapters.put(adapter)

    async def _execute_with_pool(
        self,
        operation_name: str,
        operation: Callable[[SolidWorksAdapter], Awaitable[AdapterResult[T]]],
    ) -> AdapterResult[T]:
        """Build internal execute with pool.

        Args:
            operation_name (str): The operation name value.
            operation (Callable[[SolidWorksAdapter], Awaitable[AdapterResult[T]]]): Callable
                                                                                    object
                                                                                    executed by
                                                                                    the helper.

        Returns:
            AdapterResult[T]: The result produced by the operation.
        """
        retries = 0
        last_error = None

        while retries <= self.max_retries:
            adapter = None
            try:
                adapter = await self._get_adapter()
                result = await operation(adapter)

                # Return adapter to pool
                await self._return_adapter(adapter)

                return result

            except Exception as e:
                last_error = e
                retries += 1

                logger.warning(
                    f"Operation {operation_name} failed (attempt {retries}): {e}"
                )

                if adapter:
                    # Don't return failed adapter to pool, create a new one
                    from .base import SolidWorksAdapter

                    typed_adapter: SolidWorksAdapter = adapter
                    await self._attempt_async(lambda a=typed_adapter: a.disconnect())  # type: ignore[misc]

                    replacement_error = await self._attempt_async(
                        self._replace_failed_adapter
                    )
                    if replacement_error is not None:
                        logger.error(
                            f"Failed to create replacement adapter: {replacement_error}"
                        )

                if retries <= self.max_retries:
                    await asyncio.sleep(1.0 * retries)  # Exponential backoff

        # All retries exhausted
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=f"Operation {operation_name} failed after {self.max_retries} retries: {last_error}",
        )

    async def reset_circuit_breakers(
        self, operation: str | None = None
    ) -> AdapterResult[dict[str, list[str]]]:
        """Reset the circuit breakers of the pooled adapters.

        Every slot may hold the same breaker-wrapped adapter, so each one is
        reset once.

        Args:
            operation: The operation to reset; ``None`` resets every one.

        Returns:
            AdapterResult[dict[str, list[str]]]: ``reset``, the operations that were open.
        """
        was_open: set[str] = set()
        unique = {id(adapter): adapter for adapter in self.pool}
        for adapter in unique.values():
            reset = getattr(adapter, "reset_circuit_breakers", None)
            if reset is not None:
                result = await reset(operation)
                was_open.update((result.data or {}).get("reset", []))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"reset": sorted(was_open)}
        )

    # Adapter interface implementation

    async def connect(self) -> None:
        """Initialize the connection pool.

        Returns:
            None: None.
        """
        await self._initialize_pool()

    async def disconnect(self) -> None:
        """Disconnect all adapters in the pool.

        Returns:
            None: None.
        """
        for adapter in self.pool:
            from .base import SolidWorksAdapter

            typed_adapter: SolidWorksAdapter = adapter
            _, error = await self._attempt_async_with_error(
                lambda a=typed_adapter: a.disconnect()  # type: ignore[misc]
            )
            if error is not None:
                logger.warning(f"Error disconnecting adapter: {error}")

        self.pool.clear()

        # Clear the queue
        while not self.available_adapters.empty():
            try:
                self.available_adapters.get_nowait()
            except asyncio.QueueEmpty:
                break

        self.pool_initialized = False

    def is_connected(self) -> bool:
        """Check if pool is initialized.

        Returns:
            bool: True if connected, otherwise False.
        """
        return self.pool_initialized and len(self.pool) > 0

    async def health_check(self) -> AdapterHealth:
        """Get health status of the connection pool.

        Returns:
            AdapterHealth: The result produced by the operation.
        """
        healthy_count = 0
        total_response_time = 0

        if not self.pool_initialized:
            return AdapterHealth(
                healthy=False,
                last_check=datetime.now(),
                error_count=0,
                success_count=0,
                average_response_time=0,
                connection_status="pool_not_initialized",
                metrics={
                    "pool_size": 0,
                    "available_adapters": 0,
                    "healthy_adapters": 0,
                },
            )

        # Check health of all adapters
        for adapter in self.pool:
            from .base import SolidWorksAdapter

            typed_adapter: SolidWorksAdapter = adapter
            health = await self._attempt_async(lambda a=typed_adapter: a.health_check())  # type: ignore[misc]
            if not health:
                continue
            if health.healthy:
                healthy_count += 1
            total_response_time += health.average_response_time

        avg_response_time = total_response_time / len(self.pool) if self.pool else 0

        return AdapterHealth(
            healthy=healthy_count > 0,
            last_check=datetime.now(),
            error_count=len(self.pool) - healthy_count,
            success_count=healthy_count,
            average_response_time=avg_response_time,
            connection_status="pooled",
            metrics={
                "pool_size": len(self.pool),
                "available_adapters": self.available_adapters.qsize(),
                "healthy_adapters": healthy_count,
            },
        )

    # Model operations

    async def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Open model using pool.

        Args:
            file_path (str): Path to the target file.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "open_model", lambda adapter: adapter.open_model(file_path)
        )

    async def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Close model using pool.

        Args:
            save (bool): The save value. Defaults to False.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "close_model", lambda adapter: adapter.close_model(save)
        )

    async def save_file(self, file_path: str | None = None) -> AdapterResult[None]:
        """Save model using pool.

        Args:
            file_path (str | None): Path to the target file. Defaults to None.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "save_file", lambda adapter: adapter.save_file(file_path)
        )

    async def create_part(
        self,
        name: str | None = None,
        units: str | None = None,
        template: str | None = None,
    ) -> AdapterResult[SolidWorksModel]:
        """Create part using pool.

        Args:
            name (str | None): The name value. Defaults to None.
            units (str | None): The units value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """

        async def _op(adapter: SolidWorksAdapter) -> AdapterResult[SolidWorksModel]:
            """Build internal op.

            Args:
                adapter (SolidWorksAdapter): Adapter instance used for the operation.

            Returns:
                AdapterResult[SolidWorksModel]: The result produced by the operation.
            """
            if template is not None:
                # No zero-arg retry: dropping the template would silently
                # build the document from a different one.
                return await adapter.create_part(name, units, template)
            if name is None and units is None:
                return await adapter.create_part()
            result = await self._invoke_with_optional_args(
                adapter, "create_part", name, units
            )
            return cast(AdapterResult[SolidWorksModel], result)

        return await self._execute_with_pool("create_part", _op)

    async def create_assembly(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create assembly using pool.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """

        async def _op(adapter: SolidWorksAdapter) -> AdapterResult[SolidWorksModel]:
            """Build internal op.

            Args:
                adapter (SolidWorksAdapter): Adapter instance used for the operation.

            Returns:
                AdapterResult[SolidWorksModel]: The result produced by the operation.
            """
            if template is not None:
                return await adapter.create_assembly(name, template)
            if name is None:
                return await adapter.create_assembly()
            result = await self._invoke_with_optional_args(
                adapter, "create_assembly", name
            )
            return cast(AdapterResult[SolidWorksModel], result)

        return await self._execute_with_pool("create_assembly", _op)

    async def create_drawing(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create drawing using pool.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_drawing", lambda adapter: adapter.create_drawing(name, template)
        )

    # Feature operations

    async def create_extrusion(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create extrusion using pool.

        Args:
            params (ExtrusionParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_extrusion", lambda adapter: adapter.create_extrusion(params)
        )

    async def create_cut_extrude(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create cut-extrude using pool."""
        return await self._execute_with_pool(
            "create_cut_extrude", lambda adapter: adapter.create_cut_extrude(params)
        )

    async def add_fillet(
        self, radius: float, edge_names: list[str]
    ) -> AdapterResult[SolidWorksFeature]:
        """Add fillet using pool."""
        return await self._execute_with_pool(
            "add_fillet", lambda adapter: adapter.add_fillet(radius, edge_names)
        )

    async def add_chamfer(
        self,
        distance: float,
        edge_names: list[str],
        angle: float = 45.0,
        flip: bool = False,
    ) -> AdapterResult[SolidWorksFeature]:
        """Add chamfer using pool."""
        return await self._execute_with_pool(
            "add_chamfer",
            lambda adapter: adapter.add_chamfer(distance, edge_names, angle, flip),
        )

    async def get_selected_entities(self) -> AdapterResult[list[dict[str, Any]]]:
        """Report the current UI selection using pool."""
        return await self._execute_with_pool(
            "get_selected_entities", lambda adapter: adapter.get_selected_entities()
        )

    async def select_feature(
        self, feature_name: str, append: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Select a named feature using pool."""
        return await self._execute_with_pool(
            "select_feature",
            lambda adapter: adapter.select_feature(feature_name, append),
        )

    async def select_face_edges(
        self,
        point: list[float] | None = None,
        side: str | None = None,
        plane: str | None = None,
        edge_type: str = "all",
        append: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Multi-select a face's edges using pool."""
        return await self._execute_with_pool(
            "select_face_edges",
            lambda adapter: adapter.select_face_edges(
                point, side, plane, edge_type, append
            ),
        )

    async def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = 200,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Describe the active part's faces using pool."""
        return await self._execute_with_pool(
            "list_faces",
            lambda adapter: adapter.list_faces(
                surface_type, min_area_mm2, limit, component
            ),
        )

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict[str, Any]]:
        """Resolve a list_faces face_id using pool."""
        return await self._execute_with_pool(
            "resolve_face_id", lambda adapter: adapter.resolve_face_id(face_id)
        )

    async def create_study(
        self,
        name: str,
        study_type: str = "static",
        adaptive: str = "none",
        modes: int | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a simulation study using pool."""
        return await self._execute_with_pool(
            "create_study",
            lambda adapter: adapter.create_study(name, study_type, adaptive, modes),
        )

    async def set_study_material(
        self,
        material_name: str,
        database: str | None = None,
        study: str | None = None,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a study's material using pool."""
        return await self._execute_with_pool(
            "set_study_material",
            lambda adapter: adapter.set_study_material(
                material_name, database, study, component
            ),
        )

    async def add_fixture(
        self,
        faces: list[Any],
        fixture_type: str = "fixed",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation fixture using pool."""
        return await self._execute_with_pool(
            "add_fixture",
            lambda adapter: adapter.add_fixture(faces, fixture_type, study),
        )

    async def add_contact_set(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        contact_type: str = "no_penetration",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation contact set using pool."""
        return await self._execute_with_pool(
            "add_contact_set",
            lambda adapter: adapter.add_contact_set(
                faces_a, faces_b, contact_type, study
            ),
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
        """Add a simulation bolt connector using pool."""
        return await self._execute_with_pool(
            "add_bolt_connector",
            lambda adapter: adapter.add_bolt_connector(
                head_edge,
                nut_edge,
                shank_diameter_mm,
                head_diameter_mm,
                preload_n,
                material,
                study,
            ),
        )

    async def add_pin_connector(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        keyed: bool = False,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation pin connector using pool."""
        return await self._execute_with_pool(
            "add_pin_connector",
            lambda adapter: adapter.add_pin_connector(faces_a, faces_b, keyed, study),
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
        """Add a simulation load using pool."""
        return await self._execute_with_pool(
            "add_load",
            lambda adapter: adapter.add_load(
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
        )

    async def add_thermal_load(
        self,
        faces: list[Any],
        load_type: str,
        value: float,
        ambient_c: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_thermal_load using pool."""
        return await self._execute_with_pool(
            "add_thermal_load",
            lambda adapter: adapter.add_thermal_load(
                faces, load_type, value, ambient_c, study
            ),
        )

    async def set_thermal_transient(
        self,
        total_time_s: float,
        time_step_s: float,
        initial_temperature_c: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_thermal_transient using pool."""
        return await self._execute_with_pool(
            "set_thermal_transient",
            lambda adapter: adapter.set_thermal_transient(
                total_time_s, time_step_s, initial_temperature_c, study
            ),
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
        """add_fatigue_event using pool."""
        return await self._execute_with_pool(
            "add_fatigue_event",
            lambda adapter: adapter.add_fatigue_event(
                static_study,
                cycles,
                loading,
                loading_ratio,
                scale,
                strength_reduction_factor,
                study,
            ),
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
        return await self._execute_with_pool(
            "create_route",
            lambda adapter: adapter.create_route(
                connector_path,
                points_mm,
                configuration,
                relative_to_stub,
                end_component,
            ),
        )

    async def list_routes(self) -> AdapterResult[dict[str, Any]]:
        """Read top-level electrical routes, their segments and wires."""
        return await self._execute_with_pool(
            "list_routes", lambda adapter: adapter.list_routes()
        )

    async def create_motion_study(
        self, name: str, duration_s: float, gravity: str | None = "-y"
    ) -> AdapterResult[dict[str, Any]]:
        """create_motion_study using pool."""
        return await self._execute_with_pool(
            "create_motion_study",
            lambda adapter: adapter.create_motion_study(name, duration_s, gravity),
        )

    async def add_motion_motor(
        self,
        component_name: str,
        face_point_mm: list[float],
        speed_rpm: float | None = None,
        study: str | None = None,
        profile: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_motor using pool."""
        return await self._execute_with_pool(
            "add_motion_motor",
            lambda adapter: adapter.add_motion_motor(
                component_name, face_point_mm, speed_rpm, study, profile
            ),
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
        """add_motion_spring using pool."""
        return await self._execute_with_pool(
            "add_motion_spring",
            lambda adapter: adapter.add_motion_spring(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                stiffness_n_mm,
                free_length_mm,
                study,
            ),
        )

    async def add_motion_force(
        self,
        component_name: str,
        face_point_mm: list[float],
        force_n: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_force using pool."""
        return await self._execute_with_pool(
            "add_motion_force",
            lambda adapter: adapter.add_motion_force(
                component_name, face_point_mm, force_n, study
            ),
        )

    async def add_motion_torque(
        self,
        component_name: str,
        face_point_mm: list[float],
        torque_n_m: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_motion_torque using pool."""
        return await self._execute_with_pool(
            "add_motion_torque",
            lambda adapter: adapter.add_motion_torque(
                component_name, face_point_mm, torque_n_m, study
            ),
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
        """add_motion_damper using pool."""
        return await self._execute_with_pool(
            "add_motion_damper",
            lambda adapter: adapter.add_motion_damper(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                damping_n_s_mm,
                study,
            ),
        )

    async def run_motion_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """run_motion_study using pool."""
        return await self._execute_with_pool(
            "run_motion_study",
            lambda adapter: adapter.run_motion_study(study),
        )

    async def get_motion_results(
        self,
        components: list[str],
        study: str | None = None,
        max_samples: int = 50,
    ) -> AdapterResult[dict[str, Any]]:
        """get_motion_results using pool."""
        return await self._execute_with_pool(
            "get_motion_results",
            lambda adapter: adapter.get_motion_results(components, study, max_samples),
        )

    async def trace_motion_point(
        self,
        component_name: str,
        point_mm: list[float] | None = None,
        study: str | None = None,
        samples: int | None = None,
        reference_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """trace_motion_point using pool."""
        return await self._execute_with_pool(
            "trace_motion_point",
            lambda adapter: adapter.trace_motion_point(
                component_name, point_mm, study, samples, reference_mm
            ),
        )

    async def create_flow_project(
        self,
        name: str,
        template: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_flow_project using pool."""
        return await self._execute_with_pool(
            "create_flow_project",
            lambda adapter: adapter.create_flow_project(name, template),
        )

    async def add_flow_boundary(
        self,
        faces: list[Any],
        condition: str,
        value: float,
        project: str | None = None,
        temperature_k: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_boundary using pool."""
        return await self._execute_with_pool(
            "add_flow_boundary",
            lambda adapter: adapter.add_flow_boundary(
                faces, condition, value, project, temperature_k
            ),
        )

    async def add_flow_goal(
        self,
        faces: list[Any],
        parameter: str,
        calculate: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_goal using pool."""
        return await self._execute_with_pool(
            "add_flow_goal",
            lambda adapter: adapter.add_flow_goal(faces, parameter, calculate, project),
        )

    async def run_flow_project(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """run_flow_project using pool."""
        return await self._execute_with_pool(
            "run_flow_project",
            lambda adapter: adapter.run_flow_project(project),
        )

    async def get_flow_results(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """get_flow_results using pool."""
        return await self._execute_with_pool(
            "get_flow_results",
            lambda adapter: adapter.get_flow_results(project),
        )

    async def get_flow_field(
        self,
        quantities: list[str] | None = None,
        points_mm: list[list[float]] | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """get_flow_field using pool."""
        return await self._execute_with_pool(
            "get_flow_field",
            lambda adapter: adapter.get_flow_field(quantities, points_mm, project),
        )

    async def set_flow_heat_transfer(
        self,
        conduction: bool,
        solid_material: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_heat_transfer using pool."""
        return await self._execute_with_pool(
            "set_flow_heat_transfer",
            lambda adapter: adapter.set_flow_heat_transfer(
                conduction, solid_material, project
            ),
        )

    async def add_flow_heat_source(
        self,
        faces: list[Any],
        kind: str,
        value: float,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_heat_source using pool."""
        return await self._execute_with_pool(
            "add_flow_heat_source",
            lambda adapter: adapter.add_flow_heat_source(faces, kind, value, project),
        )

    async def set_flow_ambient(
        self,
        velocity_mps: list[float] | None = None,
        pressure_pa: float | None = None,
        temperature_k: float | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_ambient using pool."""
        return await self._execute_with_pool(
            "set_flow_ambient",
            lambda adapter: adapter.set_flow_ambient(
                velocity_mps, pressure_pa, temperature_k, project
            ),
        )

    async def set_flow_mesh(
        self, level: int, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_flow_mesh using pool."""
        return await self._execute_with_pool(
            "set_flow_mesh",
            lambda adapter: adapter.set_flow_mesh(level, project),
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
        """export_flow_plot using pool."""
        return await self._execute_with_pool(
            "export_flow_plot",
            lambda adapter: adapter.export_flow_plot(
                quantity, plane, offset_mm, bounds_mm, output_path, pixels, project
            ),
        )

    async def add_flow_lids(
        self, face_points_mm: list[list[float]], thickness_mm: float = 3.0
    ) -> AdapterResult[dict[str, Any]]:
        """add_flow_lids using pool."""
        return await self._execute_with_pool(
            "add_flow_lids",
            lambda adapter: adapter.add_flow_lids(face_points_mm, thickness_mm),
        )

    async def add_remote_load(
        self,
        faces: list[Any],
        force_n: list[float],
        location_mm: list[float],
        connection: str,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a simulation remote load using pool."""
        return await self._execute_with_pool(
            "add_remote_load",
            lambda adapter: adapter.add_remote_load(
                faces, force_n, location_mm, connection, study
            ),
        )

    async def mesh_study(
        self,
        quality: str = "high",
        element_size_mm: float | None = None,
        study: str | None = None,
        mesher: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mesh a simulation study using pool."""
        return await self._execute_with_pool(
            "mesh_study",
            lambda adapter: adapter.mesh_study(quality, element_size_mm, study, mesher),
        )

    async def run_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Run a simulation study using pool."""
        return await self._execute_with_pool(
            "run_study", lambda adapter: adapter.run_study(study)
        )

    async def get_study_results(
        self, study: str | None = None, reactions: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Read a simulation study's results using pool."""
        return await self._execute_with_pool(
            "get_study_results",
            lambda adapter: adapter.get_study_results(study, reactions),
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
        """Set a study's beam treatment using pool."""
        return await self._execute_with_pool(
            "set_study_beams",
            lambda adapter: adapter.set_study_beams(
                bodies,
                element,
                torsional_constant_mm4,
                shear_factor_y,
                shear_factor_z,
                study,
            ),
        )

    async def add_gravity(
        self,
        direction: str = "Top Plane",
        reverse: bool = False,
        acceleration_m_s2: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add gravity to a study using pool."""
        return await self._execute_with_pool(
            "add_gravity",
            lambda adapter: adapter.add_gravity(
                direction, reverse, acceleration_m_s2, study
            ),
        )

    async def list_studies(self) -> AdapterResult[dict[str, Any]]:
        """List simulation studies using pool."""
        return await self._execute_with_pool(
            "list_studies", lambda adapter: adapter.list_studies()
        )

    async def list_study_setup(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """List a study's items using pool."""
        return await self._execute_with_pool(
            "list_study_setup", lambda adapter: adapter.list_study_setup(study)
        )

    async def add_mesh_control(
        self,
        faces: list[Any] | None = None,
        edges: list[Any] | None = None,
        element_size_mm: float = 0.0,
        ratio: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a mesh control using pool."""
        return await self._execute_with_pool(
            "add_mesh_control",
            lambda adapter: adapter.add_mesh_control(
                faces, edges, element_size_mm, ratio, study
            ),
        )

    async def scale_body(
        self, factor: Any, about: str = "origin"
    ) -> AdapterResult[dict[str, Any]]:
        """scale_body using pool."""
        return await self._execute_with_pool(
            "scale_body",
            lambda adapter: adapter.scale_body(factor, about),
        )

    async def combine_bodies(
        self,
        operation: str,
        bodies: list[Any],
        main_body: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """combine_bodies using pool."""
        return await self._execute_with_pool(
            "combine_bodies",
            lambda adapter: adapter.combine_bodies(operation, bodies, main_body),
        )

    async def split_body(self, plane: str) -> AdapterResult[dict[str, Any]]:
        """split_body using pool."""
        return await self._execute_with_pool(
            "split_body", lambda adapter: adapter.split_body(plane)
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
        """add_configuration using pool."""
        return await self._execute_with_pool(
            "add_configuration",
            lambda adapter: adapter.add_configuration(
                name, copy_from, description, activate, derived, comment
            ),
        )

    async def activate_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """activate_configuration using pool."""
        return await self._execute_with_pool(
            "activate_configuration",
            lambda adapter: adapter.activate_configuration(name),
        )

    async def delete_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_configuration using pool."""
        return await self._execute_with_pool(
            "delete_configuration",
            lambda adapter: adapter.delete_configuration(name),
        )

    async def get_dimension_in_configuration(
        self, name: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """get_dimension_in_configuration using pool."""
        return await self._execute_with_pool(
            "get_dimension_in_configuration",
            lambda adapter: adapter.get_dimension_in_configuration(name, configuration),
        )

    async def set_dimension_in_configurations(
        self, name: str, value: float, configurations: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_dimension_in_configurations using pool."""
        return await self._execute_with_pool(
            "set_dimension_in_configurations",
            lambda adapter: adapter.set_dimension_in_configurations(
                name, value, configurations
            ),
        )

    async def list_equations(self) -> AdapterResult[dict[str, Any]]:
        """list_equations using pool."""
        return await self._execute_with_pool(
            "list_equations", lambda adapter: adapter.list_equations()
        )

    async def add_equation(self, equation: str) -> AdapterResult[dict[str, Any]]:
        """add_equation using pool."""
        return await self._execute_with_pool(
            "add_equation", lambda adapter: adapter.add_equation(equation)
        )

    async def edit_equation(
        self, equation: str, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """edit_equation using pool."""
        return await self._execute_with_pool(
            "edit_equation",
            lambda adapter: adapter.edit_equation(equation, index, name),
        )

    async def delete_equation(
        self, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_equation using pool."""
        return await self._execute_with_pool(
            "delete_equation", lambda adapter: adapter.delete_equation(index, name)
        )

    async def link_equation_file(
        self, file_path: str | None = None, link: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """link_equation_file using pool."""
        return await self._execute_with_pool(
            "link_equation_file",
            lambda adapter: adapter.link_equation_file(file_path, link),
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
        """create_section_view using pool."""
        return await self._execute_with_pool(
            "create_section_view",
            lambda adapter: adapter.create_section_view(
                view, through_mm, direction, label, flip, position_mm
            ),
        )

    async def create_break_view(
        self,
        view: str,
        from_mm: list[float],
        to_mm: list[float],
        direction: str = "vertical",
        style: str = "zigzag",
    ) -> AdapterResult[dict[str, Any]]:
        """create_break_view using pool."""
        return await self._execute_with_pool(
            "create_break_view",
            lambda adapter: adapter.create_break_view(
                view, from_mm, to_mm, direction, style
            ),
        )

    async def crop_view(
        self, view: str, center_mm: list[float], radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """crop_view using pool."""
        return await self._execute_with_pool(
            "crop_view",
            lambda adapter: adapter.crop_view(view, center_mm, radius_mm),
        )

    async def add_centerlines(self, view: str) -> AdapterResult[dict[str, Any]]:
        """add_centerlines using pool."""
        return await self._execute_with_pool(
            "add_centerlines",
            lambda adapter: adapter.add_centerlines(view),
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
        """add_weld_symbol using pool."""
        return await self._execute_with_pool(
            "add_weld_symbol",
            lambda adapter: adapter.add_weld_symbol(
                view,
                edge_point_mm,
                symbol,
                size,
                length,
                side,
                field_weld,
                all_around,
            ),
        )

    async def add_datum_target(
        self, view: str, point_mm: list[float], label: str
    ) -> AdapterResult[dict[str, Any]]:
        """add_datum_target using pool."""
        return await self._execute_with_pool(
            "add_datum_target",
            lambda adapter: adapter.add_datum_target(view, point_mm, label),
        )

    async def add_drawing_layer(
        self,
        name: str,
        description: str | None = None,
        color: list[int] | None = None,
        visible: bool = True,
        current: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_drawing_layer using pool."""
        return await self._execute_with_pool(
            "add_drawing_layer",
            lambda adapter: adapter.add_drawing_layer(
                name, description, color, visible, current
            ),
        )

    async def list_drawing_layers(self) -> AdapterResult[dict[str, Any]]:
        """list_drawing_layers using pool."""
        return await self._execute_with_pool(
            "list_drawing_layers",
            lambda adapter: adapter.list_drawing_layers(),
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
        """create_detail_view using pool."""
        return await self._execute_with_pool(
            "create_detail_view",
            lambda adapter: adapter.create_detail_view(
                view, center_mm, radius_mm, scale, label, position_mm
            ),
        )

    async def create_auxiliary_view(
        self,
        view: str,
        edge_point_mm: list[float],
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_auxiliary_view using pool."""
        return await self._execute_with_pool(
            "create_auxiliary_view",
            lambda adapter: adapter.create_auxiliary_view(
                view, edge_point_mm, label, flip, position_mm
            ),
        )

    async def add_balloons(
        self, view: str, layout: str = "square", ignore_multiple: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """add_balloons using pool."""
        return await self._execute_with_pool(
            "add_balloons",
            lambda adapter: adapter.add_balloons(view, layout, ignore_multiple),
        )

    async def create_projected_view(
        self, view: str, side: str, position_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """create_projected_view using pool."""
        return await self._execute_with_pool(
            "create_projected_view",
            lambda adapter: adapter.create_projected_view(view, side, position_mm),
        )

    async def analyze_drawing_views(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_views using pool."""
        return await self._execute_with_pool(
            "analyze_drawing_views", lambda adapter: adapter.analyze_drawing_views()
        )

    async def add_dimension(
        self,
        view: str,
        kind: str,
        points_mm: list[list[float]],
        offset_mm: float = 10.0,
        arc_condition: str | list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_dimension using pool."""
        return await self._execute_with_pool(
            "add_dimension",
            lambda adapter: adapter.add_dimension(
                view, kind, points_mm, offset_mm, arc_condition
            ),
        )

    async def auto_dimension_view(
        self, view: str, scheme: str = "baseline"
    ) -> AdapterResult[dict[str, Any]]:
        """auto_dimension_view using pool."""
        return await self._execute_with_pool(
            "auto_dimension_view",
            lambda adapter: adapter.auto_dimension_view(view, scheme),
        )

    async def add_hole_callout(
        self, view: str, point_mm: list[float], offset_mm: float = 10.0
    ) -> AdapterResult[dict[str, Any]]:
        """add_hole_callout using pool."""
        return await self._execute_with_pool(
            "add_hole_callout",
            lambda adapter: adapter.add_hole_callout(view, point_mm, offset_mm),
        )

    async def analyze_drawing_dimensions(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_dimensions using pool."""
        return await self._execute_with_pool(
            "analyze_drawing_dimensions",
            lambda adapter: adapter.analyze_drawing_dimensions(),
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
        """update_sheet_format using pool."""
        return await self._execute_with_pool(
            "update_sheet_format",
            lambda adapter: adapter.update_sheet_format(
                paper_size, width_mm, height_mm, scale, projection, format_file
            ),
        )

    async def list_sheets(self) -> AdapterResult[dict[str, Any]]:
        """list_sheets using pool."""
        return await self._execute_with_pool(
            "list_sheets", lambda adapter: adapter.list_sheets()
        )

    async def add_sheet(
        self,
        name: str | None = None,
        paper_size: str | None = None,
        scale: Any = None,
        projection: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_sheet using pool."""
        return await self._execute_with_pool(
            "add_sheet",
            lambda adapter: adapter.add_sheet(name, paper_size, scale, projection),
        )

    async def activate_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """activate_sheet using pool."""
        return await self._execute_with_pool(
            "activate_sheet", lambda adapter: adapter.activate_sheet(name)
        )

    async def rename_sheet(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """rename_sheet using pool."""
        return await self._execute_with_pool(
            "rename_sheet",
            lambda adapter: adapter.rename_sheet(name, new_name),
        )

    async def reorder_sheets(self, order: list[str]) -> AdapterResult[dict[str, Any]]:
        """reorder_sheets using pool."""
        return await self._execute_with_pool(
            "reorder_sheets",
            lambda adapter: adapter.reorder_sheets(order),
        )

    async def add_general_table(
        self, rows: list[list[Any]], position_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """add_general_table using pool."""
        return await self._execute_with_pool(
            "add_general_table",
            lambda adapter: adapter.add_general_table(rows, position_mm),
        )

    async def delete_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_sheet using pool."""
        return await self._execute_with_pool(
            "delete_sheet", lambda adapter: adapter.delete_sheet(name)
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
        """add_surface_finish using pool."""
        return await self._execute_with_pool(
            "add_surface_finish",
            lambda adapter: adapter.add_surface_finish(
                view,
                edge_point_mm,
                roughness,
                roughness_min,
                machining,
                method,
                allowance,
                sampling_length,
            ),
        )

    async def move_drawing_view(
        self, view: str, position_mm: list[float], break_alignment: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """move_drawing_view using pool."""
        return await self._execute_with_pool(
            "move_drawing_view",
            lambda adapter: adapter.move_drawing_view(
                view, position_mm, break_alignment
            ),
        )

    async def align_drawing_view(
        self, view: str, to_view: str | None = None, direction: str = "horizontal"
    ) -> AdapterResult[dict[str, Any]]:
        """align_drawing_view using pool."""
        return await self._execute_with_pool(
            "align_drawing_view",
            lambda adapter: adapter.align_drawing_view(view, to_view, direction),
        )

    async def set_view_scale(
        self, view: str, scale: Any
    ) -> AdapterResult[dict[str, Any]]:
        """set_view_scale using pool."""
        return await self._execute_with_pool(
            "set_view_scale",
            lambda adapter: adapter.set_view_scale(view, scale),
        )

    async def edit_drawing_annotation(
        self,
        name: str,
        view: str | None = None,
        text: str | None = None,
        position_mm: list[float] | None = None,
        dimension_text: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_drawing_annotation using pool."""
        return await self._execute_with_pool(
            "edit_drawing_annotation",
            lambda adapter: adapter.edit_drawing_annotation(
                name, view, text, position_mm, dimension_text
            ),
        )

    async def delete_drawing_annotation(
        self, name: str, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_drawing_annotation using pool."""
        return await self._execute_with_pool(
            "delete_drawing_annotation",
            lambda adapter: adapter.delete_drawing_annotation(name, view),
        )

    async def set_drawing_view_exploded(
        self, view: str, exploded: bool
    ) -> AdapterResult[dict[str, Any]]:
        """set_drawing_view_exploded using pool."""
        return await self._execute_with_pool(
            "set_drawing_view_exploded",
            lambda adapter: adapter.set_drawing_view_exploded(view, exploded),
        )

    async def list_revisions(self) -> AdapterResult[dict[str, Any]]:
        """list_revisions using pool."""
        return await self._execute_with_pool(
            "list_revisions", lambda adapter: adapter.list_revisions()
        )

    async def add_revision(
        self,
        description: str,
        revision: str | None = None,
        date: str | None = None,
        approved: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_revision using pool."""
        return await self._execute_with_pool(
            "add_revision",
            lambda adapter: adapter.add_revision(description, revision, date, approved),
        )

    async def update_title_block(
        self, fields: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """update_title_block using pool."""
        return await self._execute_with_pool(
            "update_title_block", lambda adapter: adapter.update_title_block(fields)
        )

    async def analyze_drawing_annotations(self) -> AdapterResult[dict[str, Any]]:
        """analyze_drawing_annotations using pool."""
        return await self._execute_with_pool(
            "analyze_drawing_annotations",
            lambda adapter: adapter.analyze_drawing_annotations(),
        )

    async def validate_drawing_completeness(self) -> AdapterResult[dict[str, Any]]:
        """validate_drawing_completeness using pool."""
        return await self._execute_with_pool(
            "validate_drawing_completeness",
            lambda adapter: adapter.validate_drawing_completeness(),
        )

    async def sketch_trim(
        self,
        entity: str,
        point_mm: list[float],
        mode: str = "closest",
        other: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_trim using pool."""
        return await self._execute_with_pool(
            "sketch_trim",
            lambda adapter: adapter.sketch_trim(entity, point_mm, mode, other),
        )

    async def sketch_extend(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_extend using pool."""
        return await self._execute_with_pool(
            "sketch_extend", lambda adapter: adapter.sketch_extend(entity, point_mm)
        )

    async def sketch_fillet(
        self, entity: str, other: str, radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_fillet using pool."""
        return await self._execute_with_pool(
            "sketch_fillet",
            lambda adapter: adapter.sketch_fillet(entity, other, radius_mm),
        )

    async def sketch_chamfer(
        self,
        entity: str,
        other: str,
        distance_mm: float,
        angle_deg: float | None = None,
        distance2_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_chamfer using pool."""
        return await self._execute_with_pool(
            "sketch_chamfer",
            lambda adapter: adapter.sketch_chamfer(
                entity, other, distance_mm, angle_deg, distance2_mm
            ),
        )

    async def sketch_split(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_split using pool."""
        return await self._execute_with_pool(
            "sketch_split",
            lambda adapter: adapter.sketch_split(entity, point_mm),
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
        """add_sketch_text using pool."""
        return await self._execute_with_pool(
            "add_sketch_text",
            lambda adapter: adapter.add_sketch_text(
                text, x, y, height, font, bold, italic
            ),
        )

    async def add_arc_3_point(
        self, start_mm: list[float], end_mm: list[float], through_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """add_arc_3_point using pool."""
        return await self._execute_with_pool(
            "add_arc_3_point",
            lambda adapter: adapter.add_arc_3_point(start_mm, end_mm, through_mm),
        )

    async def sketch_intersection_curve(
        self, face_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_intersection_curve using pool."""
        return await self._execute_with_pool(
            "sketch_intersection_curve",
            lambda adapter: adapter.sketch_intersection_curve(face_points_mm),
        )

    async def sketch_convert_entities(
        self,
        face_point_mm: list[float] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """sketch_convert_entities using pool."""
        return await self._execute_with_pool(
            "sketch_convert_entities",
            lambda adapter: adapter.sketch_convert_entities(
                face_point_mm, edge_points_mm
            ),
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
        """add_hole using pool."""
        return await self._execute_with_pool(
            "add_hole",
            lambda adapter: adapter.add_hole(
                points, hole_type, size, diameter_mm, end, depth_mm, thread_depth_mm
            ),
        )

    async def add_cosmetic_thread(
        self, edge: list[float], size: str, length_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """add_cosmetic_thread using pool."""
        return await self._execute_with_pool(
            "add_cosmetic_thread",
            lambda adapter: adapter.add_cosmetic_thread(edge, size, length_mm),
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
        """pattern_linear using pool."""
        return await self._execute_with_pool(
            "pattern_linear",
            lambda adapter: adapter.pattern_linear(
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
        )

    async def add_shell(
        self,
        faces_to_remove: list[Any] | None,
        thickness_mm: float,
        outward: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_shell using pool."""
        return await self._execute_with_pool(
            "add_shell",
            lambda adapter: adapter.add_shell(faces_to_remove, thickness_mm, outward),
        )

    async def add_draft(
        self,
        faces: list[Any],
        neutral: Any,
        angle_deg: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_draft using pool."""
        return await self._execute_with_pool(
            "add_draft",
            lambda adapter: adapter.add_draft(faces, neutral, angle_deg, reverse),
        )

    async def add_rib(
        self,
        thickness_mm: float,
        both_sides: bool = True,
        direction: str = "parallel",
        reverse_material: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_rib using pool."""
        return await self._execute_with_pool(
            "add_rib",
            lambda adapter: adapter.add_rib(
                thickness_mm, both_sides, direction, reverse_material, sketch
            ),
        )

    async def add_wrap(
        self,
        face: Any,
        kind: str = "emboss",
        thickness_mm: float = 1.0,
        reverse: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_wrap using pool."""
        return await self._execute_with_pool(
            "add_wrap",
            lambda adapter: adapter.add_wrap(face, kind, thickness_mm, reverse, sketch),
        )

    async def create_cut_revolve(
        self,
        angle_deg: float = 360.0,
        sketch: str | None = None,
        both_directions: bool = False,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_revolve using pool."""
        return await self._execute_with_pool(
            "create_cut_revolve",
            lambda adapter: adapter.create_cut_revolve(
                angle_deg, sketch, both_directions, reverse
            ),
        )

    async def create_cut_sweep(
        self,
        path: str,
        profile: str | None = None,
        circular_diameter_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_sweep using pool."""
        return await self._execute_with_pool(
            "create_cut_sweep",
            lambda adapter: adapter.create_cut_sweep(
                path, profile, circular_diameter_mm
            ),
        )

    async def create_cut_loft(
        self, profiles: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """create_cut_loft using pool."""
        return await self._execute_with_pool(
            "create_cut_loft",
            lambda adapter: adapter.create_cut_loft(profiles),
        )

    async def probe_study_results(
        self, points: list[Any], study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Read results at points using pool."""
        return await self._execute_with_pool(
            "probe_study_results",
            lambda adapter: adapter.probe_study_results(points, study),
        )

    async def remove_study_item(
        self, name: str, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Remove a study item using pool."""
        return await self._execute_with_pool(
            "remove_study_item",
            lambda adapter: adapter.remove_study_item(name, study),
        )

    async def create_solid_copy(
        self, output_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Re-import the active part as a solid using pool."""
        return await self._execute_with_pool(
            "create_solid_copy", lambda adapter: adapter.create_solid_copy(output_path)
        )

    async def rebuild_model(
        self, top_level_only: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Force a rebuild using pool."""
        return await self._execute_with_pool(
            "rebuild_model", lambda adapter: adapter.rebuild_model(top_level_only)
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
        """Create reference plane using pool."""
        return await self._execute_with_pool(
            "create_reference_plane",
            lambda adapter: adapter.create_reference_plane(
                reference, offset, angle, flip, axis, face_point
            ),
        )

    async def create_axis(
        self,
        reference: str | None = None,
        through_mm: list[float] | None = None,
        direction: list[float] | None = None,
        to_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create reference axis using pool."""
        return await self._execute_with_pool(
            "create_axis",
            lambda adapter: adapter.create_axis(
                reference, through_mm, direction, to_mm
            ),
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
        """Create a reference point using pool."""
        return await self._execute_with_pool(
            "create_reference_point",
            lambda adapter: adapter.create_reference_point(
                mode, x, y, z, distance, percent
            ),
        )

    async def mirror_feature(
        self,
        features: list[str],
        mirror_plane: str,
        merge: bool = True,
        mirror_bodies: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror solid bodies or features using pool."""
        return await self._execute_with_pool(
            "mirror_feature",
            lambda adapter: adapter.mirror_feature(
                features, mirror_plane, merge, mirror_bodies
            ),
        )

    async def pattern_circular(
        self,
        features: list[str],
        axis: str,
        count: int,
        angle: float = 360.0,
        equal_spacing: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern features around an axis using pool."""
        return await self._execute_with_pool(
            "pattern_circular",
            lambda adapter: adapter.pattern_circular(
                features, axis, count, angle, equal_spacing
            ),
        )

    async def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create revolve using pool.

        Args:
            params (RevolveParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_revolve", lambda adapter: adapter.create_revolve(params)
        )

    async def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create sweep using pool.

        Args:
            params (SweepParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_sweep", lambda adapter: adapter.create_sweep(params)
        )

    async def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create loft using pool.

        Args:
            params (LoftParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_loft", lambda adapter: adapter.create_loft(params)
        )

    # Sketch operations

    async def create_sketch(self, plane: str) -> AdapterResult[str]:
        """Create sketch using pool.

        Args:
            plane (str): The plane value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_sketch", lambda adapter: adapter.create_sketch(plane)
        )

    async def add_line(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add line using pool.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_line", lambda adapter: adapter.add_line(x1, y1, x2, y2, construction)
        )

    async def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add centerline using pool.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_centerline",
            lambda adapter: adapter.add_centerline(x1, y1, x2, y2),
        )

    async def add_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Add circle using pool.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_circle",
            lambda adapter: adapter.add_circle(
                center_x, center_y, radius, construction
            ),
        )

    async def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add rectangle using pool.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_rectangle",
            lambda adapter: adapter.add_rectangle(x1, y1, x2, y2, construction),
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
        """Add arc using pool.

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
        return await self._execute_with_pool(
            "add_arc",
            lambda adapter: adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
                direction,
            ),
        )

    async def add_spline(
        self, points: list[dict[str, float]], closed: bool = False
    ) -> AdapterResult[str]:
        """Add spline using pool.

        Args:
            points (list[dict[str, float]]): The points value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_spline", lambda adapter: adapter.add_spline(points, closed)
        )

    async def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        """Add polygon using pool.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            sides (int): The sides value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_polygon",
            lambda adapter: adapter.add_polygon(center_x, center_y, radius, sides),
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
        """Add a parabola using the pool."""
        return await self._execute_with_pool(
            "add_parabola",
            lambda adapter: adapter.add_parabola(
                focus_x, focus_y, apex_x, apex_y, start_x, start_y, end_x, end_y
            ),
        )

    async def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:
        """Add ellipse using pool.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            major_axis (float): The major axis value.
            minor_axis (float): The minor axis value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_ellipse",
            lambda adapter: adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis, angle_deg
            ),
        )

    async def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        """Sketch linear pattern using pool.

        Args:
            entities (list[str]): The entities value.
            direction_x (float): The direction x value.
            direction_y (float): The direction y value.
            spacing (float): The spacing value.
            count (int): The count value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "sketch_linear_pattern",
            lambda adapter: adapter.sketch_linear_pattern(
                entities, direction_x, direction_y, spacing, count
            ),
        )

    async def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        """Sketch circular pattern using pool.

        Args:
            entities (list[str]): The entities value.
            angle (float): The angle value.
            count (int): The count value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "sketch_circular_pattern",
            lambda adapter: adapter.sketch_circular_pattern(entities, angle, count),
        )

    async def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        """Sketch mirror using pool.

        Args:
            entities (list[str]): The entities value.
            mirror_line (str): The mirror line value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "sketch_mirror",
            lambda adapter: adapter.sketch_mirror(entities, mirror_line),
        )

    async def sketch_offset(
        self,
        entities: list[str],
        offset_distance: float,
        reverse_direction: bool,
    ) -> AdapterResult[str]:
        """Sketch offset using pool.

        Args:
            entities (list[str]): The entities value.
            offset_distance (float): The offset distance value.
            reverse_direction (bool): The reverse direction value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "sketch_offset",
            lambda adapter: adapter.sketch_offset(
                entities, offset_distance, reverse_direction
            ),
        )

    async def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        """Add sketch constraint using pool."""
        return await self._execute_with_pool(
            "add_sketch_constraint",
            lambda adapter: adapter.add_sketch_constraint(
                entity1,
                entity2,
                relation_type,
                entity3,
            ),
        )

    async def add_sketch_dimension(
        self,
        entity1: str,
        entity2: str | None,
        dimension_type: str,
        value: float,
    ) -> AdapterResult[str]:
        """Add sketch dimension using pool."""
        return await self._execute_with_pool(
            "add_sketch_dimension",
            lambda adapter: adapter.add_sketch_dimension(
                entity1,
                entity2,
                dimension_type,
                value,
            ),
        )

    async def fully_define_sketch(
        self,
        sketch_name: str | None = None,
        relations: bool = True,
        dimensions: bool = True,
        datum: str = "origin",
    ) -> AdapterResult[dict[str, Any]]:
        """Add constraints and report the change in sketch definition."""
        return await self._execute_with_pool(
            "fully_define_sketch",
            lambda adapter: adapter.fully_define_sketch(
                sketch_name, relations, dimensions, datum
            ),
        )

    async def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check sketch definition status using pool."""
        return await self._execute_with_pool(
            "check_sketch_fully_defined",
            lambda adapter: adapter.check_sketch_fully_defined(sketch_name),
        )

    async def exit_sketch(self) -> AdapterResult[None]:
        """Exit sketch using pool.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "exit_sketch", lambda adapter: adapter.exit_sketch()
        )

    # Analysis operations

    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Get mass properties using pool.

        Returns:
            AdapterResult[MassProperties]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "get_mass_properties", lambda adapter: adapter.get_mass_properties()
        )

    async def get_model_info(self) -> AdapterResult[dict[str, object]]:
        """Get active model metadata using pool.

        Returns:
            AdapterResult[dict[str, object]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "get_model_info", lambda adapter: adapter.get_model_info()
        )

    async def list_features(
        self, include_suppressed: bool = False, max_assembly_depth: int = 2
    ) -> AdapterResult[list[dict[str, object]]]:
        """List model features using pool.

        Args:
            include_suppressed (bool): The include suppressed value. Defaults to False.
            max_assembly_depth (int): Sub-assembly recursion depth. Defaults to 2.

        Returns:
            AdapterResult[list[dict[str, object]]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "list_features",
            lambda adapter: adapter.list_features(
                include_suppressed, max_assembly_depth
            ),
        )

    async def list_configurations(self) -> AdapterResult[list[str]]:
        """List model configurations using pool.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "list_configurations", lambda adapter: adapter.list_configurations()
        )

    async def execute_macro(
        self, params: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Provide execute macro support for the connection pool adapter.

        Args:
            params (dict[str, Any]): The params value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "execute_macro",
            lambda adapter: adapter.execute_macro(params),  # type: ignore[attr-defined]
        )

    # Export operations

    async def pack_and_go_assembly(
        self, source_path: str, target_dir: str
    ) -> AdapterResult[dict[str, Any]]:
        """Pack and Go an assembly using pool."""
        return await self._execute_with_pool(
            "pack_and_go_assembly",
            lambda adapter: adapter.pack_and_go_assembly(source_path, target_dir),
        )

    async def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Export viewport image using pool.

        Args:
            payload (dict): The payload value.

        Returns:
            AdapterResult[dict]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "export_image", lambda adapter: adapter.export_image(payload)
        )

    async def print_document(
        self,
        printer: str | None = None,
        sheets: Any = "all",
        copies: int = 1,
        output_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """print_document using pool."""
        return await self._execute_with_pool(
            "print_document",
            lambda adapter: adapter.print_document(
                printer, sheets, copies, output_file
            ),
        )

    async def export_file(
        self,
        file_path: str,
        format_type: str,
        *,
        selected_only: bool = False,
        stl_options: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, float] | None]:
        """Export file using pool.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.
            selected_only: Keep and require a nonempty selection.
            stl_options: Validated STL settings for export and readback.

        Returns:
            AdapterResult[dict[str, float] | None]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "export_file",
            lambda adapter: adapter.export_file(
                file_path,
                format_type,
                **({"selected_only": True} if selected_only else {}),
                **({"stl_options": stl_options} if stl_options is not None else {}),
            ),
        )

    # Dimension operations

    async def get_dimension(self, name: str) -> AdapterResult[float]:
        """Get dimension using pool.

        Args:
            name (str): The name value.

        Returns:
            AdapterResult[float]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "get_dimension", lambda adapter: adapter.get_dimension(name)
        )

    async def set_dimension(
        self, name: str, value: float
    ) -> AdapterResult[dict[str, Any]]:
        """Set dimension using pool.

        Args:
            name (str): The name value.
            value (float): The value value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "set_dimension", lambda adapter: adapter.set_dimension(name, value)
        )

    async def set_units(self, unit_system: str) -> AdapterResult[dict[str, Any]]:
        """Set document units using pool.

        Args:
            unit_system (str): One of ``mm``, ``cm``, ``m``, ``in``, ``ft``.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "set_units", lambda adapter: adapter.set_units(unit_system)
        )

    async def get_solidworks_options(self) -> AdapterResult[dict[str, Any]]:
        """Get solidworks options."""
        return await self._execute_with_pool(
            "get_solidworks_options", lambda adapter: adapter.get_solidworks_options()
        )

    async def set_solidworks_options(
        self, options: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Set solidworks options."""
        return await self._execute_with_pool(
            "set_solidworks_options",
            lambda adapter: adapter.set_solidworks_options(options),
        )

    async def list_addins(self) -> AdapterResult[dict[str, Any]]:
        """List addins."""
        return await self._execute_with_pool(
            "list_addins", lambda adapter: adapter.list_addins()
        )

    async def set_addin(
        self, clsid: str, loaded: bool | None, load_at_startup: bool | None
    ) -> AdapterResult[dict[str, Any]]:
        """Set addin."""
        return await self._execute_with_pool(
            "set_addin",
            lambda adapter: adapter.set_addin(clsid, loaded, load_at_startup),
        )

    async def clear_selection(self) -> AdapterResult[dict[str, Any]]:
        """Clear the active selection and verify the count."""
        return await self._execute_with_pool(
            "clear_selection", lambda adapter: adapter.clear_selection()
        )

    async def list_unsaved_documents(self) -> AdapterResult[dict[str, Any]]:
        """List modified and never-saved documents."""
        return await self._execute_with_pool(
            "list_unsaved_documents", lambda adapter: adapter.list_unsaved_documents()
        )

    async def get_solidworks_health(self) -> AdapterResult[dict[str, Any]]:
        """Read process and document health."""
        return await self._execute_with_pool(
            "get_solidworks_health", lambda adapter: adapter.get_solidworks_health()
        )

    async def restart_solidworks(
        self, reopen: bool = True, timeout_seconds: float = 300.0
    ) -> AdapterResult[dict[str, Any]]:
        """Restart SolidWorks using pool."""
        return await self._execute_with_pool(
            "restart_solidworks",
            lambda adapter: adapter.restart_solidworks(reopen, timeout_seconds),
        )

    async def list_open_documents(self) -> AdapterResult[list[dict[str, Any]]]:
        """List open documents using pool.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the
            operation.
        """
        return await self._execute_with_pool(
            "list_open_documents", lambda adapter: adapter.list_open_documents()
        )

    async def activate_document(
        self, title_or_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Activate an open document using pool.

        Args:
            title_or_path (str): Title, full path, or file name of an open
                document.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "activate_document",
            lambda adapter: adapter.activate_document(title_or_path),
        )

    # Assembly operations

    async def insert_components(
        self, items: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Insert 1 to 100 components by origin and return their measured positions."""
        return await self._execute_with_pool(
            "insert_components", lambda adapter: adapter.insert_components(items)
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
        """Insert component using pool.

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
        return await self._execute_with_pool(
            "insert_component",
            lambda adapter: adapter.insert_component(
                file_path, x, y, z, rotation, anchor, configuration
            ),
        )

    async def set_component_configuration(
        self, component: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """set_component_configuration using pool."""
        return await self._execute_with_pool(
            "set_component_configuration",
            lambda adapter: adapter.set_component_configuration(
                component, configuration
            ),
        )

    async def verify_configuration_poses(
        self, tolerance_mm: float | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """verify_configuration_poses using pool."""
        return await self._execute_with_pool(
            "verify_configuration_poses",
            lambda adapter: adapter.verify_configuration_poses(tolerance_mm),
        )

    async def get_component_transform(
        self, component: str
    ) -> AdapterResult[dict[str, Any]]:
        """get_component_transform using pool."""
        return await self._execute_with_pool(
            "get_component_transform",
            lambda adapter: adapter.get_component_transform(component),
        )

    async def set_component_transform(
        self,
        component: str,
        position_mm: list[float] | None = None,
        rotation_deg: list[float] | None = None,
        anchor: str = "center",
    ) -> AdapterResult[dict[str, Any]]:
        """set_component_transform using pool."""
        return await self._execute_with_pool(
            "set_component_transform",
            lambda adapter: adapter.set_component_transform(
                component, position_mm, rotation_deg, anchor
            ),
        )

    async def list_components(self) -> AdapterResult[list[str]]:
        """List components using pool.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "list_components", lambda adapter: adapter.list_components()
        )

    async def get_model_geometry_summary(self) -> AdapterResult[dict[str, Any]]:
        """Summarise the active document using pool.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "get_model_geometry_summary",
            lambda adapter: adapter.get_model_geometry_summary(),
        )

    async def create_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Create a drawing view using pool.

        Args:
            payload (Any): Tool payload for the drawing view.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_drawing_view", lambda adapter: adapter.create_drawing_view(payload)
        )

    async def add_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Add a drawing view using pool.

        Args:
            payload (Any): Tool payload for the drawing view.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_drawing_view", lambda adapter: adapter.add_drawing_view(payload)
        )

    async def create_technical_drawing(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Create standard views using pool.

        Args:
            payload (Any): Tool payload for the technical drawing.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "create_technical_drawing",
            lambda adapter: adapter.create_technical_drawing(payload),
        )

    async def add_note(self, payload: Any = None) -> AdapterResult[dict[str, Any]]:
        """Add a drawing note using pool.

        Args:
            payload (Any): Tool payload for the note.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "add_note", lambda adapter: adapter.add_note(payload)
        )

    async def list_drawing_views(self) -> AdapterResult[list[str]]:
        """List drawing views using pool.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "list_drawing_views", lambda adapter: adapter.list_drawing_views()
        )

    async def auto_center_marks(
        self,
        view_name: str,
        mark_holes: bool = True,
        mark_fillets: bool = False,
        mark_slots: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Auto-insert drawing centre marks using pool."""
        return await self._execute_with_pool(
            "auto_center_marks",
            lambda adapter: adapter.auto_center_marks(
                view_name, mark_holes, mark_fillets, mark_slots
            ),
        )

    async def save_body_as_part(
        self, body_name: str, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Save a body to a new part using pool."""
        return await self._execute_with_pool(
            "save_body_as_part",
            lambda adapter: adapter.save_body_as_part(body_name, file_path),
        )

    async def check_interference(
        self, params: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check interference using pool.

        Args:
            params (Any): Optional interference-detection settings.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "check_interference", lambda adapter: adapter.check_interference(params)
        )

    async def delete_feature(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete a feature using pool.

        Args:
            name (str): Feature or sketch name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "delete_feature", lambda adapter: adapter.delete_feature(name)
        )

    async def suppress_feature(
        self, name: str, suppress: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Suppress or unsuppress a feature using pool.

        Args:
            name (str): Feature name.
            suppress (bool): True to suppress, False to unsuppress.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "suppress_feature",
            lambda adapter: adapter.suppress_feature(name, suppress),
        )

    async def rename_feature(
        self, old_name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Rename a feature using pool.

        Args:
            old_name (str): Current feature name.
            new_name (str): New feature name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "rename_feature",
            lambda adapter: adapter.rename_feature(old_name, new_name),
        )

    async def undo(self, count: int = 1) -> AdapterResult[dict[str, Any]]:
        """Undo using pool.

        Args:
            count (int): Number of steps to undo.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        return await self._execute_with_pool(
            "undo", lambda adapter: adapter.undo(count)
        )

    async def create_design_table(
        self, parameters: list[str], rows: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """create_design_table using pool."""
        return await self._execute_with_pool(
            "create_design_table",
            lambda adapter: adapter.create_design_table(parameters, rows),
        )

    async def read_design_table(self) -> AdapterResult[dict[str, Any]]:
        """read_design_table using pool."""
        return await self._execute_with_pool(
            "read_design_table", lambda adapter: adapter.read_design_table()
        )

    async def edit_design_table(
        self,
        cells: dict[str, dict[str, float]] | None = None,
        add_rows: list[dict[str, Any]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_design_table using pool."""
        return await self._execute_with_pool(
            "edit_design_table",
            lambda adapter: adapter.edit_design_table(cells, add_rows),
        )

    async def delete_design_table(self) -> AdapterResult[dict[str, Any]]:
        """delete_design_table using pool."""
        return await self._execute_with_pool(
            "delete_design_table", lambda adapter: adapter.delete_design_table()
        )

    async def list_references(
        self, document_path: str, all_levels: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """list_references using pool."""
        return await self._execute_with_pool(
            "list_references",
            lambda adapter: adapter.list_references(document_path, all_levels),
        )

    async def replace_references(
        self,
        document_path: str,
        replacements: list[dict[str, str]] | None = None,
        folder_map: dict[str, str] | None = None,
        all_levels: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Validate and repoint references across closed files."""
        return await self._execute_with_pool(
            "replace_references",
            lambda adapter: adapter.replace_references(
                document_path, replacements, folder_map, all_levels
            ),
        )

    async def save_assembly_references(
        self, file_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Save the assembly and its modified references silently."""
        return await self._execute_with_pool(
            "save_assembly_references",
            lambda adapter: adapter.save_assembly_references(file_path),
        )

    async def replace_reference(
        self, document_path: str, old_reference: str, new_reference: str
    ) -> AdapterResult[dict[str, Any]]:
        """replace_reference using pool."""
        return await self._execute_with_pool(
            "replace_reference",
            lambda adapter: adapter.replace_reference(
                document_path, old_reference, new_reference
            ),
        )

    async def import_dxf(
        self, file_path: str, unit: str = "mm", save_as: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """import_dxf using pool."""
        return await self._execute_with_pool(
            "import_dxf",
            lambda adapter: adapter.import_dxf(file_path, unit, save_as),
        )

    async def validate_export(
        self,
        file_path: str,
        expected: dict[str, Any] | None = None,
        volume_tolerance_pct: float = 0.5,
    ) -> AdapterResult[dict[str, Any]]:
        """Compare exported geometry with expected measurements or the active model."""
        return await self._execute_with_pool(
            "validate_export",
            lambda adapter: adapter.validate_export(
                file_path, expected, volume_tolerance_pct
            ),
        )

    async def import_model(
        self,
        file_path: str,
        save_as: str | None = None,
        bodies: list[str | int] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """import_model using pool."""
        return await self._execute_with_pool(
            "import_model",
            lambda adapter: adapter.import_model(file_path, save_as, bodies),
        )

    async def create_mold_cavity(
        self,
        mold_component: str,
        core_components: list[str],
        scale_percent: float = 0,
        scale_about: str = "centroid",
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the cores into the mold part and report the feature and volumes in mm^3."""
        return await self._execute_with_pool(
            "create_mold_cavity",
            lambda adapter: adapter.create_mold_cavity(
                mold_component, core_components, scale_percent, scale_about
            ),
        )

    async def pattern_components_linear(
        self,
        components: list[str],
        edge_point_mm: list[float],
        count: int,
        spacing_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """pattern_components_linear using pool."""
        return await self._execute_with_pool(
            "pattern_components_linear",
            lambda adapter: adapter.pattern_components_linear(
                components, edge_point_mm, count, spacing_mm, reverse
            ),
        )

    async def pattern_components_circular(
        self,
        components: list[str],
        axis_edge_point_mm: list[float],
        count: int,
        angle_deg: float = 360.0,
    ) -> AdapterResult[dict[str, Any]]:
        """pattern_components_circular using pool."""
        return await self._execute_with_pool(
            "pattern_components_circular",
            lambda adapter: adapter.pattern_components_circular(
                components, axis_edge_point_mm, count, angle_deg
            ),
        )

    async def mirror_components(
        self, components: list[str], plane: str
    ) -> AdapterResult[dict[str, Any]]:
        """mirror_components using pool."""
        return await self._execute_with_pool(
            "mirror_components",
            lambda adapter: adapter.mirror_components(components, plane),
        )

    async def add_explode_step(
        self, components: list[str], axis: str, distance_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """add_explode_step using pool."""
        return await self._execute_with_pool(
            "add_explode_step",
            lambda adapter: adapter.add_explode_step(components, axis, distance_mm),
        )

    async def list_explode_steps(self) -> AdapterResult[dict[str, Any]]:
        """list_explode_steps using pool."""
        return await self._execute_with_pool(
            "list_explode_steps", lambda adapter: adapter.list_explode_steps()
        )

    async def delete_explode_step(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_explode_step using pool."""
        return await self._execute_with_pool(
            "delete_explode_step", lambda adapter: adapter.delete_explode_step(name)
        )

    async def list_display_states(self) -> AdapterResult[dict[str, Any]]:
        """list_display_states using pool."""
        return await self._execute_with_pool(
            "list_display_states", lambda adapter: adapter.list_display_states()
        )

    async def add_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """add_display_state using pool."""
        return await self._execute_with_pool(
            "add_display_state", lambda adapter: adapter.add_display_state(name)
        )

    async def rename_display_state(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """rename_display_state using pool."""
        return await self._execute_with_pool(
            "rename_display_state",
            lambda adapter: adapter.rename_display_state(name, new_name),
        )

    async def apply_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """apply_display_state using pool."""
        return await self._execute_with_pool(
            "apply_display_state", lambda adapter: adapter.apply_display_state(name)
        )

    async def auto_explode(self) -> AdapterResult[dict[str, Any]]:
        """auto_explode using pool."""
        return await self._execute_with_pool(
            "auto_explode", lambda adapter: adapter.auto_explode()
        )

    async def set_exploded(
        self, exploded: bool, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """set_exploded using pool."""
        return await self._execute_with_pool(
            "set_exploded", lambda adapter: adapter.set_exploded(exploded, view)
        )

    async def add_exploded_view(self) -> AdapterResult[dict[str, Any]]:
        """add_exploded_view using pool."""
        return await self._execute_with_pool(
            "add_exploded_view", lambda adapter: adapter.add_exploded_view()
        )

    async def measure_clearance(
        self, component_a: str, component_b: str | list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Find the nearest component and the two closest points in mm."""
        return await self._execute_with_pool(
            "measure_clearance",
            lambda adapter: adapter.measure_clearance(component_a, component_b),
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
        return await self._execute_with_pool(
            "sweep_mate",
            lambda adapter: adapter.sweep_mate(
                name, start, end, steps, components, clearance_pairs, count_contact
            ),
        )

    async def list_mates(
        self, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """list_mates using pool."""
        return await self._execute_with_pool(
            "list_mates", lambda adapter: adapter.list_mates(subassembly)
        )

    async def edit_mate(
        self,
        name: str,
        distance_mm: float | None = None,
        angle_deg: float | None = None,
        flip: bool = False,
        configurations: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """edit_mate using pool."""
        return await self._execute_with_pool(
            "edit_mate",
            lambda adapter: adapter.edit_mate(
                name, distance_mm, angle_deg, flip, configurations
            ),
        )

    async def delete_mate(
        self, name: str, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_mate using pool."""
        return await self._execute_with_pool(
            "delete_mate", lambda adapter: adapter.delete_mate(name, subassembly)
        )

    async def set_component_state(
        self,
        component: str,
        fixed: bool | None = None,
        flexible: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a component's state using pool."""
        return await self._execute_with_pool(
            "set_component_state",
            lambda adapter: adapter.set_component_state(component, fixed, flexible),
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
        """Add mate using pool.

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
        return await self._execute_with_pool(
            "add_mate",
            lambda adapter: adapter.add_mate(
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
        )

    # --- Engineering-data and drawing-documentation methods ---

    async def list_model_dimensions(
        self,
        feature_name: str | None = None,
    ) -> AdapterResult[list[dict[str, Any]]]:
        """List every dimension in the active part or assembly using pool."""
        return await self._execute_with_pool(
            "list_model_dimensions",
            lambda adapter: adapter.list_model_dimensions(feature_name),
        )

    async def measure_entities(
        self,
        entities: list[str],
    ) -> AdapterResult[dict[str, Any]]:
        """Measure one or two selected entities using pool."""
        return await self._execute_with_pool(
            "measure_entities",
            lambda adapter: adapter.measure_entities(entities),
        )

    async def get_material(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the material assigned to the active part using pool."""
        return await self._execute_with_pool(
            "get_material",
            lambda adapter: adapter.get_material(configuration),
        )

    async def add_model_note(
        self,
        text: str,
        position_mm: list[float],
        face_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """add_model_note using pool."""
        return await self._execute_with_pool(
            "add_model_note",
            lambda adapter: adapter.add_model_note(text, position_mm, face_point_mm),
        )

    async def list_model_annotations(self) -> AdapterResult[dict[str, Any]]:
        """list_model_annotations using pool."""
        return await self._execute_with_pool(
            "list_model_annotations",
            lambda adapter: adapter.list_model_annotations(),
        )

    async def delete_model_annotation(self, name: str) -> AdapterResult[dict[str, Any]]:
        """delete_model_annotation using pool."""
        return await self._execute_with_pool(
            "delete_model_annotation",
            lambda adapter: adapter.delete_model_annotation(name),
        )

    async def set_appearance(
        self,
        color: Any,
        scope: str = "part",
        point_mm: list[float] | None = None,
        transparency: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """set_appearance using pool."""
        return await self._execute_with_pool(
            "set_appearance",
            lambda adapter: adapter.set_appearance(
                color, scope, point_mm, transparency
            ),
        )

    async def set_material(
        self,
        material_name: str,
        database: str | None = None,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Assign a material to the active part using pool."""
        return await self._execute_with_pool(
            "set_material",
            lambda adapter: adapter.set_material(
                material_name, database, configuration
            ),
        )

    async def remove_material(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """remove_material using pool."""
        return await self._execute_with_pool(
            "remove_material",
            lambda adapter: adapter.remove_material(configuration),
        )

    async def convert_file_format(
        self,
        source_file: str,
        target_format: str,
        target_file: str | None = None,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """convert_file_format using pool."""
        return await self._execute_with_pool(
            "convert_file_format",
            lambda adapter: adapter.convert_file_format(
                source_file,
                target_format,
                target_file,
                **({"selected_only": True} if selected_only else {}),
            ),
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
        """batch_export using pool."""
        return await self._execute_with_pool(
            "batch_export",
            lambda adapter: adapter.batch_export(
                source_directory,
                output_directory,
                target_format,
                patterns,
                recursive,
                **({"selected_only": True} if selected_only else {}),
            ),
        )

    async def analyze_geometry(
        self,
        analysis_type: str,
        pull_direction: list[float] | None = None,
        min_draft_deg: float = 1.0,
        min_thickness_mm: float | None = None,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """analyze_geometry using pool."""
        return await self._execute_with_pool(
            "analyze_geometry",
            lambda adapter: adapter.analyze_geometry(
                analysis_type, pull_direction, min_draft_deg, min_thickness_mm, limit
            ),
        )

    async def get_material_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """get_material_properties using pool."""
        return await self._execute_with_pool(
            "get_material_properties",
            lambda adapter: adapter.get_material_properties(configuration),
        )

    async def find_appearances(
        self, search: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """find_appearances using pool."""
        return await self._execute_with_pool(
            "find_appearances", lambda adapter: adapter.find_appearances(search)
        )

    async def apply_appearance(
        self, appearance: str, scope: str = "part", point_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """apply_appearance using pool."""
        return await self._execute_with_pool(
            "apply_appearance",
            lambda adapter: adapter.apply_appearance(appearance, scope, point_mm),
        )

    async def list_appearances(self) -> AdapterResult[dict[str, Any]]:
        """list_appearances using pool."""
        return await self._execute_with_pool(
            "list_appearances", lambda adapter: adapter.list_appearances()
        )

    async def remove_appearance(
        self, appearance: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """remove_appearance using pool."""
        return await self._execute_with_pool(
            "remove_appearance", lambda adapter: adapter.remove_appearance(appearance)
        )

    async def cast_rays(
        self, rays: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """cast_rays using pool."""
        return await self._execute_with_pool(
            "cast_rays", lambda adapter: adapter.cast_rays(rays)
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
        """create_material using pool."""
        return await self._execute_with_pool(
            "create_material",
            lambda adapter: adapter.create_material(
                name, properties, classification, library, based_on, apply, replace
            ),
        )

    async def delete_material(
        self, name: str, library: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """delete_material using pool."""
        return await self._execute_with_pool(
            "delete_material",
            lambda adapter: adapter.delete_material(name, library),
        )

    async def list_available_materials(
        self,
        search: str | None = None,
    ) -> AdapterResult[list[dict[str, str]]]:
        """List materials from the configured material libraries using pool."""
        return await self._execute_with_pool(
            "list_available_materials",
            lambda adapter: adapter.list_available_materials(search),
        )

    async def get_custom_properties(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the custom properties of the active document using pool."""
        return await self._execute_with_pool(
            "get_custom_properties",
            lambda adapter: adapter.get_custom_properties(configuration),
        )

    async def get_cut_list_properties(self) -> AdapterResult[dict[str, Any]]:
        """Read the cut-list properties using pool."""
        return await self._execute_with_pool(
            "get_cut_list_properties",
            lambda adapter: adapter.get_cut_list_properties(),
        )

    async def set_custom_property(
        self,
        name: str,
        value: str,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create or overwrite one custom property using pool."""
        return await self._execute_with_pool(
            "set_custom_property",
            lambda adapter: adapter.set_custom_property(name, value, configuration),
        )

    async def export_flat_pattern(
        self,
        file_path: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Export the active sheet-metal part's flat pattern using pool."""
        return await self._execute_with_pool(
            "export_flat_pattern",
            lambda adapter: adapter.export_flat_pattern(file_path),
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
        """Run create_base_flange using pool."""
        return await self._execute_with_pool(
            "create_base_flange",
            lambda adapter: adapter.create_base_flange(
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
        )

    async def get_sheet_metal_parameters(self) -> AdapterResult[dict[str, Any]]:
        """Run get_sheet_metal_parameters using pool."""
        return await self._execute_with_pool(
            "get_sheet_metal_parameters",
            lambda adapter: adapter.get_sheet_metal_parameters(),
        )

    async def set_sheet_metal_bend_parameters(
        self,
        bend_calculation: str,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run set_sheet_metal_bend_parameters using pool."""
        return await self._execute_with_pool(
            "set_sheet_metal_bend_parameters",
            lambda adapter: adapter.set_sheet_metal_bend_parameters(
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            ),
        )

    async def set_sheet_metal_flat(self, flat: bool) -> AdapterResult[dict[str, Any]]:
        """Run set_sheet_metal_flat using pool."""
        return await self._execute_with_pool(
            "set_sheet_metal_flat",
            lambda adapter: adapter.set_sheet_metal_flat(flat),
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
        """Run add_edge_flange using pool."""
        return await self._execute_with_pool(
            "add_edge_flange",
            lambda adapter: adapter.add_edge_flange(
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
        """Run add_hem using pool."""
        return await self._execute_with_pool(
            "add_hem",
            lambda adapter: adapter.add_hem(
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
        """Run add_miter_flange using pool."""
        return await self._execute_with_pool(
            "add_miter_flange",
            lambda adapter: adapter.add_miter_flange(
                edge_points_mm,
                profile_mm,
                gap_mm,
                trim_side_bends,
                position,
                bend_radius_mm,
            ),
        )

    async def add_closed_corner(
        self,
        face_points_mm: list[list[float]],
        corner_type: str = "overlap",
        gap_mm: float = 0.1,
        overlap_ratio: float | None = None,
        open_bend_region: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_closed_corner using pool."""
        return await self._execute_with_pool(
            "add_closed_corner",
            lambda adapter: adapter.add_closed_corner(
                face_points_mm, corner_type, gap_mm, overlap_ratio, open_bend_region
            ),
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
        """Run add_sketched_bend using pool."""
        return await self._execute_with_pool(
            "add_sketched_bend",
            lambda adapter: adapter.add_sketched_bend(
                face_point_mm,
                line_mm,
                fixed_point_mm,
                angle_deg,
                position,
                bend_radius_mm,
                flip_direction,
            ),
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
        """Run add_jog using pool."""
        return await self._execute_with_pool(
            "add_jog",
            lambda adapter: adapter.add_jog(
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
        )

    async def create_3d_sketch(self) -> AdapterResult[str]:
        """Run create_3d_sketch using pool."""
        return await self._execute_with_pool(
            "create_3d_sketch", lambda adapter: adapter.create_3d_sketch()
        )

    async def add_3d_line(
        self, start_mm: list[float], end_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_3d_line using pool."""
        return await self._execute_with_pool(
            "add_3d_line", lambda adapter: adapter.add_3d_line(start_mm, end_mm)
        )

    async def list_weldment_profiles(
        self, standard: str | None = None, profile_type: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_weldment_profiles using pool."""
        return await self._execute_with_pool(
            "list_weldment_profiles",
            lambda adapter: adapter.list_weldment_profiles(standard, profile_type),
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
        """Run add_structural_member using pool."""
        return await self._execute_with_pool(
            "add_structural_member",
            lambda adapter: adapter.add_structural_member(
                sketch_name, standard, profile_type, size, groups, pierce_point
            ),
        )

    async def trim_extend_members(
        self,
        corner_type: str,
        trim_points_mm: list[list[float]],
        boundary_points_mm: list[list[float]],
        boundary: str = "bodies",
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trim_extend_members using pool."""
        return await self._execute_with_pool(
            "trim_extend_members",
            lambda adapter: adapter.trim_extend_members(
                corner_type, trim_points_mm, boundary_points_mm, boundary, gap_mm
            ),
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
        """Run add_end_cap using pool."""
        return await self._execute_with_pool(
            "add_end_cap",
            lambda adapter: adapter.add_end_cap(
                face_point_mm,
                thickness_mm,
                direction,
                offset_mm,
                thickness_ratio,
                chamfer_mm,
            ),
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
        """Run add_gusset using pool."""
        return await self._execute_with_pool(
            "add_gusset",
            lambda adapter: adapter.add_gusset(
                face_points_mm,
                leg1_mm,
                leg2_mm,
                thickness_mm,
                profile,
                polygon_edge_mm,
                thickness_side,
                location,
            ),
        )

    async def get_structural_member(
        self, feature_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_structural_member using pool."""
        return await self._execute_with_pool(
            "get_structural_member",
            lambda adapter: adapter.get_structural_member(feature_name),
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
        """Run edit_structural_member using pool."""
        return await self._execute_with_pool(
            "edit_structural_member",
            lambda adapter: adapter.edit_structural_member(
                feature_name, size, standard, profile_type, groups, pierce_point
            ),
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
        """Run create_weldment_profile using pool."""
        return await self._execute_with_pool(
            "create_weldment_profile",
            lambda adapter: adapter.create_weldment_profile(
                sketch_name, standard, profile_type, size, description, overwrite
            ),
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
        """Run manage_cut_list using pool."""
        return await self._execute_with_pool(
            "manage_cut_list",
            lambda adapter: adapter.manage_cut_list(
                folder, rename_to, properties, exclude, automatic, automatic_update
            ),
        )

    async def insert_weldment_cut_list(
        self,
        view_name: str,
        template_path: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run insert_weldment_cut_list using pool."""
        return await self._execute_with_pool(
            "insert_weldment_cut_list",
            lambda adapter: adapter.insert_weldment_cut_list(
                view_name, template_path, x_mm, y_mm
            ),
        )

    async def add_3d_arc(
        self,
        start_mm: list[float],
        through_mm: list[float],
        end_mm: list[float],
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_3d_arc using pool."""
        return await self._execute_with_pool(
            "add_3d_arc",
            lambda adapter: adapter.add_3d_arc(start_mm, through_mm, end_mm),
        )

    async def get_sketch_lengths(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_sketch_lengths using pool."""
        return await self._execute_with_pool(
            "get_sketch_lengths",
            lambda adapter: adapter.get_sketch_lengths(sketch_name),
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
        """Run trim_members_to_plane using pool."""
        return await self._execute_with_pool(
            "trim_members_to_plane",
            lambda adapter: adapter.trim_members_to_plane(
                member_points_mm, face_point_mm, point_mm, normal, extend, gap_mm
            ),
        )

    async def miter_corner(
        self,
        sketch_name: str,
        segments: list[str],
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Run miter_corner using pool."""
        return await self._execute_with_pool(
            "miter_corner",
            lambda adapter: adapter.miter_corner(sketch_name, segments, gap_mm),
        )

    async def get_component_mass_properties(
        self, components: list[str] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """get_component_mass_properties using pool."""
        return await self._execute_with_pool(
            "get_component_mass_properties",
            lambda adapter: adapter.get_component_mass_properties(components),
        )

    async def override_mass_properties(
        self,
        mass_kg: float | None = None,
        center_of_mass_mm: list[float] | None = None,
        clear: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """override_mass_properties using pool."""
        return await self._execute_with_pool(
            "override_mass_properties",
            lambda adapter: adapter.override_mass_properties(
                mass_kg, center_of_mass_mm, clear
            ),
        )

    async def add_bounding_box(
        self,
        plane: str | None = None,
        include_hidden_bodies: bool = False,
        include_surfaces: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """add_bounding_box using pool."""
        return await self._execute_with_pool(
            "add_bounding_box",
            lambda adapter: adapter.add_bounding_box(
                plane, include_hidden_bodies, include_surfaces
            ),
        )

    async def set_model_section(
        self, plane: str, offset_mm: float = 0.0, reverse: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """set_model_section using pool."""
        return await self._execute_with_pool(
            "set_model_section",
            lambda adapter: adapter.set_model_section(plane, offset_mm, reverse),
        )

    async def clear_model_section(self) -> AdapterResult[dict[str, Any]]:
        """clear_model_section using pool."""
        return await self._execute_with_pool(
            "clear_model_section",
            lambda adapter: adapter.clear_model_section(),
        )

    async def set_view(
        self,
        orientation: str | None = None,
        zoom_to_fit: bool = True,
        display_mode: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """set_view using pool."""
        return await self._execute_with_pool(
            "set_view",
            lambda adapter: adapter.set_view(orientation, zoom_to_fit, display_mode),
        )

    async def get_view(self) -> AdapterResult[dict[str, Any]]:
        """get_view using pool."""
        return await self._execute_with_pool(
            "get_view", lambda adapter: adapter.get_view()
        )

    async def get_body_mass_properties(
        self,
        body_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_body_mass_properties using pool."""
        return await self._execute_with_pool(
            "get_body_mass_properties",
            lambda adapter: adapter.get_body_mass_properties(body_points_mm),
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
        """Run create_extruded_surface using pool."""
        return await self._execute_with_pool(
            "create_extruded_surface",
            lambda adapter: adapter.create_extruded_surface(
                sketch_name, depth_mm, end_condition, reverse, depth2_mm, cap_ends
            ),
        )

    async def create_revolved_surface(
        self,
        sketch_name: str,
        angle_deg: float = 360.0,
        reverse: bool = False,
        mid_plane: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_revolved_surface using pool."""
        return await self._execute_with_pool(
            "create_revolved_surface",
            lambda adapter: adapter.create_revolved_surface(
                sketch_name, angle_deg, reverse, mid_plane
            ),
        )

    async def create_planar_surface(
        self,
        sketch_name: str | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_planar_surface using pool."""
        return await self._execute_with_pool(
            "create_planar_surface",
            lambda adapter: adapter.create_planar_surface(sketch_name, edge_points_mm),
        )

    async def create_lofted_surface(
        self,
        profiles: list[str],
        guide_curves: list[str] | None = None,
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_lofted_surface using pool."""
        return await self._execute_with_pool(
            "create_lofted_surface",
            lambda adapter: adapter.create_lofted_surface(
                profiles, guide_curves, closed
            ),
        )

    async def create_boundary_boss(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_boss using pool."""
        return await self._execute_with_pool(
            "create_boundary_boss",
            lambda adapter: adapter.create_boundary_boss(direction1, direction2),
        )

    async def create_boundary_cut(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_cut using pool."""
        return await self._execute_with_pool(
            "create_boundary_cut",
            lambda adapter: adapter.create_boundary_cut(direction1, direction2),
        )

    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_boundary_surface using pool."""
        return await self._execute_with_pool(
            "create_boundary_surface",
            lambda adapter: adapter.create_boundary_surface(
                direction1, direction2, end_conditions
            ),
        )

    async def create_curve_through_points(
        self,
        points_mm: list[list[float]],
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_curve_through_points using pool."""
        return await self._execute_with_pool(
            "create_curve_through_points",
            lambda adapter: adapter.create_curve_through_points(points_mm, closed),
        )

    async def create_projected_curve(
        self,
        sketch_name: str,
        onto_sketch: str | None = None,
        face_points_mm: list[list[float]] | None = None,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_projected_curve using pool."""
        return await self._execute_with_pool(
            "create_projected_curve",
            lambda adapter: adapter.create_projected_curve(
                sketch_name, onto_sketch, face_points_mm, reverse
            ),
        )

    async def create_composite_curve(
        self,
        sketch_names: list[str] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_composite_curve using pool."""
        return await self._execute_with_pool(
            "create_composite_curve",
            lambda adapter: adapter.create_composite_curve(
                sketch_names, edge_points_mm
            ),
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
        """Run create_helix using pool."""
        return await self._execute_with_pool(
            "create_helix",
            lambda adapter: adapter.create_helix(
                sketch_name,
                defined_by,
                height_mm,
                pitch_mm,
                revolutions,
                clockwise,
                reverse,
                start_angle_deg,
            ),
        )

    async def list_surface_bodies(
        self,
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_surface_bodies using pool."""
        return await self._execute_with_pool(
            "list_surface_bodies",
            lambda adapter: adapter.list_surface_bodies(),
        )

    async def knit_surfaces(
        self,
        surface_names: list[str],
        create_solid: bool = False,
        merge_entities: bool = True,
        gap_tolerance_mm: float = 0.0025,
    ) -> AdapterResult[dict[str, Any]]:
        """Run knit_surfaces using pool."""
        return await self._execute_with_pool(
            "knit_surfaces",
            lambda adapter: adapter.knit_surfaces(
                surface_names, create_solid, merge_entities, gap_tolerance_mm
            ),
        )

    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_filled_surface using pool."""
        return await self._execute_with_pool(
            "create_filled_surface",
            lambda adapter: adapter.create_filled_surface(
                edge_points_mm, curvature_control, optimize_surface
            ),
        )

    async def thicken_surface(
        self,
        surface_name: str,
        thickness_mm: float,
        side: str = "side1",
        fill_volume: bool = False,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run thicken_surface using pool."""
        return await self._execute_with_pool(
            "thicken_surface",
            lambda adapter: adapter.thicken_surface(
                surface_name, thickness_mm, side, fill_volume, merge_result
            ),
        )

    async def trim_surface(
        self,
        pieces_mm: list[list[float]],
        trim_tool: str | None = None,
        mutual_surfaces: list[str] | None = None,
        keep_pieces: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run trim_surface using pool."""
        return await self._execute_with_pool(
            "trim_surface",
            lambda adapter: adapter.trim_surface(
                pieces_mm, trim_tool, mutual_surfaces, keep_pieces
            ),
        )

    async def untrim_surface(
        self,
        face_point_mm: list[float],
        edges: str = "all",
        distance_pct: float = 0.0,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run untrim_surface using pool."""
        return await self._execute_with_pool(
            "untrim_surface",
            lambda adapter: adapter.untrim_surface(
                face_point_mm, edges, distance_pct, merge_result
            ),
        )

    async def extend_surface(
        self,
        distance_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face_point_mm: list[float] | None = None,
        extend_type: str = "same_surface",
    ) -> AdapterResult[dict[str, Any]]:
        """Run extend_surface using pool."""
        return await self._execute_with_pool(
            "extend_surface",
            lambda adapter: adapter.extend_surface(
                distance_mm, edge_points_mm, face_point_mm, extend_type
            ),
        )

    async def offset_surface(
        self,
        face_points_mm: list[list[float]],
        distance_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run offset_surface using pool."""
        return await self._execute_with_pool(
            "offset_surface",
            lambda adapter: adapter.offset_surface(
                face_points_mm, distance_mm, reverse
            ),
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
        """Run move_face using pool."""
        return await self._execute_with_pool(
            "move_face",
            lambda adapter: adapter.move_face(
                face_points_mm,
                move_type,
                distance_mm,
                translate_mm,
                origin_mm,
                angles_deg,
            ),
        )

    async def delete_face(
        self,
        face_points_mm: list[list[float]],
        mode: str = "delete",
    ) -> AdapterResult[dict[str, Any]]:
        """Run delete_face using pool."""
        return await self._execute_with_pool(
            "delete_face",
            lambda adapter: adapter.delete_face(face_points_mm, mode),
        )

    async def cut_with_surface(
        self,
        surface_name: str,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run cut_with_surface using pool."""
        return await self._execute_with_pool(
            "cut_with_surface",
            lambda adapter: adapter.cut_with_surface(surface_name, flip),
        )

    async def create_swept_surface(
        self,
        profile: str,
        path: str,
        guide_curves: list[str] | None = None,
        guide_edge_points_mm: list[list[float]] | None = None,
        orientation: str = "follow_path",
    ) -> AdapterResult[dict[str, Any]]:
        """Run create_swept_surface using pool."""
        return await self._execute_with_pool(
            "create_swept_surface",
            lambda adapter: adapter.create_swept_surface(
                profile, path, guide_curves, guide_edge_points_mm, orientation
            ),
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
        """Run add_surface_fillet using pool."""
        return await self._execute_with_pool(
            "add_surface_fillet",
            lambda adapter: adapter.add_surface_fillet(
                radius_mm,
                edge_points_mm,
                face1_points_mm,
                face2_points_mm,
                side_point_mm,
                profile,
                rho,
            ),
        )

    async def list_edges(
        self,
        body: str | None = None,
        open_only: bool = False,
        samples: int = 0,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """Run list_edges using pool."""
        return await self._execute_with_pool(
            "list_edges",
            lambda adapter: adapter.list_edges(body, open_only, samples, limit),
        )

    async def mirror_surface(
        self,
        surface_names: list[str],
        mirror_plane: str,
        knit: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Run mirror_surface using pool."""
        return await self._execute_with_pool(
            "mirror_surface",
            lambda adapter: adapter.mirror_surface(surface_names, mirror_plane, knit),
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
        """Run trace_sketch_picture using pool."""
        return await self._execute_with_pool(
            "trace_sketch_picture",
            lambda adapter: adapter.trace_sketch_picture(
                sketch_name, side, threshold, pixel_box, max_points, picture_index
            ),
        )

    async def get_sketch_geometry(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Run get_sketch_geometry using pool."""
        return await self._execute_with_pool(
            "get_sketch_geometry",
            lambda adapter: adapter.get_sketch_geometry(sketch_name),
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
        """Run create_ruled_surface using pool."""
        return await self._execute_with_pool(
            "create_ruled_surface",
            lambda adapter: adapter.create_ruled_surface(
                edge_points_mm,
                ruled_type,
                distance_mm,
                reference_plane,
                angle_deg,
                flip,
            ),
        )

    async def delete_hole(
        self,
        edge_points_mm: list[list[float]],
    ) -> AdapterResult[dict[str, Any]]:
        """Run delete_hole using pool."""
        return await self._execute_with_pool(
            "delete_hole",
            lambda adapter: adapter.delete_hole(edge_points_mm),
        )

    async def measure_cavity_volume(
        self,
        level_mm: float,
        axis: str = "y",
    ) -> AdapterResult[dict[str, Any]]:
        """Run measure_cavity_volume using pool."""
        return await self._execute_with_pool(
            "measure_cavity_volume",
            lambda adapter: adapter.measure_cavity_volume(level_mm, axis),
        )

    async def add_unfold(
        self,
        fixed_face_point_mm: list[float],
        bend_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_unfold using pool."""
        return await self._execute_with_pool(
            "add_unfold",
            lambda adapter: adapter.add_unfold(fixed_face_point_mm, bend_points_mm),
        )

    async def add_fold(
        self,
        fixed_face_point_mm: list[float],
        bend_names: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run add_fold using pool."""
        return await self._execute_with_pool(
            "add_fold",
            lambda adapter: adapter.add_fold(fixed_face_point_mm, bend_names),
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
        """Run convert_to_sheet_metal using pool."""
        return await self._execute_with_pool(
            "convert_to_sheet_metal",
            lambda adapter: adapter.convert_to_sheet_metal(
                fixed_face_point_mm,
                thickness_mm,
                bend_radius_mm,
                bend_edge_points_mm,
                reverse_thickness,
                rip_gap_mm,
                corner_type,
                overlap_ratio,
            ),
        )

    async def insert_forming_tool(
        self,
        tool: str,
        face_point_mm: list[float],
        rotation_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run insert_forming_tool using pool."""
        return await self._execute_with_pool(
            "insert_forming_tool",
            lambda adapter: adapter.insert_forming_tool(
                tool, face_point_mm, rotation_deg, flip
            ),
        )

    async def pattern_forming_tool(
        self,
        feature_name: str,
        direction: list[float],
        spacing_mm: float,
        count: int,
    ) -> AdapterResult[dict[str, Any]]:
        """Run pattern_forming_tool using pool."""
        return await self._execute_with_pool(
            "pattern_forming_tool",
            lambda adapter: adapter.pattern_forming_tool(
                feature_name, direction, spacing_mm, count
            ),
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
        """Run edit_flange_profile using pool."""
        return await self._execute_with_pool(
            "edit_flange_profile",
            lambda adapter: adapter.edit_flange_profile(
                feature_name,
                start_offset_mm,
                end_offset_mm,
                length_mm,
                profile_mm,
                relief_type,
                relief_width_mm,
                relief_depth_mm,
            ),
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
        """Run set_bend_radius using pool."""
        return await self._execute_with_pool(
            "set_bend_radius",
            lambda adapter: adapter.set_bend_radius(
                feature_name,
                radius_mm,
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            ),
        )

    async def apply_gauge_table(
        self,
        gauge_table_path: str,
        gauge: str,
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Run apply_gauge_table using pool."""
        return await self._execute_with_pool(
            "apply_gauge_table",
            lambda adapter: adapter.apply_gauge_table(
                gauge_table_path, gauge, bend_radius_mm
            ),
        )

    async def check_flat_pattern(self) -> AdapterResult[dict[str, Any]]:
        """Run check_flat_pattern using pool."""
        return await self._execute_with_pool(
            "check_flat_pattern", lambda adapter: adapter.check_flat_pattern()
        )

    async def insert_model_dimensions(
        self,
        view_name: str | None = None,
        include_hole_wizard: bool = True,
        features: list[str] | None = None,
        marked_only: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Bring model dimensions into drawing views using pool."""
        return await self._execute_with_pool(
            "insert_model_dimensions",
            lambda adapter: adapter.insert_model_dimensions(
                view_name, include_hole_wizard, features, marked_only
            ),
        )

    async def arrange_dimensions(
        self,
        view_name: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Move drawing dimensions so none overlaps, then verify using pool."""
        return await self._execute_with_pool(
            "arrange_dimensions",
            lambda adapter: adapter.arrange_dimensions(view_name),
        )

    async def insert_bom_table(
        self,
        view_name: str,
        template_path: str | None = None,
        bom_type: str = "top_level_only",
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a BOM table anchored to an assembly drawing view using pool."""
        return await self._execute_with_pool(
            "insert_bom_table",
            lambda adapter: adapter.insert_bom_table(
                view_name, template_path, bom_type, x_mm, y_mm
            ),
        )

    async def set_sheet_scale(
        self,
        numerator: float,
        denominator: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Set the active drawing sheet's scale using pool."""
        return await self._execute_with_pool(
            "set_sheet_scale",
            lambda adapter: adapter.set_sheet_scale(numerator, denominator),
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
        """Add a GD&T feature control frame using pool."""
        return await self._execute_with_pool(
            "add_gtol",
            lambda adapter: adapter.add_gtol(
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
        )

    async def add_datum_tag(
        self,
        label: str,
        attach_at_mm: tuple[float, float],
        x_mm: float,
        y_mm: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a datum feature symbol using pool."""
        return await self._execute_with_pool(
            "add_datum_tag",
            lambda adapter: adapter.add_datum_tag(label, attach_at_mm, x_mm, y_mm),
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
        """Create a complete standard A3 drawing using pool."""
        return await self._execute_with_pool(
            "create_standard_drawing",
            lambda adapter: adapter.create_standard_drawing(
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
        )


class ConnectionPool:
    """Legacy alias class expected by tests.

    Args:
        create_connection (Callable[[], object | Awaitable[object]]): Factory callable used
                                                                      to create a
                                                                      connection.
        max_size (int): Maximum number of items allowed in the pool. Defaults to 3.
        timeout (float): Maximum time to wait in seconds. Defaults to 30.0.

    Attributes:
        _create_connection (Any): The create connection value.
        _max_size (Any): The max size value.
        _timeout (Any): The timeout value.
    """

    def __init__(
        self,
        create_connection: Callable[[], object | Awaitable[object]],
        max_size: int = 3,
        timeout: float = 30.0,
    ) -> None:
        """Initialize the connection pool.

        Args:
            create_connection (Callable[[], object | Awaitable[object]]): Factory callable used
                                                                          to create a
                                                                          connection.
            max_size (int): Maximum number of items allowed in the pool. Defaults to 3.
            timeout (float): Maximum time to wait in seconds. Defaults to 30.0.

        Returns:
            None: None.
        """
        self._create_connection = create_connection
        self._max_size = max_size
        self._timeout = timeout
        self._available: list[object] = []
        self._in_use: set[int] = set()
        self._all_connections: list[object] = []

    @property
    def size(self) -> int:
        """Provide size support for the connection pool.

        Returns:
            int: The computed numeric result.
        """
        return len(self._all_connections)

    @property
    def active_connections(self) -> int:
        """Provide active connections support for the connection pool.

        Returns:
            int: The computed numeric result.
        """
        return len(self._in_use)

    async def _new_connection(self) -> object:
        """Build internal new connection.

        Returns:
            object: The result produced by the operation.
        """
        conn = self._create_connection()
        if asyncio.iscoroutine(conn):
            conn = await conn
        self._all_connections.append(conn)
        return conn

    async def acquire(self) -> object:
        """Provide acquire support for the connection pool.

        Returns:
            object: The result produced by the operation.

        Raises:
            TimeoutError: No connection available within timeout.
        """
        if self._available:
            conn = self._available.pop()
            self._in_use.add(id(conn))
            return conn

        if len(self._all_connections) < self._max_size:
            conn = await self._new_connection()
            self._in_use.add(id(conn))
            return conn

        end_time = time.time() + self._timeout
        while time.time() < end_time:
            if self._available:
                conn = self._available.pop()
                self._in_use.add(id(conn))
                return conn
            await asyncio.sleep(0.01)

        raise TimeoutError("No connection available within timeout")

    async def release(self, conn: object) -> None:
        """Provide release support for the connection pool.

        Args:
            conn (object): The conn value.

        Returns:
            None: None.
        """
        conn_id = id(conn)
        if conn_id in self._in_use:
            self._in_use.remove(conn_id)
            self._available.append(conn)

    async def cleanup(self) -> None:
        """Provide cleanup support for the connection pool.

        Returns:
            None: None.
        """
        for conn in self._all_connections:
            close = getattr(conn, "close", None)
            if close is None:
                continue
            result = close()
            if asyncio.iscoroutine(result):
                await result

        self._available.clear()
        self._in_use.clear()
        self._all_connections.clear()
