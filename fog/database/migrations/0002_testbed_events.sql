-- One row per channel delivery attempt (0..2 per transmitted packet: dropped,
-- delivered, or delivered-and-duplicated). This is the ground-truth record
-- fog.testbed.analytics and fog.testbed.reports are built on.
CREATE TABLE IF NOT EXISTS testbed_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id              TEXT    NOT NULL,
    node_id             INTEGER NOT NULL,
    packet_kind         TEXT    NOT NULL,
    sent_at             REAL    NOT NULL,
    arrival_at          REAL,
    delivered           INTEGER NOT NULL,
    drop_reason         TEXT,
    corrupted           INTEGER NOT NULL DEFAULT 0,
    duplicate           INTEGER NOT NULL DEFAULT 0,
    out_of_order        INTEGER NOT NULL DEFAULT 0,
    delay_ms            REAL,
    packet_size         INTEGER NOT NULL,
    auth_result         TEXT,
    auth_reason         TEXT,
    ground_truth_attack TEXT,
    energy              REAL,
    latency_ms          REAL,
    FOREIGN KEY (run_id) REFERENCES scenario_runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_testbed_events_run_id ON testbed_events(run_id);
CREATE INDEX IF NOT EXISTS idx_testbed_events_node_id ON testbed_events(node_id);
CREATE INDEX IF NOT EXISTS idx_testbed_events_auth_result ON testbed_events(auth_result);
