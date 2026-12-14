"""Operator commands. Run: python -m app.cli create-platform-admin --email ... --name ..."""

import argparse
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.db import models  # noqa: F401  (registers every table for foreign keys)
from app.db.session import get_engine
from app.modules.identity import service as identity
from app.modules.identity.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-platform-admin")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    args = parser.parse_args(argv)

    try:
        TypeAdapter(EmailStr).validate_python(args.email)
    except ValidationError:
        sys.exit("That is not a valid email address.")

    # Never taken as an argument: arguments end up in shell history and process lists.
    password = os.environ.get("GYMFLOW_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        sys.exit(f"Password must be {PASSWORD_MIN_LENGTH}-{PASSWORD_MAX_LENGTH} characters.")

    with Session(get_engine()) as session:
        identity.create_platform_admin(session, args.email, args.name, password)
    print(f"{identity.normalize_email(args.email)} is a platform administrator.")


if __name__ == "__main__":
    main()
