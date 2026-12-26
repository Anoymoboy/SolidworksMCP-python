"""Shared input model compatibility helpers for tool schemas.

This module centralizes test/backward-compat parsing behavior so individual tool modules
stay focused on domain fields.
"""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class CompatInput(BaseModel):
    """Base schema allowing legacy/extra fields used by existing tests.

    The tool boundary names every extra field in the reply as not used, except
    those in ``adapter_extras``.

    Attributes:
        model_config (Any): The model config value.
        adapter_extras (ClassVar[frozenset[str]]): Undeclared fields the tool
            passes on and the adapter reads.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)
    adapter_extras: ClassVar[frozenset[str]] = frozenset()
