DDL = """
CREATE TABLE knowledge_documents (
 space text, store_id text, version text, filename text NOT NULL, sha text NOT NULL,
 object_key text UNIQUE NOT NULL, author text NOT NULL, state text DEFAULT 'indexing',
 created timestamptz DEFAULT now(), expires timestamptz NOT NULL,
 PRIMARY KEY(space,store_id,version)
);
CREATE UNIQUE INDEX active_file ON knowledge_documents(space,store_id,filename)
 WHERE state='active';
CREATE TABLE knowledge_notices (
 space text, store_id text, version text, created timestamptz DEFAULT now(),
 PRIMARY KEY(space,store_id,version),
 FOREIGN KEY(space,store_id,version) REFERENCES knowledge_documents
);
"""
