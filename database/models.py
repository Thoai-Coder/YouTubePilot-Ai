from database.connection import database_session
from core.logger import logger


SCHEMA = """
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL COLLATE NOCASE UNIQUE,
    category TEXT,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'processing',
            'completed',
            'failed'
        )),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL,
    title TEXT,
    description TEXT,
    language TEXT NOT NULL DEFAULT 'vi-VN',
    target_duration INTEGER,
    duration REAL,
    script_path TEXT,
    audio_path TEXT,
    subtitle_path TEXT,
    thumbnail_path TEXT,
    output_path TEXT,
    youtube_video_id TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'processing',
            'review',
            'completed',
            'published',
            'failed'
        )),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (topic_id)
        REFERENCES topics(id)
        ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS pipeline_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'running',
            'completed',
            'failed',
            'skipped'
        )),
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    error_message TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE (video_id, stage),

    FOREIGN KEY (video_id)
        REFERENCES videos(id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS api_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id INTEGER,
    provider TEXT NOT NULL,
    model TEXT,
    operation TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    characters INTEGER NOT NULL DEFAULT 0,
    credits REAL NOT NULL DEFAULT 0,
    cost_usd REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (video_id)
        REFERENCES videos(id)
        ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_topics_status
ON topics(status);

CREATE INDEX IF NOT EXISTS idx_videos_topic_id
ON videos(topic_id);

CREATE INDEX IF NOT EXISTS idx_videos_status
ON videos(status);

CREATE INDEX IF NOT EXISTS idx_jobs_video_id
ON pipeline_jobs(video_id);

CREATE INDEX IF NOT EXISTS idx_jobs_status
ON pipeline_jobs(status);

CREATE INDEX IF NOT EXISTS idx_api_usage_video_id
ON api_usage(video_id);

CREATE INDEX IF NOT EXISTS idx_api_usage_provider
ON api_usage(provider);
"""


def init_database() -> None:
    with database_session() as db:
        db.executescript(SCHEMA)

        columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(api_usage)"
            ).fetchall()
        }

        if "thinking_tokens" not in columns:
            db.execute("""
                ALTER TABLE api_usage
                ADD COLUMN thinking_tokens
                INTEGER NOT NULL DEFAULT 0
            """)

        if "total_tokens" not in columns:
            db.execute("""
                ALTER TABLE api_usage
                ADD COLUMN total_tokens
                INTEGER NOT NULL DEFAULT 0
            """)

    logger.success("Database initialized successfully")


def get_database_tables() -> list[str]:
    with database_session() as db:
        rows = db.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """).fetchall()

    return [row["name"] for row in rows]