ALTER TABLE mes_sample_steps ADD COLUMN method_id INTEGER REFERENCES research_methods(id) ON DELETE CASCADE;
ALTER TABLE mes_sample_steps ADD COLUMN parameters_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE mes_sample_steps ADD COLUMN chip_id INTEGER REFERENCES chips(id) ON DELETE CASCADE;
ALTER TABLE mes_sample_steps ADD COLUMN performed_at TEXT NOT NULL DEFAULT '';
ALTER TABLE mes_sample_steps ADD COLUMN form_kind TEXT NOT NULL DEFAULT '';
CREATE TABLE mes_flow_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    route_id INTEGER NOT NULL REFERENCES mes_sample_routes(id) ON DELETE CASCADE,
    operator TEXT NOT NULL,
    reason TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_mes_flow_revisions ON mes_flow_revisions(sample_id, id);
