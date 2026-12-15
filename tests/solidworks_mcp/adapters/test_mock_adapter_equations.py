"""Mock-adapter parity for global variables and equations."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

WIDTH = '"Width" = 60'
DRIVER = '"D1@Sketch1" = "Width"'


async def _part() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    return adapter


@pytest.mark.asyncio
async def test_a_width_driven_by_a_variable() -> None:
    adapter = await _part()

    width = await adapter.add_equation(WIDTH)
    driver = await adapter.add_equation(DRIVER)
    driven = (await adapter.get_dimension("D1@Sketch1")).data
    edited = await adapter.edit_equation('"Width" = 80', name="width")
    listed = await adapter.list_equations()
    deleted = await adapter.delete_equation(name="d1@sketch1")
    kept = (await adapter.get_dimension("D1@Sketch1")).data

    assert width.data["index"] == 0 and width.data["global_variable"] is True
    assert driver.data["value"] == 60.0 and driven == 60.0
    assert edited.data["previous"] == WIDTH and edited.data["value"] == 80.0
    assert [r["value"] for r in listed.data["equations"]] == [80.0, 80.0]
    assert listed.data["count"] == 2
    assert deleted.data["equation"] == DRIVER
    assert [r["equation"] for r in deleted.data["equations"]] == ['"Width" = 80']
    assert kept == 80.0  # the width keeps its last value


@pytest.mark.asyncio
async def test_refusals_leave_the_list_unchanged() -> None:
    adapter = await _part()
    await adapter.add_equation(WIDTH)
    await adapter.add_equation(DRIVER)

    bad_text = await adapter.add_equation("Width = 60")
    unknown = await adapter.add_equation('"D9@Nothing" = 5')
    again = await adapter.add_equation('"WIDTH" = 1')
    bad_edit = await adapter.edit_equation("nope", index=0)
    no_target = await adapter.edit_equation('"Width" = 1')
    missing = await adapter.edit_equation('"Width" = 1', index=9)
    clash = await adapter.edit_equation(WIDTH, index=1)
    loop = await adapter.edit_equation('"Width" = "D1@Sketch1"', index=0)
    used = await adapter.delete_equation(name="Width")
    both = await adapter.delete_equation(0, "Width")
    nope = await adapter.delete_equation(name="Nope")
    listed = await adapter.list_equations()

    assert 'equation must read "Name"' in (bad_text.error or "")
    assert (unknown.error or "").startswith(
        "SOLIDWORKS refused the equation '\"D9@Nothing\" = 5' "
        "(unknown dimension 'D9@Nothing'): an unknown name"
    )
    assert "already has an equation for 'Width'" in (again.error or "")
    assert 'equation must read "Name"' in (bad_edit.error or "")
    assert "index or its name" in (no_target.error or "")
    assert "No equation at index 9" in (missing.error or "")
    assert "already has an equation for 'Width'" in (clash.error or "")
    assert (loop.error or "").startswith(
        "SOLIDWORKS kept '\"Width\" = 60' and did not apply"
    )
    assert "'Width' is used by 1: " in (used.error or "")
    assert "index or its name" in (both.error or "")
    assert "No equation named 'Nope'" in (nope.error or "")
    assert [r["equation"] for r in listed.data["equations"]] == [WIDTH, DRIVER]


@pytest.mark.asyncio
async def test_equations_apply_to_every_configuration() -> None:
    adapter = await _part()
    await adapter.add_configuration("Long")
    await adapter.set_dimension_in_configurations("D1@Sketch1", 25.0, "this")

    await adapter.add_equation('"D1@Sketch1" = 33')
    long = await adapter.get_dimension_in_configuration("D1@Sketch1", "Long")
    default = await adapter.get_dimension_in_configuration("D1@Sketch1", "Default")

    assert long.data["value"] == 33.0 and default.data["value"] == 33.0


@pytest.mark.asyncio
async def test_equations_need_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()

    results = [
        await adapter.list_equations(),
        await adapter.add_equation(WIDTH),
        await adapter.edit_equation(WIDTH, index=0),
        await adapter.delete_equation(index=0),
    ]

    assert all(not r.is_success for r in results)


@pytest.mark.asyncio
async def test_equations_from_a_file(tmp_path) -> None:  # noqa: ANN001
    adapter = await _part()
    await adapter.add_equation(WIDTH)
    await adapter.add_equation(DRIVER)
    file = tmp_path / "sizes.txt"
    file.write_text('"Width"= 70\n\n"Depth"= 5\n"D9@Nothing"= 1\n', encoding="utf-8")

    linked = await adapter.link_equation_file(str(file))
    driven = (await adapter.get_dimension("D1@Sketch1")).data
    listed = await adapter.list_equations()
    unlinked = await adapter.link_equation_file(link=False)
    bad = await adapter.link_equation_file(str(tmp_path / "gone.txt"))
    drawing = MockSolidWorksAdapter({})
    await drawing.connect()
    await drawing.create_assembly()
    refused = await drawing.link_equation_file(str(file))

    assert linked.data["linked"] is True
    assert linked.data["not_taken"] == ["D9@Nothing"]
    assert [r["equation"] for r in linked.data["equations"]] == [
        '"Width"= 70',
        DRIVER,
        '"Depth"= 5',
    ]
    assert driven == 70.0
    assert listed.data["linked_file"] == str(file.resolve())
    assert unlinked.data["linked"] is False
    assert unlinked.data["file"] == str(file.resolve())
    assert "No equation file at" in (bad.error or "")
    assert refused.status.value == "error"
