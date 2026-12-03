"""Collect one optional enquiry from the terminal."""

from config import load_config
from services.lead_service import LeadError, submit_lead


def main() -> None:
    """Prompt for details and show only the submitted lead ID."""
    load_config()
    try:
        full_name = input("Full name: ")
        email = input("Email: ")
        phone = input("Phone (optional): ")
        interest = input("Area of interest: ")
        enquiry = input("Enquiry (optional): ")
        consent = input("Consent to store this enquiry? Type yes to agree: ")
        lead_id = submit_lead(
            full_name, email, interest,
            phone=phone, enquiry=enquiry, consent=consent.strip().lower() == "yes",
        )
    except (EOFError, KeyboardInterrupt):
        print("\nSubmission cancelled.")
    except (ValueError, LeadError) as error:
        print(f"Error: {error}")
    else:
        print(f"Enquiry submitted. Lead ID: {lead_id}")


if __name__ == "__main__":
    main()
