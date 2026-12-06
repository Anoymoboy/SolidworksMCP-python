"""The print tool on the mock adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.tools.export import PrintDocumentInput, register_export_tools


def test_inputs_validate(tmp_path: Path) -> None:
    made = PrintDocumentInput(
        printer=" PDF ", sheets=[1, 2], output_file=str(tmp_path / "a.pdf")
    )
    assert (made.printer, made.sheets) == ("PDF", [1, 2])
    for kwargs in ({"sheets": "some"}, {"copies": 0}, {"output_file": "a.pdf"}):
        with pytest.raises(ValueError):
            PrintDocumentInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config, tmp_path: Path) -> None:  # noqa: ANN001
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    out = str(tmp_path / "a.pdf")

    pdf = await tools["print_document"]({"sheets": [1, 2], "output_file": out})
    asks = await tools["print_document"]({})

    assert pdf["message"] == (
        f"Printed 1 copy(ies) of sheets 1-2 on Microsoft Print to PDF to {out} (2 page(s))"
    )
    assert asks["status"] == "error" and asks["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_paper_and_parts(mcp_server, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    class _Paper:
        async def print_document(self, *args: Any) -> AdapterResult[Any]:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "printer": "Laser",
                    "sheets": None,
                    "copies": 3,
                    "output_file": None,
                },
            )

    await register_export_tools(mcp_server, _Paper(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    sent = await tools["print_document"]({"copies": 3})

    assert sent["message"] == "Printed 3 copy(ies) on Laser"
