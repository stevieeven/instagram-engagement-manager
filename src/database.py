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
            
        CREATE TABLE IF NOT EXISTS following (

            user_id TEXT PRIMARY KEY,
        
            first_seen_at TEXT NOT NULL,
        
            last_seen_at TEXT NOT NULL,
        
            is_current INTEGER NOT NULL DEFAULT 1
                CHECK (is_current IN (0, 1)),
        
            is_whitelisted INTEGER NOT NULL DEFAULT 0
                CHECK (is_whitelisted IN (0, 1)),
        
            FOREIGN KEY (user_id)
                REFERENCES users(user_id)
        
        );
        
        CREATE TABLE IF NOT EXISTS following_review_decisions (

            user_id TEXT PRIMARY KEY NOT NULL,
        
            decision TEXT NOT NULL DEFAULT 'PENDING',
        
            notes TEXT NOT NULL DEFAULT '',
        
            created_at TEXT NOT NULL,
        
            updated_at TEXT NOT NULL,
        
            FOREIGN KEY (user_id)
                REFERENCES following(user_id),
        
            CHECK (
                decision IN (
                    'PENDING',
                    'KEEP',
                    'UNFOLLOW_CANDIDATE',
                    'DEFERRED'
                )
            )
        );
        
        CREATE INDEX IF NOT EXISTS idx_following_review_decision
            ON following_review_decisions(decision);
    
        CREATE TABLE IF NOT EXISTS following_snapshots (

            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
        
            started_at TEXT NOT NULL,
        
            completed_at TEXT,
        
            expected_count INTEGER
                CHECK (expected_count >= 0),
        
            retrieved_count INTEGER NOT NULL DEFAULT 0
                CHECK (retrieved_count >= 0),
        
            status TEXT NOT NULL DEFAULT 'RUNNING'
                CHECK (
                    status IN (
                        'RUNNING',
                        'SUCCESS',
                        'PARTIAL',
                        'FAILED'
                    )
                ),
        
            is_complete INTEGER NOT NULL DEFAULT 0
                CHECK (is_complete IN (0, 1)),
        
            error_message TEXT,
        
            CHECK (
                is_complete = 0
                OR (
                    status = 'SUCCESS'
                    AND expected_count IS NOT NULL
                    AND retrieved_count = expected_count
                )
            )
        
        );
        
        CREATE TABLE IF NOT EXISTS following_snapshot_members (

            snapshot_id INTEGER NOT NULL,
        
            user_id TEXT NOT NULL,
        
            observed_at TEXT NOT NULL,
        
            PRIMARY KEY (
                snapshot_id,
                user_id
            ),
        
            FOREIGN KEY (snapshot_id)
                REFERENCES following_snapshots(snapshot_id),
        
            FOREIGN KEY (user_id)
                REFERENCES following(user_id)
        
        );
        
        CREATE TABLE IF NOT EXISTS relationship_action_history (
            action_id INTEGER PRIMARY KEY AUTOINCREMENT,
        
            user_id TEXT NOT NULL REFERENCES users(user_id),
        
            operation TEXT NOT NULL CHECK (
                operation IN (
                    'REMOVE_FOLLOWERS',
                    'UNFOLLOW_ACCOUNTS'
                )
            ),
        
            execution_source TEXT NOT NULL CHECK (
                execution_source IN (
                    'MANUAL',
                    'API'
                )
            ),
        
            status TEXT NOT NULL CHECK (
                status IN (
                    'COMPLETED',
                    'ALREADY_ABSENT',
                    'BLOCKED',
                    'CANCELLED',
                    'FAILED',
                    'OUTCOME_UNKNOWN'
                )
            ),
        
            following_before INTEGER CHECK (
                following_before IN (0, 1)
            ),
        
            followed_by_before INTEGER CHECK (
                followed_by_before IN (0, 1)
            ),
        
            following_after INTEGER CHECK (
                following_after IN (0, 1)
            ),
        
            followed_by_after INTEGER CHECK (
                followed_by_after IN (0, 1)
            ),
        
            manifest_fingerprint TEXT,
        
            started_at TEXT NOT NULL,
        
            completed_at TEXT NOT NULL,
        
            verified_at TEXT,
        
            message TEXT NOT NULL DEFAULT '',
        
            recorded_at TEXT NOT NULL DEFAULT (
                strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            )
        );
        
        CREATE INDEX IF NOT EXISTS idx_action_history_user
        ON relationship_action_history(user_id);
        
        CREATE INDEX IF NOT EXISTS idx_action_history_operation
        ON relationship_action_history(operation);
        
        CREATE INDEX IF NOT EXISTS idx_action_history_verified
        ON relationship_action_history(user_id, verified_at);
         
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
           
        CREATE INDEX IF NOT EXISTS idx_following_current
        ON following(is_current);
        
        CREATE INDEX IF NOT EXISTS idx_following_snapshot_status
        ON following_snapshots(status, snapshot_id);
        
        CREATE INDEX IF NOT EXISTS idx_following_snapshot_member_user
        ON following_snapshot_members(user_id);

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
               
        CREATE VIEW IF NOT EXISTS v_reconciled_audience AS
    
        WITH latest_export AS (
        
            SELECT MAX(batch_id) AS batch_id
            FROM export_batches
            WHERE status = 'SUCCESS'
        
        ),
        
        latest_snapshot AS (
        
            SELECT MAX(snapshot_id) AS snapshot_id
            FROM follower_snapshots
            WHERE status IN ('SUCCESS', 'PARTIAL')
        
        ),
        
        export_relationships AS (
        
            SELECT r.*
            FROM v_unified_relationships r
            JOIN latest_export b
                ON r.batch_id = b.batch_id
        
        ),
        
        live_followers AS (
        
            SELECT
                sm.user_id,
                u.username,
                f.first_seen_at,
                sm.observed_at
        
            FROM follower_snapshot_members sm
        
            JOIN latest_snapshot s
                ON sm.snapshot_id = s.snapshot_id
        
            JOIN users u
                ON sm.user_id = u.user_id
        
            JOIN followers f
                ON sm.user_id = f.user_id
        
        ),
        
        reconciled_export AS (
        
            SELECT
                r.batch_id,
        
                COALESCE(u.username, r.username) AS username,
        
                r.user_id,
        
                CASE
                    WHEN lf.user_id IS NOT NULL THEN 1
                    ELSE r.is_follower
                END AS is_follower,
        
                r.is_following,
        
                CASE
                    WHEN lf.user_id IS NOT NULL
                         AND r.is_following = 1 THEN 1
                    ELSE r.is_mutual
                END AS is_mutual,
        
                CASE
                    WHEN lf.user_id IS NOT NULL
                         AND r.is_following = 1 THEN 'MUTUAL'
                    WHEN lf.user_id IS NOT NULL
                         THEN 'FOLLOWER_ONLY'
                    ELSE r.relationship_status
                END AS relationship_status,
        
                r.follower_since,
                r.following_since,
                r.identity_status,
        
                CASE
                    WHEN lf.user_id IS NOT NULL
                        THEN 'EXPORT_AND_LIVE'
                    ELSE 'EXPORT_ONLY'
                END AS relationship_source,
        
                CASE
                    WHEN lf.user_id IS NOT NULL
                        THEN 'OBSERVED'
                    WHEN r.is_follower = 1
                        THEN 'UNVERIFIED'
                    ELSE 'NOT_OBSERVED'
                END AS membership_status,
        
                CASE
                    WHEN lf.user_id IS NOT NULL THEN 1
                    ELSE 0
                END AS in_latest_snapshot,
        
                lf.first_seen_at,
                lf.observed_at
        
            FROM export_relationships r
        
            LEFT JOIN live_followers lf
                ON r.user_id = lf.user_id
                AND r.identity_status = 'MATCHED'
        
            LEFT JOIN users u
                ON r.user_id = u.user_id
                AND r.identity_status = 'MATCHED'
        
        ),
        
        live_only AS (
        
            SELECT
                b.batch_id,
                lf.username,
                lf.user_id,
        
                1 AS is_follower,
        
                NULL AS is_following,
                NULL AS is_mutual,
        
                'FOLLOWER_RELATIONSHIP_UNKNOWN'
                    AS relationship_status,
        
                NULL AS follower_since,
                NULL AS following_since,
        
                'MATCHED' AS identity_status,
        
                'LIVE_ONLY' AS relationship_source,
        
                'OBSERVED' AS membership_status,
        
                1 AS in_latest_snapshot,
        
                lf.first_seen_at,
                lf.observed_at
        
            FROM live_followers lf
        
            CROSS JOIN latest_export b
        
            WHERE NOT EXISTS (
        
                SELECT 1
        
                FROM export_relationships r
        
                WHERE r.user_id = lf.user_id
                  AND r.identity_status = 'MATCHED'
        
            )
        
        )
        
        SELECT *
        FROM reconciled_export
        
        UNION ALL
        
        SELECT *
        FROM live_only;
        
        CREATE VIEW IF NOT EXISTS v_unified_live_relationships AS

            WITH latest_export AS (
            
                SELECT MAX(batch_id) AS batch_id
                FROM export_batches
                WHERE status = 'SUCCESS'
            
            ),
            
            latest_follower_snapshot AS (
            
                SELECT snapshot_id, is_complete
                FROM follower_snapshots
                WHERE status IN ('SUCCESS', 'PARTIAL')
                ORDER BY snapshot_id DESC
                LIMIT 1
            
            ),
            
            latest_following_snapshot AS (
            
                SELECT snapshot_id, is_complete
                FROM following_snapshots
                WHERE status IN ('SUCCESS', 'PARTIAL')
                ORDER BY snapshot_id DESC
                LIMIT 1
            
            ),
            
            export_relationships AS (
            
                SELECT r.*
            
                FROM v_unified_relationships r
            
                JOIN latest_export b
                    ON r.batch_id = b.batch_id
            
            ),
            
            live_followers AS (
            
                SELECT
                    sm.user_id,
                    sm.observed_at,
                    f.first_seen_at,
                    f.is_whitelisted
            
                FROM follower_snapshot_members sm
            
                JOIN latest_follower_snapshot s
                    ON sm.snapshot_id = s.snapshot_id
            
                JOIN followers f
                    ON sm.user_id = f.user_id
            
            ),
            
            live_following AS (
            
                SELECT
                    sm.user_id,
                    sm.observed_at,
                    f.first_seen_at,
                    f.is_whitelisted
            
                FROM following_snapshot_members sm
            
                JOIN latest_following_snapshot s
                    ON sm.snapshot_id = s.snapshot_id
            
                JOIN following f
                    ON sm.user_id = f.user_id
            
            ),
            
            live_identities AS (
            
                SELECT user_id
                FROM live_followers
            
                UNION
            
                SELECT user_id
                FROM live_following
            
            ),
            
            identity_population AS (
            
                SELECT
                    r.batch_id,
                    r.username,
                    r.user_id,
                    r.identity_status,
            
                    r.is_follower AS export_is_follower,
                    r.is_following AS export_is_following,
            
                    r.follower_since,
                    r.following_since,
            
                    1 AS has_export_record
            
                FROM export_relationships r
            
                UNION ALL
            
                SELECT
                    b.batch_id,
                    u.username,
                    li.user_id,
            
                    'MATCHED' AS identity_status,
            
                    NULL AS export_is_follower,
                    NULL AS export_is_following,
            
                    NULL AS follower_since,
                    NULL AS following_since,
            
                    0 AS has_export_record
            
                FROM live_identities li
            
                JOIN users u
                    ON li.user_id = u.user_id
            
                CROSS JOIN latest_export b
            
                WHERE NOT EXISTS (
            
                    SELECT 1
                    FROM export_relationships r
            
                    WHERE r.user_id = li.user_id
                      AND r.identity_status = 'MATCHED'
            
                )
            
            ),
            
            relationship_evidence AS (
            
                SELECT
                    p.batch_id,
            
                    COALESCE(u.username, p.username) AS username,
            
                    p.user_id,
                    p.identity_status,
            
                    p.export_is_follower,
                    p.export_is_following,
            
                    p.follower_since,
                    p.following_since,
            
                    p.has_export_record,
            
                    CASE
                        WHEN lf.user_id IS NOT NULL THEN 1
                        ELSE 0
                    END AS in_latest_follower_snapshot,
            
                    CASE
                        WHEN lg.user_id IS NOT NULL THEN 1
                        ELSE 0
                    END AS in_latest_following_snapshot,
            
                    lf.observed_at AS follower_observed_at,
                    lg.observed_at AS following_observed_at,
            
                    f.first_seen_at AS follower_first_seen_at,
                    g.first_seen_at AS following_first_seen_at,
            
                    f.is_whitelisted AS is_follower_whitelisted,
                    g.is_whitelisted AS is_following_whitelisted,
            
                    COALESCE(
            
                        (
                            SELECT is_complete
                            FROM latest_follower_snapshot
                        ),
            
                        0
            
                    ) AS follower_snapshot_complete,
            
                    COALESCE(
            
                        (
                            SELECT is_complete
                            FROM latest_following_snapshot
                        ),
            
                        0
            
                    ) AS following_snapshot_complete
            
                FROM identity_population p
            
                LEFT JOIN users u
                    ON p.user_id = u.user_id
                    AND p.identity_status = 'MATCHED'
            
                LEFT JOIN live_followers lf
                    ON p.user_id = lf.user_id
                    AND p.identity_status = 'MATCHED'
            
                LEFT JOIN live_following lg
                    ON p.user_id = lg.user_id
                    AND p.identity_status = 'MATCHED'
            
                LEFT JOIN followers f
                    ON p.user_id = f.user_id
                    AND p.identity_status = 'MATCHED'
            
                LEFT JOIN following g
                    ON p.user_id = g.user_id
                    AND p.identity_status = 'MATCHED'
            
            ),
            
            reconciled AS (
            
                SELECT
                    e.*,
            
                    CASE
            
                        WHEN in_latest_follower_snapshot = 1
                            THEN 1
            
                        WHEN identity_status = 'MATCHED'
                             AND follower_snapshot_complete = 1
                            THEN 0
            
                        WHEN export_is_follower = 1
                            THEN 1
            
                        ELSE NULL
            
                    END AS is_follower,
            
                    CASE
            
                        WHEN in_latest_following_snapshot = 1
                            THEN 1
            
                        WHEN identity_status = 'MATCHED'
                             AND following_snapshot_complete = 1
                            THEN 0
            
                        WHEN export_is_following = 1
                            THEN 1
            
                        ELSE NULL
            
                    END AS is_following,
            
                    CASE
            
                        WHEN in_latest_follower_snapshot = 1
                            THEN 'OBSERVED'
            
                        WHEN identity_status = 'MATCHED'
                             AND follower_snapshot_complete = 1
                            THEN 'CONFIRMED_ABSENT'
            
                        WHEN export_is_follower = 1
                            THEN 'UNVERIFIED'
            
                        ELSE 'UNKNOWN'
            
                    END AS follower_membership_status,
            
                    CASE
            
                        WHEN in_latest_following_snapshot = 1
                            THEN 'OBSERVED'
            
                        WHEN identity_status = 'MATCHED'
                             AND following_snapshot_complete = 1
                            THEN 'CONFIRMED_ABSENT'
            
                        WHEN export_is_following = 1
                            THEN 'UNVERIFIED'
            
                        ELSE 'UNKNOWN'
            
                    END AS following_membership_status
            
                FROM relationship_evidence e
            
            )
            
            SELECT
                r.*,
            
                CASE
            
                    WHEN is_follower = 1
                         AND is_following = 1
                        THEN 1
            
                    WHEN is_follower = 0
                         OR is_following = 0
                        THEN 0
            
                    ELSE NULL
            
                END AS is_mutual,
            
                CASE
            
                    WHEN in_latest_follower_snapshot = 1
                         AND in_latest_following_snapshot = 1
                        THEN 1
            
                    ELSE 0
            
                END AS is_observed_mutual,
            
                CASE
            
                    WHEN in_latest_follower_snapshot = 1
                         AND in_latest_following_snapshot = 1
                        THEN 'MUTUAL_OBSERVED'
            
                    WHEN in_latest_follower_snapshot = 1
                        THEN 'FOLLOWER_ONLY_OBSERVED'
            
                    WHEN in_latest_following_snapshot = 1
                        THEN 'FOLLOWING_ONLY_OBSERVED'
            
                    ELSE 'NOT_OBSERVED'
            
                END AS live_relationship_status,
            
                CASE
            
                    WHEN has_export_record = 1
                         AND (
                             in_latest_follower_snapshot = 1
                             OR in_latest_following_snapshot = 1
                         )
                        THEN 'EXPORT_AND_LIVE'
            
                    WHEN has_export_record = 1
                        THEN 'EXPORT_ONLY'
            
                    ELSE 'LIVE_ONLY'
            
                END AS relationship_source
            
            FROM reconciled r;

        """)

        conn.commit()

        print("Database initialized successfully.")
        print(f"Database location: {DB_PATH}")



    finally:
        conn.close()
