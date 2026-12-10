from datetime import datetime, timezone

from instagrapi import Client

from src.database import get_connection

from src.repository import (
    upsert_user,
    upsert_engagement
)

from src.snapshots import persist_follower_snapshot

from src.following_snapshots import persist_following_snapshot


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ingest_followers(
        client: Client,
        amount: int = 20
) -> int:
    """
    Retrieve followers and persist user and follower
    records using transactional, idempotent upserts.
    """

    conn = get_connection()
    started_at = utc_now()

    cursor = conn.execute("""
        INSERT INTO ingestion_runs (
            started_at,
            source,
            status
        )
        VALUES (?, ?, ?)
    """, (started_at, "followers", "RUNNING"))

    run_id = cursor.lastrowid
    conn.commit()

    try:
        print("\n--- FOLLOWER INGESTION ---")

        followers = client.user_followers(
            client.user_id,
            amount=amount
        )

        observed_at = utc_now()

        print(f"Followers retrieved: {len(followers)}")

        with conn:

            for follower in followers.values():

                user_id = str(follower.pk)
                username = follower.username

                # Upsert user identity
                conn.execute("""
                    INSERT INTO users (
                        user_id,
                        username,
                        first_seen_at,
                        last_seen_at
                    )
                    VALUES (?, ?, ?, ?)

                    ON CONFLICT(user_id) DO UPDATE SET
                        username = excluded.username,
                        last_seen_at = excluded.last_seen_at

                """, (
                    user_id,
                    username,
                    observed_at,
                    observed_at
                ))

                # Upsert follower relationship
                conn.execute("""
                    INSERT INTO followers (
                        user_id,
                        first_seen_at,
                        last_seen_at,
                        is_current
                    )
                    VALUES (?, ?, ?, 1)

                    ON CONFLICT(user_id) DO UPDATE SET
                        last_seen_at = excluded.last_seen_at,
                        is_current = 1

                """, (
                    user_id,
                    observed_at,
                    observed_at
                ))

            # Record successful ingestion
            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'SUCCESS',
                    records_retrieved = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                len(followers),
                run_id
            ))

        print("Follower ingestion completed successfully.")

        return len(followers)

    except Exception as exc:

        conn.rollback()

        with conn:
            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'FAILED',
                    error_message = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                type(exc).__name__,
                run_id
            ))

        raise


def ingest_media(
        client: Client,
        source: str = "posts",
        amount: int = 5
) -> int:
    """
    Retrieve and persist Instagram media using
    transactional, idempotent upserts.

    Supported sources:
        posts
        stories
    """

    if source not in ("posts", "stories"):
        raise ValueError(f"Unsupported source: {source}")

    conn = get_connection()
    started_at = utc_now()

    cursor = conn.execute("""
        INSERT INTO ingestion_runs (
            started_at,
            source,
            status
        )
        VALUES (?, ?, ?)
    """, (started_at, source, "RUNNING"))

    run_id = cursor.lastrowid
    conn.commit()

    try:
        print(f"\n--- {source.upper()} INGESTION ---")

        # Extract
        if source == "posts":
            media_items = client.user_medias(
                client.user_id,
                amount=amount
            )
        else:
            media_items = client.user_stories(
                client.user_id
            )

        observed_at = utc_now()

        print(f"Media records retrieved: {len(media_items)}")

        # Transform and load
        with conn:

            for item in media_items:

                media_id = str(item.pk)

                if source == "stories":
                    media_type = "story"
                elif item.product_type == "clips":
                    media_type = "reel"
                else:
                    media_type = "post"

                published_at = item.taken_at.astimezone(
                    timezone.utc
                ).isoformat()

                like_count = getattr(
                    item, "like_count", None
                )

                comment_count = getattr(
                    item, "comment_count", None
                )

                conn.execute("""
                    INSERT INTO media (
                        media_id,
                        media_type,
                        published_at,
                        like_count,
                        comment_count,
                        last_collected_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)

                    ON CONFLICT(media_id) DO UPDATE SET
                        media_type = excluded.media_type,
                        like_count = excluded.like_count,
                        comment_count = excluded.comment_count,
                        last_collected_at =
                            excluded.last_collected_at

                """, (
                    media_id,
                    media_type,
                    published_at,
                    like_count,
                    comment_count,
                    observed_at
                ))

            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'SUCCESS',
                    records_retrieved = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                len(media_items),
                run_id
            ))

        print(f"{source.capitalize()} ingestion completed.")

        return len(media_items)

    except Exception as exc:

        conn.rollback()

        with conn:
            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'FAILED',
                    error_message = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                type(exc).__name__,
                run_id
            ))

        raise


