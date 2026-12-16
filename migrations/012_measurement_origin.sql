-- Existing test_data did not distinguish CSV from manual entry.
ALTER TABLE test_data ADD COLUMN entry_source TEXT NOT NULL DEFAULT 'manual';
UPDATE test_data SET entry_source='unknown';
