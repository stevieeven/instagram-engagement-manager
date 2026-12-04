
import json
from pathlib import Path


EXPORT_ROOT = Path("data/exports")

TARGET_FILES = {
    "followers.json",
    "followers_1.json",
    "following.json",
    "liked_posts.json",
    "post_comments_1.json",
    "story_likes.json",
    "stories.json",
    "archived_posts.json"
}


def describe_structure(data, depth=0):

    indent = "    " * depth

    if depth > 5:
        return

    if isinstance(data, dict):

        print(f"{indent}Object ({len(data)} keys)")

        for key, value in data.items():

            print(f"{indent}  {key}:")

            describe_structure(value, depth + 1)

    elif isinstance(data, list):

        print(f"{indent}Array ({len(data)} records)")

        if data:
            describe_structure(data[0], depth + 1)

    else:

        print(f"{indent}{type(data).__name__}")


def main():

    print("\n=== INSTAGRAM EXPORT PROFILING ===")

    files = sorted(EXPORT_ROOT.rglob("*.json"))

    print(f"\nTotal JSON files discovered: {len(files)}")

    for path in files:

        if path.name not in TARGET_FILES:
            continue

        print("\n" + "=" * 60)
        print(f"File: {path.relative_to(EXPORT_ROOT)}")
        print(f"Size: {path.stat().st_size:,} bytes")
        print("=" * 60)

        try:

            with path.open(
                    "r",
                    encoding="utf-8-sig"
            ) as file:

                data = json.load(file)

            describe_structure(data)

        except (OSError, ValueError) as exc:

            print(f"Profiling failed: {type(exc).__name__}")


if __name__ == "__main__":
    main()

