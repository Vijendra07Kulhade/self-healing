CREATE SCHEMA IF NOT EXISTS execution;
CREATE SCHEMA IF NOT EXISTS incident;
CREATE SCHEMA IF NOT EXISTS agent_checkpoint;
CREATE TABLE IF NOT EXISTS execution.sessions (
 id uuid PRIMARY KEY, scope text NOT NULL, actor text NOT NULL, domain text NOT NULL,
 model text NOT NULL, thread_id text UNIQUE NOT NULL, version integer NOT NULL DEFAULT 1,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS execution.runs (
 id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES execution.sessions(id),
 scope text NOT NULL, actor text NOT NULL,
 status text NOT NULL CHECK (status IN ('queued','running','waiting_for_input',
 'waiting_for_approval','completed','failed','cancelled','budget_exhausted')),
 data jsonb NOT NULL, result jsonb, usage jsonb NOT NULL DEFAULT '{}',
 version integer NOT NULL DEFAULT 1, generation bigint NOT NULL DEFAULT 0,
 worker text, lease_expires timestamptz, tick_at timestamptz,
 active_seconds double precision NOT NULL DEFAULT 0, cancellation boolean NOT NULL DEFAULT false,
 resume_data jsonb, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run ON execution.runs(session_id)
 WHERE status IN ('queued','running','waiting_for_input','waiting_for_approval');
CREATE TABLE IF NOT EXISTS execution.admissions (
 identity text PRIMARY KEY, payload_hash text NOT NULL, response jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS execution.source_events (
 identity text PRIMARY KEY, payload_hash text NOT NULL, response jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS execution.events (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 run_id uuid NOT NULL REFERENCES execution.runs(id) ON DELETE CASCADE,
 kind text NOT NULL, data jsonb NOT NULL, producer_id text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(run_id,producer_id)
);
CREATE INDEX IF NOT EXISTS events_run_sequence ON execution.events(run_id,seq);
CREATE TABLE IF NOT EXISTS execution.requests (
 id uuid PRIMARY KEY, run_id uuid NOT NULL REFERENCES execution.runs(id) ON DELETE CASCADE,
 kind text NOT NULL, data jsonb NOT NULL, version integer NOT NULL DEFAULT 1,
 status text NOT NULL DEFAULT 'pending', answer jsonb, decided_by text,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS execution.artifacts (
 id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES execution.sessions(id) ON DELETE CASCADE,
 scope text NOT NULL, metadata jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS incident.signatures (
 id uuid PRIMARY KEY, scope text NOT NULL, digest text NOT NULL, canonical jsonb NOT NULL,
 UNIQUE(scope,digest)
);
CREATE TABLE IF NOT EXISTS incident.records (
 id uuid PRIMARY KEY, scope text NOT NULL, kind text NOT NULL CHECK(kind IN ('incident','defect')),
 signature_id uuid REFERENCES incident.signatures(id), episode integer,
 status text NOT NULL, version integer NOT NULL DEFAULT 1, data jsonb NOT NULL,
 opened_at timestamptz NOT NULL DEFAULT now(), resolved_at timestamptz,
 UNIQUE(signature_id,episode),
 CHECK((kind='incident' AND status IN ('open','investigating','resolved','closed')) OR
 (kind='defect' AND status IN ('open','confirmed','fixed','closed')))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_incident ON incident.records(signature_id)
 WHERE kind='incident' AND status IN ('open','investigating');
CREATE INDEX IF NOT EXISTS records_scope_status ON incident.records(scope,kind,status);
CREATE TABLE IF NOT EXISTS incident.occurrences (
 id uuid PRIMARY KEY, record_id uuid NOT NULL REFERENCES incident.records(id),
 scope text NOT NULL, source text NOT NULL, source_event_id text NOT NULL,
 observed_at timestamptz NOT NULL, evidence jsonb NOT NULL,
 UNIQUE(scope,source,source_event_id)
);
CREATE TABLE IF NOT EXISTS incident.links (
 incident_id uuid NOT NULL REFERENCES incident.records(id),
 defect_id uuid NOT NULL REFERENCES incident.records(id), PRIMARY KEY(incident_id,defect_id)
);
CREATE TABLE IF NOT EXISTS incident.operations (
 scope text NOT NULL, operation_id text NOT NULL, payload_hash text NOT NULL,
 result jsonb NOT NULL, PRIMARY KEY(scope,operation_id)
);
CREATE TABLE IF NOT EXISTS incident.audit_events (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, scope text NOT NULL, actor text NOT NULL,
 record_id uuid REFERENCES incident.records(id), operation_id text NOT NULL,
 kind text NOT NULL, data jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS incident.coding_work (
 id uuid PRIMARY KEY, scope text NOT NULL, subject_id uuid NOT NULL REFERENCES incident.records(id),
 revision integer NOT NULL, status text NOT NULL CHECK(status IN
 ('blocked','pending','claimed','in_progress','succeeded','failed','cancelled')),
 version integer NOT NULL DEFAULT 1, data jsonb NOT NULL, claim_id uuid,
 claim_actor text, execution_id text, token_hash text,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(subject_id,revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_unresolved_work ON incident.coding_work(subject_id)
 WHERE status IN ('blocked','pending','claimed','in_progress');
CREATE TABLE IF NOT EXISTS incident.work_subjects (
 record_id uuid NOT NULL REFERENCES incident.records(id),
 work_id uuid NOT NULL REFERENCES incident.coding_work(id), PRIMARY KEY(record_id,work_id)
);
CREATE TABLE IF NOT EXISTS incident.outbox (
 id uuid PRIMARY KEY, work_id uuid NOT NULL REFERENCES incident.coding_work(id),
 status text NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
 next_attempt timestamptz NOT NULL DEFAULT now(), lease_expires timestamptz,
 generation integer NOT NULL DEFAULT 0, UNIQUE(work_id)
);
CREATE TABLE IF NOT EXISTS incident.external_events (
 actor text NOT NULL, event_id text NOT NULL, payload_hash text NOT NULL,
 result jsonb NOT NULL, PRIMARY KEY(actor,event_id)
);
