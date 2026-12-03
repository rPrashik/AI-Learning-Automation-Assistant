"""Authenticate and manage leads from a local terminal."""

import json
import warnings
from getpass import GetPassWarning, getpass

from config import load_config
from services import admin_service as admin
from services.auth_service import AuthError, admin_auth
from services.automation_service import ActivityError
from services.lead_service import LeadError

MENU = """
1. View dashboard statistics
2. View leads
3. Search leads
4. Filter leads by status
5. Update lead status
6. View activity logs
7. Logout and exit
"""


def offset() -> int:
    """Read an optional page offset."""
    return read_number(input("Offset (Enter for 0): ").strip() or "0")


def read_number(value: str) -> int:
    """Parse a terminal number with an error that does not echo input."""
    try:
        return int(value)
    except ValueError:
        raise ValueError("Enter a valid number.") from None


def main() -> None:
    """Require login before displaying any administrator data."""
    load_config()
    try:
        username = input("Administrator username: ").strip()
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            token = admin_auth.login(username, getpass("Password: "))
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print("Login cancelled. Use a terminal that supports hidden password entry.")
        return
    except AuthError as error:
        print(error)
        return

    try:
        while True:
            print(MENU)
            choice = input("Choice: ").strip()
            if choice == "7":
                break
            try:
                admin_auth.require_session(token)
                if choice == "1":
                    result = admin.dashboard_statistics(token)
                elif choice == "2":
                    result = admin.list_leads(token, offset=offset())
                elif choice == "3":
                    search = input("Name, email or interest: ")
                    result = admin.list_leads(token, search=search, offset=offset())
                elif choice == "4":
                    status = input("Status (New, Contacted, Closed): ").strip()
                    result = admin.list_leads(token, status=status, offset=offset())
                elif choice == "5":
                    lead_id = read_number(input("Lead ID: "))
                    status = input("New status (New, Contacted, Closed): ").strip()
                    changed = admin.update_lead_status(token, lead_id, status)
                    result = "Status updated." if changed else "Status already set."
                elif choice == "6":
                    result = admin.list_activities(token, offset=offset())
                else:
                    print("Choose an option from 1 to 7.")
                    continue
                print(json.dumps(result, indent=2, ensure_ascii=True))
            except AuthError as error:
                print(error)
                break
            except (LeadError, ActivityError) as error:
                print(f"Error: {error}")
            except ValueError as error:
                print(f"Error: {error}")
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        admin_auth.logout(token)
    print("Logged out.")


if __name__ == "__main__":
    main()
