CREATE TABLE chip_result_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    result_id INTEGER NOT NULL REFERENCES chip_results(id) ON DELETE CASCADE,
    previous_json TEXT NOT NULL, reason TEXT NOT NULL, operator TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX idx_chip_result_revisions ON chip_result_revisions(result_id);
