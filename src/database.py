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
            
        
        CREATE TABLE IF NOT EXISTS export_batches (
            batch_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_checksum TEXT NOT NULL UNIQUE,
            imported_at TEXT NOT NULL,
            exported_at TEXT,
            follower_count INTEGER NOT NULL,
            following_count INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'RUNNING',
        
            CHECK (follower_count >= 0),
            CHECK (following_count >= 0),
            CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED'))
        );
        
        CREATE TABLE IF NOT EXISTS export_relationships (
            relationship_id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id INTEGER NOT NULL,
            username TEXT NOT NULL COLLATE NOCASE,
            relationship_type TEXT NOT NULL,
            relationship_at TEXT NOT NULL,
            profile_url TEXT NOT NULL,
            source_file TEXT NOT NULL,
        
            FOREIGN KEY (batch_id)
                REFERENCES export_batches(batch_id),
        
            UNIQUE (batch_id, username, relationship_type),
        
            CHECK (
                relationship_type IN ('follower', 'following')
            ),
        
            CHECK (length(trim(username)) > 0)
        );
        
        CREATE INDEX IF NOT EXISTS idx_export_username
            ON export_relationships(username);
        
        CREATE INDEX IF NOT EXISTS idx_export_batch_type
            ON export_relationships(batch_id, relationship_type);
            
            
        CREATE TABLE IF NOT EXISTS identity_mappings (
            mapping_id INTEGER PRIMARY KEY AUTOINCREMENT,
        
            batch_id INTEGER NOT NULL,
            export_username TEXT NOT NULL COLLATE NOCASE,
        
            user_id TEXT,
        
            resolution_status TEXT NOT NULL,
            resolution_method TEXT NOT NULL,
        
            candidate_count INTEGER NOT NULL,
            resolved_at TEXT NOT NULL,
        
            FOREIGN KEY (batch_id)
                REFERENCES export_batches(batch_id),
        
            FOREIGN KEY (user_id)
                REFERENCES users(user_id),
        
            UNIQUE (batch_id, export_username),
        
            CHECK (candidate_count >= 0),
        
            CHECK (
                resolution_status IN (
                    'MATCHED',
                    'UNMATCHED',
                    'AMBIGUOUS'
                )
            ),
        
            CHECK (
                (
                    resolution_status = 'MATCHED'
                    AND user_id IS NOT NULL
                    AND candidate_count = 1
                )
                OR
                (
                    resolution_status = 'UNMATCHED'
                    AND user_id IS NULL
                    AND candidate_count = 0
                )
                OR
                (
                    resolution_status = 'AMBIGUOUS'
                    AND user_id IS NULL
                    AND candidate_count > 1
                )
            )
        );
        
        CREATE INDEX IF NOT EXISTS idx_identity_user
            ON identity_mappings(user_id);
        
        CREATE INDEX IF NOT EXISTS idx_identity_status
            ON identity_mappings(batch_id, resolution_status);
            
        CREATE TABLE IF NOT EXISTS review_decisions (
            user_id TEXT PRIMARY KEY,
        
            decision TEXT NOT NULL DEFAULT 'PENDING',
        
            notes TEXT NOT NULL DEFAULT '',
        
            created_at TEXT NOT NULL,
        
            updated_at TEXT NOT NULL,
        
            FOREIGN KEY (user_id)
                REFERENCES followers(user_id),
        
            CHECK (
                decision IN (
                    'PENDING',
                    'KEEP',
                    'REMOVE_CANDIDATE',
                    'DEFERRED'
                )
            )
        );
        
        CREATE INDEX IF NOT EXISTS idx_review_decision
            ON review_decisions(decision);
         
        CREATE VIEW IF NOT EXISTS v_unified_relationships AS
        
        WITH relationships AS (
        
            SELECT
                r.batch_id,
        
                LOWER(TRIM(r.username)) AS username,
        
                MAX(
                    CASE
                        WHEN r.relationship_type = 'follower'
                        THEN 1 ELSE 0
                    END
                ) AS is_follower,
        
                MAX(
                    CASE
                        WHEN r.relationship_type = 'following'
                        THEN 1 ELSE 0
                    END
                ) AS is_following,
        
                MAX(
                    CASE
                        WHEN r.relationship_type = 'follower'
                        THEN r.relationship_at
                    END
                ) AS follower_since,
        
                MAX(
                    CASE
                        WHEN r.relationship_type = 'following'
                        THEN r.relationship_at
                    END
                ) AS following_since
        
            FROM export_relationships r
        
            JOIN export_batches b
                ON r.batch_id = b.batch_id
        
            WHERE b.status = 'SUCCESS'
        
            GROUP BY
                r.batch_id,
                LOWER(TRIM(r.username))
        
        )
        
        SELECT
            r.batch_id,
            r.username,
        
            m.user_id,
        
            r.is_follower,
            r.is_following,
        
            CASE
                WHEN r.is_follower = 1
                 AND r.is_following = 1
                THEN 1
                ELSE 0
            END AS is_mutual,
        
            CASE
                WHEN r.is_follower = 1
                 AND r.is_following = 1
                THEN 'MUTUAL'
        
                WHEN r.is_follower = 1
                THEN 'FOLLOWER_ONLY'
        
                WHEN r.is_following = 1
                THEN 'FOLLOWING_ONLY'
            END AS relationship_status,
        
            r.follower_since,
            r.following_since,
        
            COALESCE(
                m.resolution_status,
                'NOT_PROCESSED'
            ) AS identity_status,
        
            m.candidate_count,
            m.resolution_method,
            m.resolved_at,
        
            b.imported_at AS export_imported_at,
            b.exported_at
        
        FROM relationships r
        
        JOIN export_batches b
            ON r.batch_id = b.batch_id
        
        LEFT JOIN identity_mappings m
            ON r.batch_id = m.batch_id
           AND r.username = m.export_username;

        CREATE VIEW IF NOT EXISTS v_engagement_summary AS
        
        SELECT
            user_id,
        
            COUNT(*) AS total_engagements,
        
            SUM(CASE WHEN engagement_type = 'post_like'
                THEN 1 ELSE 0 END) AS post_likes,
        
            SUM(CASE WHEN engagement_type = 'post_comment'
                THEN 1 ELSE 0 END) AS post_comments,
        
            SUM(CASE WHEN engagement_type = 'story_like'
                THEN 1 ELSE 0 END) AS story_likes,
        
            SUM(CASE WHEN engagement_type = 'story_reply'
                THEN 1 ELSE 0 END) AS story_replies,
        
            COUNT(DISTINCT media_id) AS unique_media_engaged,
        
            MIN(first_observed_at) AS first_observed_engagement,
        
            MAX(last_observed_at) AS last_observed_engagement,
        
            MAX(engaged_at) AS last_known_engagement_at,
        
            COUNT(engaged_at) AS timestamped_engagements,
        
            SUM(CASE WHEN engaged_at IS NULL
                THEN 1 ELSE 0 END) AS untimestamped_engagements
        
        FROM engagement_events
        
        GROUP BY user_id;

        
        CREATE VIEW IF NOT EXISTS v_unified_engagement AS
        
        SELECT
            r.*,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.total_engagements, 0)
            END AS total_engagements,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_likes, 0)
            END AS post_likes,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.post_comments, 0)
            END AS post_comments,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.story_likes, 0)
            END AS story_likes,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.story_replies, 0)
            END AS story_replies,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.unique_media_engaged, 0)
            END AS unique_media_engaged,
        
            e.first_observed_engagement,
            e.last_observed_engagement,
            e.last_known_engagement_at,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.timestamped_engagements, 0)
            END AS timestamped_engagements,
        
            CASE
                WHEN r.identity_status = 'MATCHED'
                THEN COALESCE(e.untimestamped_engagements, 0)
            END AS untimestamped_engagements,
        
            CASE
                WHEN r.identity_status <> 'MATCHED'
                THEN 'IDENTITY_UNRESOLVED'
        
                WHEN COALESCE(e.total_engagements, 0) > 0
                THEN 'ENGAGEMENT_OBSERVED'
        
                ELSE 'NO_ENGAGEMENT_OBSERVED'
        
            END AS engagement_evidence_status
        
        FROM v_unified_relationships r
        
        LEFT JOIN v_engagement_summary e
            ON r.user_id = e.user_id
           AND r.identity_status = 'MATCHED';

        """)

        conn.commit()

        print("Database initialized successfully.")
        print(f"Database location: {DB_PATH}")

    finally:
        conn.close()
