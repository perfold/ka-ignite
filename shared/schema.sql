-- the contract between pipeline/ (writes rows) and outputs/ (reviews and reports them)
-- changing this needs agreement from the whole team

-- wal lets one process write while another reads, instead of failing with "database is locked"
PRAGMA journal_mode = WAL;

-- one row per actionable item from a voice note
CREATE TABLE IF NOT EXISTS records (
    id           TEXT PRIMARY KEY,  -- note_id plus item number, e.g. 2026-12-05T10-42-13-1
    note_id      TEXT NOT NULL,     -- same for every row from one recording
    job          TEXT,              -- customer site if the worker said it, else null and set during review
    type         TEXT NOT NULL CHECK (type IN ('material', 'time', 'issue', 'unknown')),
    item         TEXT,              -- material only, e.g. wood screws 6x60
    quantity     REAL,              -- material only
    unit         TEXT,              -- material only, e.g. box, pcs, m
    hours        REAL,              -- time only, e.g. 3.5
    description  TEXT,              -- time and issue
    transcript   TEXT NOT NULL,     -- exactly what speech-to-text heard, kept for review
    audio        TEXT,              -- path relative to data/, e.g. audio/2026-12-05T10-42-13.wav
    photo        TEXT,              -- path relative to data/, e.g. photos/2026-12-05T10-42-13.jpg
    vision_label TEXT,              -- optional label from the image model
    asr_ms       INTEGER,           -- speech-to-text time on the device
    llm_ms       INTEGER,           -- language model time on the device
    status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'rejected')),  -- rejected: discarded on the device, kept so nothing is lost
    created_at   TEXT NOT NULL      -- iso 8601 local time, e.g. 2026-12-05T10:42:13
);
