-- One row per `fog testbed run` invocation: the scenario, its parameters,
-- and (once finished) a JSON summary produced by fog.testbed.analytics.
CREATE TABLE IF NOT EXISTS scenario_runs (
    run_id       TEXT PRIMARY KEY,
    scenario     TEXT NOT NULL,
    node_count   INTEGER NOT NULL,
    duration_s   REAL NOT NULL,
    seed         INTEGER,
    started_at   REAL NOT NULL,
    finished_at  REAL,
    config_json  TEXT NOT NULL,
    summary_json TEXT
);
