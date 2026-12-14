"""Root conftest: sets the test environment before anything imports the application.

It is also the only place pytest allows plugin registration.
"""

import os

_base_name = os.environ.get("GYMFLOW_DB_NAME", "gymflow")
os.environ["GYMFLOW_DB_NAME"] = _base_name.removesuffix("_test") + "_test"
os.environ["GYMFLOW_ENVIRONMENT"] = "test"
# Tests never call a real model, except the evaluation set when asked for.
if os.environ.get("RUN_EVALS") != "1":
    os.environ["GYMFLOW_OPENAI_API_KEY"] = ""

# Tests never send email or accept the scheduler's real key.
for _name in ("SMTP_HOST", "EMAIL_FROM", "AUTOMATION_KEY"):
    os.environ[f"GYMFLOW_{_name}"] = ""

pytest_plugins = ["tests.security_fixtures"]
