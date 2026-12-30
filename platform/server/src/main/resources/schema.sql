CREATE TABLE IF NOT EXISTS report_jobs(
 id uuid PRIMARY KEY, scene text NOT NULL, period text NOT NULL, source text NOT NULL,
 state text NOT NULL CHECK(state IN ('queued','running','ready','approved','returned','failed')),
 created timestamptz NOT NULL DEFAULT now(), updated timestamptz NOT NULL DEFAULT now(),
 attempts int NOT NULL DEFAULT 0, available timestamptz NOT NULL DEFAULT now(),
 result jsonb, note text, error text
);
CREATE INDEX IF NOT EXISTS report_due ON report_jobs(available) WHERE state IN ('queued','running');
