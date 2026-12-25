"""Append-only Full schema for trace export receipts, benchmark runs, and reviews."""

DDL = """
CREATE TABLE trace_exports (
 space text, store_id text, destination text, event_id text,
 status text NOT NULL, attempts int NOT NULL DEFAULT 0,
 payload jsonb NOT NULL, last_error text NOT NULL DEFAULT '',
 updated timestamptz DEFAULT now(),
 PRIMARY KEY(space, store_id, destination, event_id)
);
CREATE TABLE eval_runs (
 space text, store_id text, run_id text,
 mode text NOT NULL, suite text NOT NULL, dataset_digest text NOT NULL,
 config jsonb NOT NULL, summary jsonb NOT NULL, items jsonb NOT NULL,
 created timestamptz DEFAULT now(),
 PRIMARY KEY(space, store_id, run_id)
);
CREATE INDEX eval_runs_feed ON eval_runs(space, store_id, created DESC);
CREATE TABLE eval_reviews (
 space text, store_id text, run_id text, case_id text,
 reviewer text NOT NULL, verdict text NOT NULL, note text NOT NULL DEFAULT '',
 created timestamptz DEFAULT now(),
 PRIMARY KEY(space, store_id, run_id, case_id, reviewer),
 FOREIGN KEY(space, store_id, run_id) REFERENCES eval_runs
);
"""
