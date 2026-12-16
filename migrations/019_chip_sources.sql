CREATE TABLE chip_results_next (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES chip_runs(id) ON DELETE CASCADE,
    channel TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT '',
    value REAL,
    unit TEXT NOT NULL DEFAULT '',
    performance_file_id INTEGER REFERENCES performance_dataset_files(id) ON DELETE CASCADE,
    sha256 TEXT NOT NULL DEFAULT '',
    source_row INTEGER NOT NULL,
    parser_version TEXT NOT NULL DEFAULT '',
    raw_value TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    quality_status TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL DEFAULT '',
    channel_ref TEXT NOT NULL DEFAULT '',
    test_data_id INTEGER UNIQUE REFERENCES test_data(id) ON DELETE CASCADE,
    parsed_record_id INTEGER UNIQUE REFERENCES parsed_records(id) ON DELETE CASCADE,
    CHECK ((performance_file_id IS NOT NULL) + (test_data_id IS NOT NULL) + (parsed_record_id IS NOT NULL) = 1),
    UNIQUE (run_id, channel, metric, device_id),
    UNIQUE (performance_file_id, sha256, source_row)
);

INSERT INTO chip_results_next SELECT *, NULL, NULL FROM chip_results;
DROP TABLE chip_results;
ALTER TABLE chip_results_next RENAME TO chip_results;
CREATE INDEX idx_chip_outcome ON chip_results(metric, unit, channel);
