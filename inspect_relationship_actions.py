
"""Inspect Instagram relationship action capabilities."""

import inspect

from importlib.metadata import version

from instagrapi import Client


METHODS = (
    "user_friendship_v1",
    "user_friendships_v1",
)


def main():

    print("=" * 70)
    print("INSTAGRAM RELATIONSHIP ACTION CAPABILITIES")
    print("=" * 70)

    print(f"\ninstagrapi version: {version('instagrapi')}")

    for method_name in METHODS:

        print("\n" + "-" * 70)
        print(f"METHOD: {method_name}")
        print("-" * 70)

        method = getattr(Client, method_name, None)

        if method is None:

            print("Available: NO")
            continue

        print("Available: YES")

        print(f"\nSignature:\n{inspect.signature(method)}")

        print("\nDocumentation:")
        print(inspect.getdoc(method) or "Not available")

        print("\nSource implementation:")

        try:

            print(inspect.getsource(method))

            print("\nAvailable friendship-related methods:")

            for name in dir(Client):

                if "friendship" in name.lower():

                    print(f"  {name}")

        except (OSError, TypeError) as exc:

             print(f"Source unavailable: {exc}")

    print("\n" + "=" * 70)
    print("INSPECTION COMPLETE")
    print("No authentication performed.")
    print("No Instagram API requests made.")
    print("No relationships modified.")
    print("=" * 70)


if __name__ == "__main__":

    main()
