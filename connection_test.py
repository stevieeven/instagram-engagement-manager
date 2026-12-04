
from getpass import getpass
from pathlib import Path

from instagrapi import Client


SESSION_FILE = Path("sessions/instagram_session.json")


def authenticate():
    client = Client()

    if SESSION_FILE.exists():
        print("Loading existing session...")

        client.load_settings(SESSION_FILE)

        # Validate the existing session
        client.account_info()

    else:
        username = input("Instagram username: ").strip()
        password = getpass("Instagram password: ")

        client.login(username, password)

        SESSION_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        client.dump_settings(SESSION_FILE)

        print("Session saved successfully.")

    return client


def main():
    client = authenticate()

    user_id = client.user_id

    print(f"\nAuthenticated user ID: {user_id}")

    # Retrieve sample followers
    followers = client.user_followers(
        user_id, amount=10
    )

    print("\n--- SAMPLE FOLLOWERS ---")

    for follower in followers.values():
        print(f"@{follower.username}")

    # Retrieve recent posts
    posts = client.user_medias(
        user_id, amount=5
    )

    print("\n--- RECENT POSTS ---")

    for post in posts:
        print(
            f"Post ID: {post.pk} | "
            f"Date: {post.taken_at} | "
            f"Likes: {post.like_count} | "
            f"Comments: {post.comment_count}"
        )

    # Analyze engagement on the latest post
    if posts:
        post = posts[0]

        print("\n--- POST LIKERS ---")

        likers = client.media_likers(post.pk)

        for user in likers:
            print(
                f"@{user.username} | "
                f"User ID: {user.pk}"
            )

        print(f"Total likers retrieved: {len(likers)}")

        print("\n--- POST COMMENTS ---")

        comments = client.media_comments(post.pk)

        for comment in comments:
            print(
                f"@{comment.user.username} | "
                f"User ID: {comment.user.pk} | "
                f"Date: {comment.created_at_utc}"
            )

        print(f"Total comments retrieved: {len(comments)}")


    # Retrieve currently available stories
    print("\n--- STORIES ---")

    stories = client.user_stories(user_id)

    print(f"Total stories retrieved: {len(stories)}")

    for story in stories:
        print(
            f"\nStory ID: {story.pk} | "
            f"Published: {story.taken_at}"
        )

        # Retrieve individual story likes
        likers = client.story_likers(story.pk)

        print(f"\nStory likes: {len(likers)}")

        for user in likers:
            print(
                f"@{user.username} | "
                f"User ID: {user.pk}"
            )

        # Retrieve a sample of archived stories
        print("\n--- ARCHIVED STORIES ---")

        archived_stories = client.archive_stories(amount=5)

        print(f"Archived stories retrieved: {len(archived_stories)}")

        for story in archived_stories:
            print(
                f"Story ID: {story.pk} | "
                f"Published: {story.taken_at}"
            )

if __name__ == "__main__":
    main()
