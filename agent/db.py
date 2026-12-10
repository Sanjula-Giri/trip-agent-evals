"""SQLite storage for runs and per-case results."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import agent.config as config
from agent.grading import CaseResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id        TEXT PRIMARY KEY,
    git_sha       TEXT,
    model         TEXT NOT NULL,
    prompt_name   TEXT NOT NULL,
    prompt_hash   TEXT NOT NULL,
    label         TEXT,
    is_baseline   INTEGER NOT NULL DEFAULT 0,
    attempts      INTEGER NOT NULL DEFAULT 1,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS results (
    run_id      TEXT NOT NULL,
    git_sha     TEXT,
    model       TEXT NOT NULL,
    prompt_hash TEXT NOT NULL,
    case_id     TEXT NOT NULL,
    attempt     INTEGER NOT NULL DEFAULT 1,
    tools_ok    INTEGER NOT NULL,
    args_ok     INTEGER NOT NULL,
    answer_ok   INTEGER NOT NULL,
    passed      INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    group_name  TEXT,
    detail      TEXT,
    PRIMARY KEY (run_id, case_id, attempt)
);

CREATE INDEX IF NOT EXISTS idx_results_run ON results(run_id);
CREATE INDEX IF NOT EXISTS idx_results_case ON results(case_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def connect(path: Path | None = None, *, create: bool = True) -> sqlite3.Connection:
    target = Path(path) if path else config.DB_PATH
    if create:
        connection = sqlite3.connect(target)
        connection.row_factory = sqlite3.Row
        connection.executescript(SCHEMA)
        connection.commit()
        return connection
    if not target.exists():
        raise FileNotFoundError(f"no results database at {target}; run `make suite` first")
    connection = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")


def create_run(run_id: str, *, model: str, prompt_name: str, prompt_hash: str,
               label: str = "", attempts: int = 1) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT INTO runs (run_id, git_sha, model, prompt_name, prompt_hash, label,"
            " attempts, started_at) VALUES (?,?,?,?,?,?,?,?)",
            (run_id, git_sha(), model, prompt_name, prompt_hash, label, attempts, now()),
        )
        connection.commit()


def finish_run(run_id: str, *, is_baseline: bool = False, notes: str = "") -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE runs SET finished_at=?, is_baseline=?, notes=? WHERE run_id=?",
            (now(), int(is_baseline), notes, run_id),
        )
        connection.commit()


def save_result(result: CaseResult, *, run_id: str, attempt: int, model: str,
                prompt_hash: str) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT OR REPLACE INTO results (run_id, git_sha, model, prompt_hash, case_id,"
            " attempt, tools_ok, args_ok, answer_ok, passed, created_at, group_name, detail)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id, git_sha(), model, prompt_hash, result.case_id, attempt,
                int(result.tools_ok), int(result.args_ok), int(result.answer_ok),
                int(result.passed), now(), result.group, json.dumps(result.detail),
            ),
        )
        connection.commit()


def list_runs(limit: int = 20) -> list[sqlite3.Row]:
    connection = connect()
    rows = connection.execute(
        "SELECT r.*, COUNT(s.case_id) AS case_rows,"
        " SUM(s.passed) AS passed_rows, COUNT(DISTINCT s.case_id) AS cases"
        " FROM runs r LEFT JOIN results s ON s.run_id = r.run_id"
        " GROUP BY r.run_id ORDER BY r.started_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return rows


def fetch_results(run_id: str) -> list[sqlite3.Row]:
    connection = connect()
    return connection.execute(
        "SELECT * FROM results WHERE run_id=? ORDER BY case_id, attempt", (run_id,)
    ).fetchall()


def baseline_run() -> sqlite3.Row | None:
    connection = connect()
    return connection.execute(
        "SELECT * FROM runs WHERE is_baseline=1 ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
