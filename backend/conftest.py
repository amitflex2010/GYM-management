"""Root conftest: sets the test environment before anything imports the application.

It is also the only place pytest allows plugin registration.
"""

import os

_base_name = os.environ.get("GYMFLOW_DB_NAME", "gymflow")
os.environ["GYMFLOW_DB_NAME"] = _base_name.removesuffix("_test") + "_test"
os.environ["GYMFLOW_ENVIRONMENT"] = "test"

pytest_plugins = ["tests.security_fixtures"]
