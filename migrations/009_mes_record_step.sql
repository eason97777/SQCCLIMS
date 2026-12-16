-- Existing records have no reliable step identity. Only explicit new writes
-- create links. A skipped step may retain drafts but has no completion.
CREATE TABLE mes_record_links (
    process_record_id INTEGER PRIMARY KEY REFERENCES process_records(id) ON DELETE CASCADE,
    sample_step_id INTEGER NOT NULL REFERENCES mes_sample_steps(id) ON DELETE CASCADE,
    linked_at TEXT NOT NULL,
    operator TEXT NOT NULL DEFAULT '',
    completion INTEGER NOT NULL DEFAULT 0 CHECK (completion IN (0, 1)),
    submission_sha256 TEXT,
    CHECK ((completion = 1) = (submission_sha256 IS NOT NULL))
);

CREATE INDEX idx_mes_record_links_step ON mes_record_links(sample_step_id);
CREATE UNIQUE INDEX idx_mes_record_links_completion
    ON mes_record_links(sample_step_id) WHERE completion = 1;
