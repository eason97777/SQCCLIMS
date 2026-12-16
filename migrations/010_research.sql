-- Research workflows. Structural identities remain distinct from sample labels.

CREATE TABLE chips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    chip_uid TEXT NOT NULL,
    design TEXT NOT NULL DEFAULT '',
    wafer_uid TEXT NOT NULL DEFAULT '',
    die_code TEXT NOT NULL DEFAULT '',
    mapping_ref TEXT NOT NULL DEFAULT '',
    package_uid TEXT NOT NULL DEFAULT '',
    selection TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (chip_uid)
);

CREATE INDEX idx_chips_sample_id ON chips(sample_id);

CREATE TABLE chip_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chip_id INTEGER NOT NULL REFERENCES chips(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    previous_json TEXT NOT NULL DEFAULT '{}',
    operator TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (chip_id, revision)
);

CREATE TABLE chip_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chip_id INTEGER NOT NULL REFERENCES chips(id) ON DELETE CASCADE,
    run_uid TEXT NOT NULL,
    condition_key TEXT NOT NULL DEFAULT '',
    conditions_json TEXT NOT NULL DEFAULT '{}',
    tested_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '',
    invalid_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (chip_id, run_uid)
);

CREATE TABLE chip_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES chip_runs(id) ON DELETE CASCADE,
    channel TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT '',
    value REAL,
    unit TEXT NOT NULL DEFAULT '',
    performance_file_id INTEGER NOT NULL REFERENCES performance_dataset_files(id) ON DELETE CASCADE,
    sha256 TEXT NOT NULL DEFAULT '',
    source_row INTEGER NOT NULL,
    parser_version TEXT NOT NULL DEFAULT '',
    raw_value TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (run_id, channel, metric, device_id),
    UNIQUE (performance_file_id, sha256, source_row)
);

CREATE TABLE research_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    purpose TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    physical_uid TEXT NOT NULL DEFAULT '',
    origin TEXT NOT NULL DEFAULT '',
    aliases TEXT NOT NULL DEFAULT '',
    design TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (sample_id, revision)
);

CREATE TABLE research_methods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL,
    instruction TEXT NOT NULL DEFAULT '',
    parameters_json TEXT NOT NULL DEFAULT '{}',
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (name, revision)
);

CREATE TABLE research_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    chip_id INTEGER REFERENCES chips(id) ON DELETE CASCADE,
    method_id INTEGER REFERENCES research_methods(id) ON DELETE CASCADE,
    name TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '',
    parameters_json TEXT NOT NULL DEFAULT '{}',
    performed_at TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    request_uid TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (request_uid)
);

CREATE INDEX idx_research_steps_sample_id ON research_steps(sample_id);

CREATE INDEX idx_research_steps_chip_id ON research_steps(chip_id);

CREATE INDEX idx_research_steps_method_id ON research_steps(method_id);

CREATE TABLE research_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    steps_json TEXT NOT NULL DEFAULT '[]',
    operator TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (sample_id, revision)
);

CREATE TABLE wafer_maps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    version TEXT NOT NULL DEFAULT '',
    origin TEXT NOT NULL DEFAULT '',
    orientation TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (sample_id, version)
);

CREATE TABLE map_sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    map_id INTEGER NOT NULL REFERENCES wafer_maps(id) ON DELETE CASCADE,
    layer TEXT NOT NULL DEFAULT '',
    die_code TEXT NOT NULL DEFAULT '',
    cell TEXT NOT NULL DEFAULT '',
    instance TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    x REAL NOT NULL,
    y REAL NOT NULL,
    geometry_json TEXT NOT NULL DEFAULT '{}',
    purpose TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX idx_map_sites_map_id ON map_sites(map_id);

CREATE TABLE observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    chip_id INTEGER REFERENCES chips(id) ON DELETE CASCADE,
    site_id INTEGER REFERENCES map_sites(id) ON DELETE CASCADE,
    step_id INTEGER REFERENCES research_steps(id) ON DELETE CASCADE,
    sample_step_id INTEGER REFERENCES mes_sample_steps(id) ON DELETE CASCADE,
    source_sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    characterization_file_id INTEGER REFERENCES characterization_files(id) ON DELETE CASCADE,
    test_data_id INTEGER REFERENCES test_data(id) ON DELETE CASCADE,
    parsed_record_id INTEGER REFERENCES parsed_records(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    metric TEXT NOT NULL DEFAULT '',
    value REAL,
    unit TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL DEFAULT '',
    technique TEXT NOT NULL DEFAULT '',
    instrument TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    defect_state TEXT NOT NULL DEFAULT '',
    locator_json TEXT NOT NULL DEFAULT '{}',
    mapping_ref TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL,
    link_uid TEXT NOT NULL,
    revision INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (link_uid, revision)
);

CREATE INDEX idx_observations_sample_id ON observations(sample_id);

CREATE INDEX idx_observations_chip_id ON observations(chip_id);

CREATE INDEX idx_observations_site_id ON observations(site_id);

CREATE INDEX idx_observations_step_id ON observations(step_id);

CREATE INDEX idx_observations_sample_step_id ON observations(sample_step_id);

CREATE INDEX idx_observations_source_sample_id ON observations(source_sample_id);

CREATE INDEX idx_observations_characterization_file_id ON observations(characterization_file_id);

CREATE INDEX idx_observations_test_data_id ON observations(test_data_id);

CREATE INDEX idx_observations_parsed_record_id ON observations(parsed_record_id);

CREATE TABLE research_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    operator TEXT NOT NULL,
    question TEXT NOT NULL DEFAULT '',
    request_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    input_digest TEXT NOT NULL DEFAULT ''
);

CREATE TABLE research_report_samples (
    report_id INTEGER NOT NULL REFERENCES research_reports(id) ON DELETE CASCADE,
    sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
    PRIMARY KEY (report_id, sample_id)
);
CREATE INDEX idx_report_sample ON research_report_samples(sample_id);
CREATE INDEX idx_chip_outcome ON chip_results(metric, unit, channel);
CREATE INDEX idx_observation_metric ON observations(metric, unit, kind);
