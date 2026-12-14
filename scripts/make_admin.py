"""Give an existing account admin rights (needed to manage products).

Run from the grocery_backend folder:

    ./venv/Scripts/python.exe -m scripts.make_admin --email you@example.com
"""

import argparse

from app.db.sqlite_client import get_sqlite_connection


def main() -> None:
    parser = argparse.ArgumentParser(description="Promote an account to admin")
    parser.add_argument("--email", required=True, help="Email of an existing account")
    parser.add_argument("--revoke", action="store_true", help="Remove admin rights")
    args = parser.parse_args()

    with get_sqlite_connection() as conn:
        cursor = conn.execute(
            "UPDATE users SET is_admin = ? WHERE email = ?",
            (0 if args.revoke else 1, args.email.lower()),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise SystemExit(f"No account found for {args.email}")

    action = "revoked" if args.revoke else "granted"
    print(f"Admin access {action} for {args.email}")


if __name__ == "__main__":
    main()