def ingest_post_engagement(
        client: Client,
        amount: int = 1
) -> int:
    """
    Retrieve likes and comments for previously
    ingested posts and reels.
    """

    conn = get_connection()

    cursor = conn.execute("""
        INSERT INTO ingestion_runs (
            started_at,
            source,
            status
        )
        VALUES (?, ?, ?)
    """, (
        utc_now(),
        "post_engagement",
        "RUNNING"
    ))

    run_id = cursor.lastrowid
    conn.commit()

    total_events = 0

    try:
        print("\n--- POST ENGAGEMENT INGESTION ---")

        posts = conn.execute("""
            SELECT media_id, media_type
            FROM media
            WHERE media_type IN ('post', 'reel')
            ORDER BY published_at DESC
            LIMIT ?
        """, (amount,)).fetchall()

        print(f"Posts selected: {len(posts)}")

        # Extract before opening the write transaction
        extracted = []

        for post in posts:

            media_id = post["media_id"]

            print(f"\nProcessing media: {media_id}")

            likers = client.media_likers(
                int(media_id)
            )

            likes_observed_at = utc_now()

            comments = client.media_comments(
                int(media_id)
            )

            comments_observed_at = utc_now()

            print(f"Likes retrieved: {len(likers)}")
            print(f"Comments retrieved: {len(comments)}")

            extracted.append((
                media_id,
                likers,
                comments,
                likes_observed_at,
                comments_observed_at
            ))

        # Transform and load atomically
        with conn:

            for (
                    media_id,
                    likers,
                    comments,
                    likes_observed_at,
                    comments_observed_at
            ) in extracted:

                for liker in likers:

                    user_id = str(liker.pk)

                    upsert_user(
                        conn,
                        user_id,
                        liker.username,
                        likes_observed_at
                    )

                    upsert_engagement(
                        conn=conn,
                        user_id=user_id,
                        media_id=media_id,
                        engagement_type="post_like",
                        observed_at=likes_observed_at
                    )

                    total_events += 1

                for comment in comments:

                    user_id = str(comment.user.pk)

                    engaged_at = (
                        comment.created_at_utc
                        .astimezone(timezone.utc)
                        .isoformat()
                    )

                    upsert_user(
                        conn,
                        user_id,
                        comment.user.username,
                        comments_observed_at
                    )

                    upsert_engagement(
                        conn=conn,
                        user_id=user_id,
                        media_id=media_id,
                        engagement_type="post_comment",
                        observed_at=comments_observed_at,
                        source_event_id=str(comment.pk),
                        engaged_at=engaged_at
                    )

                    total_events += 1

            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'SUCCESS',
                    records_retrieved = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                total_events,
                run_id
            ))

        return total_events

    except Exception as exc:

        conn.rollback()

        with conn:
            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'FAILED',
                    error_message = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                type(exc).__name__,
                run_id
            ))

        raise


def ingest_story_engagement(
        client: Client
) -> int:
    """
    Retrieve and persist individual likes
    for currently active Instagram stories.
    """

    conn = get_connection()

    cursor = conn.execute("""
        INSERT INTO ingestion_runs (
            started_at,
            source,
            status
        )
        VALUES (?, ?, ?)
    """, (
        utc_now(),
        "story_engagement",
        "RUNNING"
    ))

    run_id = cursor.lastrowid
    conn.commit()

    total_events = 0

    try:
        print("\n--- STORY ENGAGEMENT INGESTION ---")

        # Extract currently active stories
        stories = client.user_stories(
            client.user_id
        )

        print(f"Active stories: {len(stories)}")

        extracted = []

        for story in stories:

            media_id = str(story.pk)

            print(f"\nProcessing story: {media_id}")

            likers = client.story_likers(
                story.pk
            )

            observed_at = utc_now()

            print(f"Likes retrieved: {len(likers)}")

            extracted.append((
                story,
                likers,
                observed_at
            ))

        # Transform and load atomically
        with conn:

            for story, likers, observed_at in extracted:

                media_id = str(story.pk)

                published_at = (
                    story.taken_at
                    .astimezone(timezone.utc)
                    .isoformat()
                )

                # Ensure the parent media record exists
                conn.execute("""
                    INSERT INTO media (
                        media_id,
                        media_type,
                        published_at,
                        last_collected_at
                    )
                    VALUES (?, ?, ?, ?)

                    ON CONFLICT(media_id) DO UPDATE SET
                        last_collected_at =
                            excluded.last_collected_at

                """, (
                    media_id,
                    "story",
                    published_at,
                    observed_at
                ))

                for liker in likers:

                    user_id = str(liker.pk)

                    upsert_user(
                        conn,
                        user_id=user_id,
                        username=liker.username,
                        observed_at=observed_at
                    )

                    upsert_engagement(
                        conn=conn,
                        user_id=user_id,
                        media_id=media_id,
                        engagement_type="story_like",
                        observed_at=observed_at
                    )

                    total_events += 1

            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'SUCCESS',
                    records_retrieved = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                total_events,
                run_id
            ))

        return total_events

    except Exception as exc:

        conn.rollback()

        with conn:
            conn.execute("""
                UPDATE ingestion_runs
                SET completed_at = ?,
                    status = 'FAILED',
                    error_message = ?
                WHERE run_id = ?
            """, (
                utc_now(),
                type(exc).__name__,
                run_id
            ))

        raise


