CREATE TABLE layout_library (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version TEXT NOT NULL UNIQUE,
    origin TEXT NOT NULL,
    orientation TEXT NOT NULL,
    unit TEXT NOT NULL,
    sites_json TEXT NOT NULL,
    operator TEXT NOT NULL,
    created_at TEXT NOT NULL
);
