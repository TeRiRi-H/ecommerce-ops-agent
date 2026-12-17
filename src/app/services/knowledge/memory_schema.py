DDL = """
CREATE TABLE business_memory (
 space text,store_id text,id text,revision int DEFAULT 1,version text,part int,
 text_value text NOT NULL, sku text, pack int, author text, state text DEFAULT 'pending',
 reviewer text, replaces text, expires timestamptz,
 PRIMARY KEY(space,store_id,id),
 FOREIGN KEY(space,store_id,version,part) REFERENCES knowledge_parts,
 FOREIGN KEY(space,store_id,replaces) REFERENCES business_memory
);
CREATE UNIQUE INDEX active_pack ON business_memory(space,store_id,sku) WHERE state='confirmed';
CREATE TABLE memory_log(
 space text,store_id text,id text,revision int,actor text,operation text,
 snapshot jsonb,created timestamptz DEFAULT now(),
 PRIMARY KEY(space,store_id,id,revision),
 FOREIGN KEY(space,store_id,id) REFERENCES business_memory
);
"""
