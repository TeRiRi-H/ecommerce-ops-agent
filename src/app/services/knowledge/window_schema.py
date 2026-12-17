DDL = """
CREATE TABLE knowledge_windows(
 space text, store_id text, job text DEFAULT 'expiry.v1', starts timestamptz, done timestamptz,
 PRIMARY KEY(space,store_id,job,starts)
);
"""
