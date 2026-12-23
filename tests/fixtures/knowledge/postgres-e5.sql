-- Optional real-weight fixture, applied after postgres.sql in the disposable database.
\set ON_ERROR_STOP on
DO $$
BEGIN
    IF current_database() <> 'model_pool_fixture'
       OR to_regclass('fixture_knowledge.passages') IS NULL THEN
        RAISE EXCEPTION 'This fixture requires the disposable model_pool_fixture database';
    END IF;
END $$;

BEGIN;
CREATE TABLE fixture_knowledge.e5_passages
    (LIKE fixture_knowledge.passages INCLUDING ALL);
ALTER TABLE fixture_knowledge.e5_passages
    ALTER COLUMN embedding TYPE public.vector(384);
COMMENT ON TABLE fixture_knowledge.e5_passages IS 'Model Pool disposable e5 fixture';
GRANT SELECT ON fixture_knowledge.e5_passages TO fixture_reader;
COMMIT;
