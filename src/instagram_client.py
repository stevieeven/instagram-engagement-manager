
import json

from getpass import getpass
from pathlib import Path

from instagrapi import Client


PROJECT_ROOT = Path(__file__).resolve().parent.parent

SESSION_FILE = (
        PROJECT_ROOT / "sessions" / "instagram_session.json"
)

OWNER_FILE = (
        PROJECT_ROOT / "sessions" / "account_owner.json"
)


def normalize_owner_id(value) -> str:

    owner_id = str(value).strip()

    if not owner_id.isascii() or not owner_id.isdigit():
        raise RuntimeError("Invalid Instagram account ID.")

    return owner_id


def get_expected_owner_id() -> str:

    if not OWNER_FILE.exists():
        raise RuntimeError(
            "Account ownership has not been configured. "
            "Run authentication through the CLI first."
        )

    with OWNER_FILE.open("r", encoding="utf-8") as file:
        config = json.load(file)

    return normalize_owner_id(config["owner_id"])


def register_account_owner(client: Client) -> None:

    owner_id = normalize_owner_id(client.user_id)

    if OWNER_FILE.exists():
        validate_account_owner(client)
        return

    print(f"\nAuthenticated Instagram account ID: {owner_id}")

    confirmation = input(
        "Register this account as the application owner? [y/N]: "
    ).strip().lower()

    if confirmation != "y":
        raise RuntimeError("Account registration cancelled.")

    OWNER_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OWNER_FILE.open("x", encoding="utf-8") as file:
        json.dump(
            {"owner_id": owner_id},
            file,
            indent=4,
        )

    print("Account ownership registered successfully.")


def validate_account_owner(client: Client) -> None:

    expected_owner_id = get_expected_owner_id()
    actual_owner_id = normalize_owner_id(client.user_id)

    if actual_owner_id != expected_owner_id:
        raise RuntimeError(
            "Authenticated Instagram account does not match "
            "the registered application owner."
        )


def authenticate() -> Client:
    """
    Establish or reuse an Instagram session and validate
    the registered account owner.
    """

    client = Client()

    if SESSION_FILE.exists():

        print("Loading existing Instagram session...")

        client.load_settings(SESSION_FILE)
        client.account_info()

    else:

        username = input("Instagram username: ").strip()
        password = getpass("Instagram password: ")

        client.login(username, password)

    register_account_owner(client)
    validate_account_owner(client)

    SESSION_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    client.dump_settings(SESSION_FILE)

    print("Instagram session authenticated successfully.")

    return client


def authenticate_existing_session() -> Client:
    """
    Authenticate using a saved session without prompting
    for credentials or registering a new account owner.
    """

    if not SESSION_FILE.exists():
        raise RuntimeError(
            "No saved Instagram session found. "
            "Establish a session using the CLI first."
        )

    expected_owner_id = get_expected_owner_id()

    client = Client()

    print("Loading existing Instagram session...")

    client.load_settings(SESSION_FILE)
    client.account_info()

    if normalize_owner_id(client.user_id) != expected_owner_id:
        raise RuntimeError(
            "Authenticated Instagram account owner mismatch."
        )

    return client
