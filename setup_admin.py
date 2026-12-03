"""Set or rotate local administrator credentials interactively."""

import os
import re
import shutil
import sys
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import set_key

from config import ENV_FILE
from services.auth_service import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, create_password_hash


def read_password(prompt: str) -> str:
    """Mask Windows console input and otherwise use hidden input."""
    if os.name != "nt" or not (sys.stdin.isatty() and sys.stderr.isatty()):
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            return getpass(prompt)

    from msvcrt import getwch

    characters: list[str] = []
    print(prompt, end="", file=sys.stderr, flush=True)
    try:
        while True:
            char = getwch()
            if char in ("\r", "\n"):
                return "".join(characters)
            if char in ("\x00", "\xe0"):
                getwch()  # Consume the scan code from a special key.
            elif char == "\x03":
                raise KeyboardInterrupt
            elif char == "\x1a":
                raise EOFError
            elif char == "\b":
                if characters:
                    characters.pop()
                    print("\b \b", end="", file=sys.stderr, flush=True)
            elif "\ud800" <= char <= "\udbff":
                # Windows returns supplementary Unicode characters as two units.
                high = char
                char = getwch()
                if "\udc00" <= char <= "\udfff":
                    pair = (high + char).encode("utf-16-le", "surrogatepass")
                    characters.append(pair.decode("utf-16-le"))
                    print("*", end="", file=sys.stderr, flush=True)
            elif char.isprintable():
                characters.append(char)
                print("*", end="", file=sys.stderr, flush=True)
    finally:
        print(file=sys.stderr, flush=True)


def save_credentials(path: Path, username: str, digest: str, salt: str) -> None:
    """Replace only admin fields and publish the updated file atomically."""
    with NamedTemporaryFile(dir=path.parent, prefix=".env.", delete=False) as file:
        temp = Path(file.name)
    try:
        if path.exists():
            shutil.copyfile(path, temp)
        for name, value in (
            ("ADMIN_USERNAME", username),
            ("ADMIN_PASSWORD_HASH", digest),
            ("ADMIN_PASSWORD_SALT", salt),
        ):
            set_key(temp, name, value)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main() -> None:
    """Read credentials securely and store only the derived password data."""
    try:
        username = input("Administrator username: ").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", username):
            raise ValueError("Enter a username using letters, digits, or _.@-.")
        password = read_password(
            f"Password ({MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH:,} characters): "
        )
        confirmation = read_password("Confirm password: ")
        if password != confirmation:
            raise ValueError("Passwords do not match.")
        digest, salt = create_password_hash(password)
        save_credentials(ENV_FILE, username, digest, salt)
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("Setup cancelled. Use a terminal that supports hidden password entry.")
    except (OSError, UnicodeError):
        print("Could not update the administrator configuration.")
    except ValueError as error:
        print(f"Error: {error}")
    else:
        print("Administrator credentials saved.")


if __name__ == "__main__":
    main()
