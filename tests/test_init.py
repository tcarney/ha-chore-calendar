"""Tests for Chore Calendar integration setup and teardown."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from custom_components.chore_calendar import _card_mtime
from custom_components.chore_calendar.const import DOMAIN, STORAGE_VERSION
from homeassistant.config_entries import ConfigEntryState


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_setup_entry(hass, mock_config_entry):
    """Test that the integration loads successfully."""
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_unload_entry(hass, mock_config_entry):
    """Test that the integration unloads cleanly."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_remove_entry_deletes_storage(hass, hass_storage, mock_config_entry):
    """Test that removing a list deletes its storage file."""
    key = f"{DOMAIN}.{mock_config_entry.entry_id}"
    hass_storage[key] = {
        "version": STORAGE_VERSION,
        "minor_version": 1,
        "key": key,
        "data": {"completed_cleared_at": None, "items": []},
    }
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    await hass.config_entries.async_remove(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert key not in hass_storage


def test_card_mtime_missing_file(tmp_path: Path) -> None:
    """Test that a missing card file returns None."""
    assert _card_mtime(tmp_path / "missing.js") is None


def test_card_mtime_existing_file(tmp_path: Path) -> None:
    """Test that an existing card file returns its mtime in whole seconds."""
    card = tmp_path / "card.js"
    card.write_text("")
    os.utime(card, (1_700_000_000.9, 1_700_000_000.9))
    assert _card_mtime(card) == 1_700_000_000
