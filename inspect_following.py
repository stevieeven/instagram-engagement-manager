from src.instagram_client import authenticate


def main():

    client = authenticate()

    user_id = client.user_id

    print("\n=== Following Capability Test ===")

    account = client.user_info(user_id)

    print(
        f"Account following count: "
        f"{account.following_count}"
    )

    print("\nRetrieving sample following records...")

    following = client.user_following(
        user_id,
        amount=10,
    )

    print(
        f"\nResponse type: {type(following).__name__}"
    )

    print(
        f"Retrieved accounts: {len(following)}"
    )

    print("\n=== Sample Following Accounts ===")

    for account_id, user in following.items():

        print(
            f"User ID: {account_id} | "
            f"Username: {user.username}"
        )

    print("\n=== Validation ===")

    assert isinstance(following, dict)

    assert len(following) <= 10

    for account_id, user in following.items():

        assert str(account_id) == str(user.pk)

        assert user.username

    print("Following capability validation: PASS")


if __name__ == "__main__":
    main()