def ingest_follower_snapshot(
        client: Client,
        amount: int = 20
) -> int:
    """
    Collect a limited follower snapshot.

    Extraction completeness is deliberately
    unverified during initial integration.
    """

    if amount <= 0:
        raise ValueError("Amount must be positive.")

    conn = get_connection()

    try:

        cursor = conn.execute("""
            INSERT INTO ingestion_runs (
                started_at,
                source,
                status
            )
            VALUES (?, ?, ?)
        """, (
            utc_now(),
            "follower_snapshot",
            "RUNNING"
        ))

        run_id = cursor.lastrowid
        conn.commit()

        try:

            print("\n--- FOLLOWER SNAPSHOT INGESTION ---")

            # Retrieve source population metadata
            account = client.user_info(client.user_id)

            expected_count = account.follower_count

            print(f"Expected followers: {expected_count}")
            print(f"Requested followers: {amount}")

            # Extract a limited follower population
            followers = client.user_followers(
                client.user_id,
                amount=amount
            )

            # Normalize source records
            normalized = {
                str(user.pk): user.username
                for user in followers.values()
            }

            retrieved_count = len(normalized)

            print(f"Retrieved followers: {retrieved_count}")

            # Persist snapshot and audit atomically
            with conn:

                snapshot_id = persist_follower_snapshot(
                    conn=conn,
                    followers=normalized,
                    expected_count=expected_count,
                    extraction_complete=False
                )

                conn.execute("""
                    UPDATE ingestion_runs
                    SET completed_at = ?,
                        status = 'SUCCESS',
                        records_retrieved = ?
                    WHERE run_id = ?
                """, (
                    utc_now(),
                    retrieved_count,
                    run_id
                ))

            print(f"Snapshot ID: {snapshot_id}")
            print("Snapshot status: PARTIAL")

            return retrieved_count

        except Exception as exc:

            conn.rollback()

            with conn:

                conn.execute("""
                    UPDATE ingestion_runs
                    SET completed_at = ?,
                        status = 'FAILED',
                        error_message = ?
                    WHERE run_id = ?
                """, (
                    utc_now(),
                    type(exc).__name__,
                    run_id
                ))

            raise

    finally:
        conn.close()

def ingest_following_snapshot(
        client,
        amount: int = 20,
) -> int:

    if (
            isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount <= 0
    ):
        raise ValueError(
            "amount must be a positive integer"
        )

    conn = get_connection()

    started_at = datetime.now(
        timezone.utc
    ).isoformat()

    run_id = None

    try:

        cursor = conn.execute(
            """
            INSERT INTO ingestion_runs (
                started_at,
                source,
                status,
                records_retrieved
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                started_at,
                "following_snapshot",
                "RUNNING",
                0,
            ),
        )

        run_id = cursor.lastrowid

        conn.commit()

        # Retrieve account metadata.

        account = client.user_info(
            client.user_id
        )

        expected_count = account.following_count

        print(
            f"Expected following count: "
            f"{expected_count}"
        )

        print(
            f"Requesting up to {amount} "
            f"following accounts..."
        )

        # Extract following relationships.

        following = client.user_following(
            client.user_id,
            amount=amount,
        )

        normalized = {
            str(user_id): user.username
            for user_id, user in following.items()
        }

        retrieved_count = len(normalized)

        print(
            f"Retrieved following accounts: "
            f"{retrieved_count}"
        )

        # Persist snapshot and ingestion audit
        # within the same transaction.

        snapshot_id = persist_following_snapshot(
            conn,
            normalized,
            expected_count=expected_count,
            extraction_complete=False,
        )

        completed_at = datetime.now(
            timezone.utc
        ).isoformat()

        conn.execute(
            """
            UPDATE ingestion_runs

            SET completed_at = ?,
                status = ?,
                records_retrieved = ?

            WHERE run_id = ?
            """,
            (
                completed_at,
                "SUCCESS",
                retrieved_count,
                run_id,
            ),
        )

        conn.commit()

        print(
            f"Following snapshot ID: "
            f"{snapshot_id}"
        )

        print("Snapshot status: PARTIAL")

        if expected_count > 0:

            coverage = (
                    retrieved_count
                    / expected_count
                    * 100
            )

            print(
                f"Following coverage: "
                f"{coverage:.2f}%"
            )

        print(
            "Following snapshot ingestion: SUCCESS"
        )

        return retrieved_count

    except Exception as exc:

        conn.rollback()

        if run_id is not None:

            conn.execute(
                """
                UPDATE ingestion_runs

                SET completed_at = ?,
                    status = ?,
                    error_message = ?

                WHERE run_id = ?
                """,
                (
                    datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "FAILED",
                    type(exc).__name__,
                    run_id,
                ),
            )

            conn.commit()

        raise

    finally:

        conn.close()

