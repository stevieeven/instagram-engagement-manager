
from getpass import getpass
from pathlib import Path

from instagrapi import Client


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SESSION_FILE = PROJECT_ROOT / "sessions" / "instagram_session.json"


def authenticate() -> Client:
    """
    Authenticate using an existing Instagram session
    or establish a new session if one does not exist.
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

        SESSION_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        client.dump_settings(SESSION_FILE)

        print("Instagram session saved successfully.")

    return client

def authenticate_existing_session() -> Client:
    """
    Authenticate using a saved session without
    prompting for credentials.
    """

    if not SESSION_FILE.exists():

        raise RuntimeError(
            "No saved Instagram session found. "
            "Establish a session using the CLI first."
        )

    client = Client()

    print("Loading existing Instagram session...")

    client.load_settings(SESSION_FILE)

    client.account_info()

    return client
