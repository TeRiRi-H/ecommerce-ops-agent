"""Append-only Full schema for RSI candidates and single-store active release pointers."""

DDL = """
CREATE TABLE rsi_candidates (
 space text, store_id text, candidate_id text,
 round_no int NOT NULL, parent_candidate_id text,
 target_type text NOT NULL, target_id text NOT NULL,
 base_version int NOT NULL, base_digest text NOT NULL,
 proposed_text text NOT NULL, content_digest text NOT NULL,
 diff_text text NOT NULL, rationale text NOT NULL,
 source_cases jsonb NOT NULL, prior_feedback jsonb NOT NULL DEFAULT '{}',
 state text NOT NULL, dev_report jsonb, holdout_report jsonb,
 rejection_reasons jsonb NOT NULL DEFAULT '[]',
 author text NOT NULL, created timestamptz DEFAULT now(),
 PRIMARY KEY(space, store_id, candidate_id)
);
CREATE TABLE rsi_releases (
 space text, store_id text, version int NOT NULL, release_id text NOT NULL,
 candidate_id text, target_type text NOT NULL, target_id text NOT NULL,
 content_digest text NOT NULL, active_text text NOT NULL,
 previous_version int NOT NULL, action text NOT NULL,
 approver text NOT NULL, reason text NOT NULL,
 active boolean NOT NULL DEFAULT false, created timestamptz DEFAULT now(),
 PRIMARY KEY(space, store_id, version)
);
CREATE UNIQUE INDEX rsi_single_active ON rsi_releases(space, store_id, target_type, target_id) WHERE active;
"""
