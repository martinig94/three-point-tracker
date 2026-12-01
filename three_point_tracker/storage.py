"""Persistence of logged three-point shots in a SQL database."""

from datetime import date

import pandas as pd
from sqlalchemy import (
    Column,
    Date,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    and_,
    bindparam,
    delete,
    insert,
    select,
    update,
)

METADATA = MetaData()
SHOTS_TABLE = Table(
    "shots",
    METADATA,
    Column("player", String, primary_key=True),
    Column("shot_date", Date, primary_key=True),
    Column("made", Integer, nullable=False),
)


def create_tables(engine: Engine) -> None:
    """Create the shots table if it does not exist yet.

    Args:
        engine: SQLAlchemy engine connected to the tracker database
    """
    METADATA.create_all(engine)


def log_shots(engine: Engine, player: str, shot_date: date, made: int) -> None:
    """Store the shots a player made on a date, replacing any earlier entry.

    Args:
        engine: SQLAlchemy engine connected to the tracker database
        player: Name of the player who took the shots
        shot_date: Day the shots were made
        made: Number of three-point shots made on that day

    Raises:
        ValueError: If made is negative
    """
    if made < 0:
        raise ValueError(f"made must be non-negative, got {made}")
    with engine.begin() as connection:
        connection.execute(
            delete(SHOTS_TABLE).where(
                SHOTS_TABLE.c.player == player,
                SHOTS_TABLE.c.shot_date == shot_date,
            )
        )
        connection.execute(
            insert(SHOTS_TABLE).values(player=player, shot_date=shot_date, made=made)
        )


def _entry_parameters(entries: pd.DataFrame) -> list[dict[str, object]]:
    """Convert entries into bind parameters for statements keyed by entry."""
    return [
        {
            "entry_player": player,
            "entry_date": shot_date.date(),
            "entry_made": int(made),
        }
        for player, shot_date, made in zip(
            entries["player"], entries["shot_date"], entries["made"], strict=True
        )
    ]


def apply_edits(engine: Engine, original: pd.DataFrame, edited: pd.DataFrame) -> None:
    """Persist corrections made to previously logged entries.

    Rows missing from edited are deleted and rows whose made value differs
    are updated, all in one transaction.

    Args:
        engine: SQLAlchemy engine connected to the tracker database
        original: Entries as loaded, with columns player, shot_date and made
        edited: The same entries after editing, keeping the original index;
            rows may be removed and made values changed

    Raises:
        ValueError: If an edited made value is negative
    """
    removed = original.drop(edited.index)
    changed = edited[edited["made"] != original.loc[edited.index, "made"]]
    if (changed["made"] < 0).any():
        raise ValueError("made must be non-negative")
    is_entry = and_(
        SHOTS_TABLE.c.player == bindparam("entry_player"),
        SHOTS_TABLE.c.shot_date == bindparam("entry_date"),
    )
    with engine.begin() as connection:
        if not removed.empty:
            connection.execute(
                delete(SHOTS_TABLE).where(is_entry), _entry_parameters(removed)
            )
        if not changed.empty:
            connection.execute(
                update(SHOTS_TABLE)
                .where(is_entry)
                .values(made=bindparam("entry_made")),
                _entry_parameters(changed),
            )


def load_shots(engine: Engine) -> pd.DataFrame:
    """Load every logged entry.

    Args:
        engine: SQLAlchemy engine connected to the tracker database

    Returns:
        DataFrame with columns player, shot_date (datetime64) and made
    """
    return pd.read_sql(select(SHOTS_TABLE), engine, parse_dates=["shot_date"])
