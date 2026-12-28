"""Create the first or another doctor account from a trusted server terminal."""

from __future__ import annotations

import argparse
from getpass import getpass

from backend.platform_store import create_doctor


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a Carepath doctor login.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    arguments = parser.parse_args()

    password = getpass("Doctor password (12+ characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")
    try:
        doctor_id = create_doctor(arguments.email, arguments.name, password)
    except ValueError as error:
        parser.error(str(error))
    print(f"Doctor account created (id={doctor_id}, email={arguments.email.strip().casefold()}).")


if __name__ == "__main__":
    main()