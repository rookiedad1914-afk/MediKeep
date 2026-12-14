# Register growth tables on Base before tests/conftest.py runs create_all.
import app.growth.models  # noqa: F401
