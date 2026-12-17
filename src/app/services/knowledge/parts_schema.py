DDL = """
CREATE TABLE knowledge_parts(
 space text, store_id text, version text, part int, page int, content text, terms tsvector,
 PRIMARY KEY(space,store_id,version,part),
 FOREIGN KEY(space,store_id,version) REFERENCES knowledge_documents
);
CREATE INDEX knowledge_terms ON knowledge_parts USING gin(terms);
DO $$
BEGIN
 IF to_regtype('public.vector') IS NOT NULL THEN
  ALTER TABLE knowledge_parts ADD COLUMN embedding public.vector(384);
 END IF;
END $$;
CREATE INDEX knowledge_history ON tasks(space,store_id,created DESC)
 WHERE state IN ('completed','partial');
"""
