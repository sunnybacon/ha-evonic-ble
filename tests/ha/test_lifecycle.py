"""Exercise real Home Assistant setup, services and reload with a simulated fire."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock, call, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.evonic_ble.protocol import FireState

FIRE = FireState(
    power=True,
    schedule_mode=0,
    target_temperature=22,
    heat_level=1,
    brightness=35,
    room_temperature=20.5,
)


@pytest.fixture
async def fire_entry(hass: HomeAssistant):
    execute = AsyncMock(return_value=FIRE)
    entry = MockConfigEntry(
        domain="evonic_ble", title="Test Fire", data={"address": "AA:BB:CC:DD:EE:01"}
    )
    entry.add_to_hass(hass)
    # Keep the real config entry and platforms, without opening a local radio.
    with (
        patch("homeassistant.components.bluetooth.async_setup", return_value=True),
        patch("custom_components.evonic_ble.check_monitor_access"),
        patch("custom_components.evonic_ble.coordinator.EvonicTransport") as transport,
    ):
        transport.return_value.execute = execute
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entities = {
            item.domain: item.entity_id
            for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        }
        assert set(entities) == {"climate", "number"}
        assert hass.states.get(entities["climate"]).state == "heat"
        assert hass.states.get(entities["number"]).state == "35"
        execute.assert_awaited_once_with()
        yield entry, entities, execute


async def test_reload_cancels_active_command_and_discards_queued_change(
    hass: HomeAssistant, fire_entry
) -> None:
    entry, entities, execute = fire_entry
    old = entry.runtime_data
    started = asyncio.Event()
    finished = asyncio.Event()
    queued = asyncio.Event()
    physical = FIRE

    async def execute_command(**values):
        nonlocal physical
        if values == {"brightness": 40}:
            physical = replace(physical, brightness=40)
            started.set()
            try:
                await asyncio.Future()
            finally:
                finished.set()
        return physical

    execute.side_effect = execute_command
    original_changed = old.commands.changed

    def on_queue_change():
        original_changed()
        if old.commands.attributes["pending_brightness"] == 70:
            queued.set()

    old.commands.changed = on_queue_change
    async with asyncio.TaskGroup() as tasks:

        async def request(value: int) -> None:
            with pytest.raises(
                ServiceValidationError, match="cancelled during integration shutdown"
            ):
                await hass.services.async_call(
                    "number",
                    "set_value",
                    {"entity_id": entities["number"], "value": value},
                    blocking=True,
                )

        tasks.create_task(request(40))
        async with asyncio.timeout(5):
            await started.wait()
            tasks.create_task(request(70))
            await queued.wait()
            assert await hass.config_entries.async_reload(entry.entry_id)

    await hass.async_block_till_done()
    assert finished.is_set()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not old
    assert hass.states.get(entities["number"]).state == "40"
    assert execute.await_args_list == [call(), call(brightness=40), call()]


async def test_lost_command_reply_recovers_with_a_status_read(
    hass: HomeAssistant, fire_entry
) -> None:
    _, entities, execute = fire_entry
    recovery_completed = asyncio.Event()
    physical = FIRE

    async def execute_command(**values):
        nonlocal physical
        if values == {"brightness": 45}:
            physical = replace(physical, brightness=45)
            raise ConnectionError("Bluetooth dropped after the write")
        await recovery_completed.wait()
        return physical

    execute.side_effect = execute_command
    try:
        with pytest.raises(HomeAssistantError, match="Fire command was not confirmed"):
            await hass.services.async_call(
                "number",
                "set_value",
                {"entity_id": entities["number"], "value": 45},
                blocking=True,
            )
        assert hass.states.get(entities["number"]).state == STATE_UNAVAILABLE
        assert hass.states.get(entities["climate"]).state == STATE_UNAVAILABLE
    finally:
        recovery_completed.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(entities["number"]).state == "45"
    assert hass.states.get(entities["climate"]).state == "heat"
    assert execute.await_args_list == [call(), call(brightness=45), call()]
