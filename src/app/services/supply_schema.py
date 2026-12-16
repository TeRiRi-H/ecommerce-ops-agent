DDL = """
CREATE TABLE supply_batches (
 space text, store_id text, version text, payload jsonb NOT NULL, uploaded_by text NOT NULL,
 created timestamptz DEFAULT now(), PRIMARY KEY(space,store_id,version)
);
CREATE TABLE supply_current (
 space text, store_id text, version text NOT NULL, actor text NOT NULL,
 PRIMARY KEY(space,store_id), FOREIGN KEY(space,store_id,version) REFERENCES supply_batches
);
"""
