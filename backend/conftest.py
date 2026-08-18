import os

os.environ["DATABASE_URL"] = "sqlite:///./test_dharanetra.db"
os.environ["MQTT_ENABLED"] = "false"

TEST_DB = "./test_dharanetra.db"


def pytest_sessionstart(session) -> None:
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)


def pytest_sessionfinish(session, exitstatus) -> None:
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)