-- Apply only to a new disposable database named model_pool_fixture.
\set ON_ERROR_STOP on
DO $$
BEGIN
    IF current_database() <> 'model_pool_fixture' THEN
        RAISE EXCEPTION 'This fixture requires a disposable model_pool_fixture database';
    END IF;
END $$;

BEGIN;
CREATE EXTENSION vector WITH SCHEMA public;
CREATE SCHEMA fixture_knowledge;
CREATE ROLE fixture_reader LOGIN PASSWORD 'fixture-reader-only';
CREATE TABLE fixture_knowledge.passages (
    id text PRIMARY KEY,
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 1200),
    source jsonb NOT NULL,
    char_start integer,
    char_end integer,
    metadata jsonb NOT NULL DEFAULT '{}',
    search_text tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
    representation_id text,
    representation_revision text,
    embedding public.vector(3)
);
CREATE INDEX ON fixture_knowledge.passages USING gin (search_text);
INSERT INTO fixture_knowledge.passages
    (id, body, source, char_start, char_end, metadata, representation_id, representation_revision, embedding)
SELECT id, body, source_text::jsonb, 0, char_length(body), metadata_text::jsonb, representation_id, 'r1', embedding::public.vector
FROM (VALUES
    ('pt-open', 'A biblioteca abre às 08:00 aos sábados.',
        '{"source_id":"notice-pt","document_id":"schedule","page":2}', '{"language":"pt","region":"north"}',
        'synthetic:v1', '[1,0,0]'),
    ('en-open', 'The library opens at 08:00 on Saturdays.',
        '{"source_id":"notice-en","document_id":"schedule","page":1}', '{"language":"en","region":"north"}',
        'synthetic:v1', '[0.98,0.2,0]'),
    ('en-conflict', 'The library does not open at 08:00 on Saturdays.',
        '{"source_id":"notice-conflict","document_id":"schedule","page":3}', '{"language":"en","region":"north"}',
        'synthetic:v1', '[0.96,0.3,0]'),
    ('pt-irrelevant', 'O arquivo guarda mapas da região.',
        '{"source_id":"notice-pt","document_id":"archive","page":4}', '{"language":"pt","region":"south"}',
        'synthetic:v1', '[0,1,0]'),
    ('wrong-space', 'The library opens at 08:00 on Saturdays.',
        '{"source_id":"notice-test","document_id":"schedule","page":1}', '{"language":"en","region":"test"}',
        'synthetic:incompatible', '[1,0,0]')
) AS rows(id, body, source_text, metadata_text, representation_id, embedding);
REVOKE ALL ON DATABASE model_pool_fixture FROM PUBLIC;
GRANT CONNECT ON DATABASE model_pool_fixture TO fixture_reader;
GRANT USAGE ON SCHEMA fixture_knowledge TO fixture_reader;
GRANT SELECT ON fixture_knowledge.passages TO fixture_reader;
CREATE TABLE fixture_knowledge.temporal (LIKE fixture_knowledge.passages INCLUDING ALL);
ALTER TABLE fixture_knowledge.temporal ADD annotations jsonb NOT NULL;
INSERT INTO fixture_knowledge.temporal
    (id, body, source, annotations, representation_id, representation_revision, embedding)
VALUES
    ('frame-in', 'library Saturdays', '{"source_id":"clip","modality":"video","timestamp_start":3}',
        '{"derivation":"ocr"}', 'synthetic:v1', 'r1', '[1,0,0]'),
    ('frame-out', 'library Saturdays', '{"source_id":"clip","modality":"video","timestamp_start":4}',
        '{"derivation":"ocr"}', 'synthetic:v1', 'r1', '[1,0,0]'),
    ('speech-in', 'library Saturdays',
        '{"source_id":"clip","modality":"audio","timestamp_start":0,"timestamp_end":3.5}',
        '{"derivation":"transcript"}', 'synthetic:v1', 'r1', '[1,0,0]'),
    ('speech-out', 'library Saturdays',
        '{"source_id":"clip","modality":"audio","timestamp_start":0,"timestamp_end":3}',
        '{"derivation":"transcript"}', 'synthetic:v1', 'r1', '[1,0,0]'),
    ('text', 'library Saturdays', '{"source_id":"notice","modality":"text"}',
        '{}', 'synthetic:v1', 'r1', '[1,0,0]');
GRANT SELECT ON fixture_knowledge.temporal TO fixture_reader;
CREATE TABLE fixture_knowledge.codes (
    LIKE fixture_knowledge.passages INCLUDING ALL
);
INSERT INTO fixture_knowledge.codes (id, body, source, representation_id, representation_revision, embedding) VALUES
    ('first', 'EX-61050', '{"source_id":"records"}', 'synthetic:v1', 'r1', '[0,1,0]'),
    ('target', 'EX-6105', '{"source_id":"records"}', 'synthetic:v1', 'r1', '[1,0,0]'),
    ('date', '2026-03-19', '{"source_id":"records"}', 'synthetic:v1', 'r1', '[0,0,1]'),
    ('price', '12.50', '{"source_id":"records"}', 'synthetic:v1', 'r1', '[1,1,0]'),
    ('path', 'AA/778', '{"source_id":"records"}', 'synthetic:v1', 'r1', '[1,0,1]');
GRANT SELECT ON fixture_knowledge.codes TO fixture_reader;
COMMIT;
