"""Generate local credentials; values are printed only on this explicit operator command."""
from getpass import getpass
import secrets
from app.core.security import password_hash


def main():
    password = getpass("Owner password (at least 14 characters): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match")
    print("OWNER_PASSWORD_HASH=" + password_hash(password))
    print("SESSION_SECRET=" + secrets.token_urlsafe(48))
    print("WORKFLOW_API_TOKEN=" + secrets.token_urlsafe(48))
    print("Store these as private Vercel environment values. Do not commit them.")


if __name__ == "__main__":
    main()
