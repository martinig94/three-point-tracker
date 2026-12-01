"""Tests for shot persistence, run against an in-memory database."""

from collections.abc import Hashable
from datetime import date

import pandas as pd
import pytest
from sqlalchemy import Engine, create_engine

from three_point_tracker.storage import (
    apply_edits,
    create_tables,
    load_shots,
    log_shots,
)


@pytest.fixture
def engine() -> Engine:
    """In-memory SQLite engine with the schema created."""
    memory_engine = create_engine("sqlite://")
    create_tables(memory_engine)
    return memory_engine


def test_load_shots_returns_logged_entries(engine: Engine) -> None:
    log_shots(engine, "Giulia", date(2026, 11, 20), 12)

    result = load_shots(engine)

    assert result.to_dict("records") == [
        {"player": "Giulia", "shot_date": pd.Timestamp("2026-11-20"), "made": 12}
    ]


def test_log_shots_replaces_entry_for_same_player_and_date(engine: Engine) -> None:
    log_shots(engine, "Giulia", date(2026, 11, 20), 12)
    log_shots(engine, "Martina", date(2026, 11, 20), 7)

    log_shots(engine, "Giulia", date(2026, 11, 20), 15)

    result = load_shots(engine).set_index("player")["made"]
    assert result.to_dict() == {"Giulia": 15, "Martina": 7}


def test_log_shots_rejects_negative_count(engine: Engine) -> None:
    with pytest.raises(ValueError, match="non-negative"):
        log_shots(engine, "Giulia", date(2026, 11, 20), -1)


@pytest.fixture
def logged(engine: Engine) -> pd.DataFrame:
    """Three stored entries, loaded back as the editor receives them."""
    log_shots(engine, "Giulia", date(2026, 11, 20), 12)
    log_shots(engine, "Giulia", date(2026, 11, 21), 3)
    log_shots(engine, "Martina", date(2026, 11, 20), 7)
    return load_shots(engine)


def _made_by_entry(engine: Engine) -> dict[Hashable, int]:
    return load_shots(engine).set_index(["player", "shot_date"])["made"].to_dict()


def test_apply_edits_updates_changed_and_deletes_removed(
    engine: Engine, logged: pd.DataFrame
) -> None:
    is_giulia = logged["player"] == "Giulia"
    first_day = logged["shot_date"] == pd.Timestamp("2026-11-20")
    edited = logged.drop(logged[is_giulia & ~first_day].index)
    edited.loc[is_giulia & first_day, "made"] = 20

    apply_edits(engine, logged, edited)

    assert _made_by_entry(engine) == {
        ("Giulia", pd.Timestamp("2026-11-20")): 20,
        ("Martina", pd.Timestamp("2026-11-20")): 7,
    }


def test_apply_edits_without_changes_keeps_entries(
    engine: Engine, logged: pd.DataFrame
) -> None:
    apply_edits(engine, logged, logged.copy())

    assert len(load_shots(engine)) == 3


def test_apply_edits_rejects_negative_count(
    engine: Engine, logged: pd.DataFrame
) -> None:
    edited = logged.copy()
    edited.loc[edited.index[0], "made"] = -1

    with pytest.raises(ValueError, match="non-negative"):
        apply_edits(engine, logged, edited)
