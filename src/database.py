import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "instagram.db"


def get_connection() -> sqlite3.Connection:
    """
    Establish a connection to the SQLite database.
    """

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def initialize_database() -> None:
    """
    Initialize the application's relational schema.
    """

    conn = get_connection()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS followers (
                user_id TEXT PRIMARY KEY,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                is_current INTEGER DEFAULT 1,
                is_following INTEGER,
                is_whitelisted INTEGER DEFAULT 0,

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)
            );

            CREATE TABLE IF NOT EXISTS media (
                media_id TEXT PRIMARY KEY,
                media_type TEXT NOT NULL,
                published_at TEXT NOT NULL,
                like_count INTEGER,
                comment_count INTEGER,
                last_collected_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS engagement_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                media_id TEXT NOT NULL,
                engagement_type TEXT NOT NULL,
                source_event_id TEXT,
                engaged_at TEXT,
                first_observed_at TEXT NOT NULL,
                last_observed_at TEXT NOT NULL,

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id),

                FOREIGN KEY (media_id)
                    REFERENCES media(media_id)
            );

            CREATE TABLE IF NOT EXISTS ingestion_runs (
                run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                records_retrieved INTEGER DEFAULT 0,
                error_message TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_engagement_user
                ON engagement_events(user_id);

            CREATE INDEX IF NOT EXISTS idx_engagement_media
                ON engagement_events(media_id);

            CREATE INDEX IF NOT EXISTS idx_engagement_date
                ON engagement_events(engaged_at);

            CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_like
                ON engagement_events(
                    user_id,
                    media_id,
                    engagement_type
                )
                WHERE engagement_type IN (
                    'post_like',
                    'story_like'
                );

            CREATE UNIQUE INDEX IF NOT EXISTS idx_source_event
                ON engagement_events(
                    engagement_type,
                    source_event_id
                )
                WHERE source_event_id IS NOT NULL;
                
            CREATE TABLE IF NOT EXISTS follower_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            expected_count INTEGER,
            retrieved_count INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'RUNNING',
            is_complete INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
        
            CHECK (status IN (
                'RUNNING',
                'SUCCESS',
                'PARTIAL',
                'FAILED'
            )),
        
            CHECK (is_complete IN (0, 1)),
            CHECK (is_complete = 0 OR status = 'SUCCESS'),
            CHECK (expected_count >= 0),
            CHECK (retrieved_count >= 0)
        );
        
        CREATE TABLE IF NOT EXISTS follower_snapshot_members (
            snapshot_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            observed_at TEXT NOT NULL,
        
            PRIMARY KEY (snapshot_id, user_id),
        
            FOREIGN KEY (snapshot_id)
                REFERENCES follower_snapshots(snapshot_id),
        
            FOREIGN KEY (user_id)
                REFERENCES users(user_id)
        );
        
        CREATE INDEX IF NOT EXISTS idx_snapshot_members_user
            ON follower_snapshot_members(user_id);
        
        CREATE INDEX IF NOT EXISTS idx_snapshot_status
            ON follower_snapshots(status, is_complete);
        """)

        conn.commit()

        print("Database initialized successfully.")
        print(f"Database location: {DB_PATH}")

    finally:
        conn.close()
