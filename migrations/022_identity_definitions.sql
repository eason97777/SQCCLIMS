CREATE TABLE sample_relations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    related_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    relation TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('confirmed','withdrawn')),
    operator TEXT NOT NULL, reason TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL,
    CHECK (sample_id <> related_id)
);
CREATE UNIQUE INDEX idx_sample_relation_pair ON sample_relations(min(sample_id,related_id),max(sample_id,related_id),revision);
CREATE INDEX idx_relation_sample ON sample_relations(sample_id);
CREATE INDEX idx_relation_target ON sample_relations(related_id);
CREATE TABLE metric_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, unit TEXT NOT NULL,
    definition TEXT NOT NULL, operator TEXT NOT NULL, reason TEXT NOT NULL,
    revision INTEGER NOT NULL, created_at TEXT NOT NULL, UNIQUE(name,unit,revision)
);
