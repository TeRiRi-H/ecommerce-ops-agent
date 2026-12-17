DDL = """
CREATE TABLE domain_outbox (
 space text, store_id text, event_id text, consumer text, ref text NOT NULL,
 topic text NOT NULL, schema_version int NOT NULL DEFAULT 1,
 state text NOT NULL DEFAULT 'pending', attempts int DEFAULT 0,
 due timestamptz DEFAULT now(), created timestamptz DEFAULT now(),
 fault text, traceparent text,
 PRIMARY KEY(space,event_id,consumer), UNIQUE(space,store_id,topic,ref,consumer)
);
CREATE INDEX domain_due ON domain_outbox(space,state,due);
CREATE TABLE consumer_inbox (
 space text, event_id text, consumer text, received timestamptz DEFAULT now(),
 PRIMARY KEY(space,event_id,consumer),
 FOREIGN KEY(space,event_id,consumer) REFERENCES domain_outbox
);
CREATE TABLE replay_audit (
 space text, store_id text, event_id text, consumer text, actor text,
 reason text, replayed timestamptz DEFAULT now()
);
"""
