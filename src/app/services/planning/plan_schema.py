DDL = """
CREATE TABLE plans (
 space text, store_id text, plan text, owner_name text NOT NULL, task_id text,
 version int NOT NULL, status text NOT NULL, PRIMARY KEY(space,store_id,plan),
 UNIQUE(space,store_id,task_id),
 FOREIGN KEY(space,store_id,task_id) REFERENCES tasks
);
CREATE UNIQUE INDEX open_plan ON plans(space,store_id) WHERE status IN ('draft','pending','returned');
CREATE TABLE revisions_plan (
 space text, store_id text, plan text, version int, status text NOT NULL,
 actor text NOT NULL, note text NOT NULL, snapshot jsonb NOT NULL, quantities jsonb NOT NULL,
 quote jsonb, created timestamptz DEFAULT clock_timestamp(), via text NOT NULL DEFAULT 'human',
 PRIMARY KEY(space,store_id,plan,version), FOREIGN KEY(space,store_id,plan) REFERENCES plans
);
CREATE TABLE plan_lines (
 space text, store_id text, plan text, version int, sku text, qty int CHECK(qty>=0),
 PRIMARY KEY(space,store_id,plan,version,sku),
 FOREIGN KEY(space,store_id,plan,version) REFERENCES revisions_plan
);
CREATE TABLE mandates (
 space text, store_id text, task_id text, grant_id text, actor text, terms jsonb NOT NULL,
 revoked boolean DEFAULT false, PRIMARY KEY(space,store_id,task_id,grant_id),
 FOREIGN KEY(space,store_id,task_id) REFERENCES tasks
);
CREATE TABLE plan_actions (
 space text, store_id text, task_id text, action_key text, receipt jsonb NOT NULL,
 spent bigint DEFAULT 0, PRIMARY KEY(space,store_id,task_id,action_key),
 FOREIGN KEY(space,store_id,task_id) REFERENCES tasks
);
CREATE TABLE plan_delivery (
 space text, store_id text, plan text, version int, sent boolean DEFAULT false,
 PRIMARY KEY(space,store_id,plan,version),
 FOREIGN KEY(space,store_id,plan,version) REFERENCES revisions_plan
);
"""
