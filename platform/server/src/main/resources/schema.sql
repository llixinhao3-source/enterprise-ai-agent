CREATE TABLE IF NOT EXISTS report_jobs(
 id uuid PRIMARY KEY, scene text NOT NULL, period text NOT NULL, source text NOT NULL,
 state text NOT NULL CHECK(state IN ('queued','running','ready','approved','returned','failed')),
 created timestamptz NOT NULL DEFAULT now(), updated timestamptz NOT NULL DEFAULT now(),
 attempts int NOT NULL DEFAULT 0, available timestamptz NOT NULL DEFAULT now(),
 result jsonb, note text, error text
);
CREATE INDEX IF NOT EXISTS report_due ON report_jobs(available) WHERE state IN ('queued','running');
ALTER TABLE report_jobs ADD COLUMN IF NOT EXISTS department text NOT NULL DEFAULT '@demo';
ALTER TABLE report_jobs ADD COLUMN IF NOT EXISTS creator text NOT NULL DEFAULT '@demo';
ALTER TABLE report_jobs ADD COLUMN IF NOT EXISTS reviewer text;
CREATE INDEX IF NOT EXISTS report_department ON report_jobs(department,created DESC);
CREATE TABLE IF NOT EXISTS report_audit(
 seq bigserial PRIMARY KEY, department text NOT NULL, actor text NOT NULL,
 position_name text NOT NULL, job uuid NOT NULL, action text NOT NULL,
 recorded timestamptz NOT NULL DEFAULT now()
);
