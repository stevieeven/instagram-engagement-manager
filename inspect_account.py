
from src.instagram_client import authenticate


def main():

    print("\n=== INSTAGRAM ACCOUNT INSPECTION ===\n")

    client = authenticate()

    # Retrieve user profile metadata
    user = client.user_info(client.user_id)

    print(f"User ID: {user.pk}")
    print(f"Username: {user.username}")
    print(f"Follower count: {user.follower_count}")
    print(f"Following count: {user.following_count}")
    print(f"Media count: {user.media_count}")


if __name__ == "__main__":
    main()
