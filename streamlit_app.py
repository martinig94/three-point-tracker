"""Streamlit app to log made three-point shots and track the season goal."""

import os
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import Engine, create_engine

from three_point_tracker.stats import (
    cumulative_totals,
    required_weekly_pace,
    weekly_totals,
    weekly_trends,
)
from three_point_tracker.storage import (
    apply_edits,
    create_tables,
    load_shots,
    log_shots,
)

PLAYERS = ("Giulia", "Martina")
UNASSIGNED = "Not specified"
SCORERS = (*PLAYERS, UNASSIGNED)
TEAM = "Together"
GOAL = 250
SEASON_END = date(2027, 5, 31)
DEFAULT_DATABASE_URL = "sqlite:///shots.db"


@st.cache_resource
def get_engine() -> Engine:
    """Connect to the database named by DATABASE_URL and ensure its schema.

    Returns:
        SQLAlchemy engine shared by all sessions
    """
    engine = create_engine(
        os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL), pool_pre_ping=True
    )
    create_tables(engine)
    return engine


st.set_page_config(
    page_title="Three-point tracker", page_icon=":material/sports_basketball:"
)
st.title("Three-point tracker")
st.caption(f"Goal: {GOAL} made threes together by {SEASON_END:%d %B %Y}")

engine = get_engine()
if engine.dialect.name == "sqlite":
    st.warning(
        "DATABASE_URL is not set, so entries go to a local file. On Streamlit "
        "Cloud that file is erased whenever the app restarts or sleeps.",
        title="Entries are not saved permanently",
        icon=":material/warning:",
    )

with st.form("log_shots", border=True):
    player = st.segmented_control(
        "Made by", SCORERS, default=SCORERS[0], required=True, key="player"
    )
    shot_date = st.date_input("Date", max_value="today", key="shot_date")
    made = st.number_input("Threes made", min_value=0, step=1, key="made")
    if st.form_submit_button("Save", type="primary", icon=":material/save:"):
        log_shots(engine, player, shot_date, made)
        st.toast(f"Saved {made} threes ({player}) on {shot_date:%d %b}")

shots = load_shots(engine)
if shots.empty:
    st.info("No shots logged yet. Add the first entry above.")
    st.stop()

with (
    st.expander("Edit previous entries", icon=":material/edit:"),
    st.form("edit_shots", border=False),
):
    entries = shots.sort_values(["shot_date", "player"], ascending=[False, True])
    edited_entries = st.data_editor(
        entries,
        column_config={
            "shot_date": st.column_config.DateColumn("Date", format="DD MMM YYYY"),
            "player": st.column_config.TextColumn("Made by"),
            "made": st.column_config.NumberColumn(
                "Threes made", min_value=0, step=1, required=True
            ),
        },
        column_order=["shot_date", "player", "made"],
        disabled=["shot_date", "player"],
        num_rows="delete",
        hide_index=True,
        key="entries_editor",
        alt="Logged entries, editable",
    )
    st.caption("Change a count, or select rows and delete them, then save.")
    if st.form_submit_button("Save changes", icon=":material/save:"):
        apply_edits(engine, entries, edited_entries)
        st.rerun()

team_shots = (
    shots.groupby("shot_date", as_index=False)["made"].sum().assign(player=TEAM)
)
all_shots = pd.concat([team_shots, shots])
weekly = weekly_totals(all_shots)
team_weekly = weekly.loc[weekly["player"] == TEAM, "made"]
team_trend = weekly_trends(weekly)[TEAM]
totals = all_shots.groupby("player")["made"].sum()

with st.container(border=True):
    total_column, average_column, pace_column = st.columns(3)
    total_column.metric(
        "Total made",
        f"{totals[TEAM]} / {GOAL}",
        delta=", ".join(f"{name} {totals[name]}" for name in totals.index.drop(TEAM)),
        delta_arrow="off",
        delta_color="off",
    )
    average_column.metric(
        "Weekly average",
        f"{team_weekly.mean():.1f}",
        delta=f"{team_trend:+.1f} per week",
        delta_arrow="off" if team_trend == 0 else "auto",
        delta_color="off" if team_trend == 0 else "normal",
    )
    pace = required_weekly_pace(int(totals[TEAM]), GOAL, date.today(), SEASON_END)
    pace_column.metric(
        "Needed per week",
        f"{pace:.1f}",
        delta=f"{max(GOAL - totals[TEAM], 0)} to go",
        delta_arrow="off",
        delta_color="off",
    )

series_order = [TEAM, *SCORERS]
series_color = alt.Color("player:N", title=None, scale=alt.Scale(domain=series_order))

st.subheader("Progress towards the goal")
progress = (
    alt.Chart(cumulative_totals(all_shots))
    .mark_line(point=True)
    .encode(
        x=alt.X("shot_date:T", title="Date"),
        y=alt.Y("total:Q", title="Threes made"),
        color=series_color,
        tooltip=["player", "shot_date", "made", "total"],
    )
)
goal_line = (
    alt.Chart(pd.DataFrame({"goal": [GOAL]}))
    .mark_rule(strokeDash=[6, 4])
    .encode(y="goal:Q")
)
st.altair_chart(progress + goal_line, alt=f"Cumulative threes made against {GOAL}")

st.subheader("Weekly breakdown")
weekly_lines = (
    alt.Chart(weekly)
    .mark_line(point=True)
    .encode(
        x=alt.X("week_start:T", title="Week starting"),
        y=alt.Y("made:Q", title="Threes made"),
        color=series_color,
        tooltip=["player", "week_start", "made"],
    )
)
team_trend_line = (
    alt.Chart(weekly[weekly["player"] == TEAM])
    .transform_regression("week_start", "made", groupby=["player"])
    .mark_line(strokeDash=[6, 4], opacity=0.6)
    .encode(x="week_start:T", y="made:Q", color=series_color)
)
st.caption("The dashed line shows the trend of the combined weekly total.")
st.altair_chart(
    weekly_lines + team_trend_line, alt="Threes made per week with combined trend"
)

st.subheader("Total per person")
person_totals = (
    alt.Chart(totals.drop(TEAM).reset_index())
    .mark_bar()
    .encode(
        x=alt.X(
            "player:N", title=None, sort=list(SCORERS), axis=alt.Axis(labelAngle=0)
        ),
        y=alt.Y("made:Q", title="Threes made"),
        color=series_color.legend(None),
        tooltip=["player", "made"],
    )
)
st.altair_chart(person_totals, alt="Total threes made per person")
