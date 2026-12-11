import tempfile

from cryptography.fernet import Fernet

from partner import create_app

ORIGIN = "https://partner.example"
CLIENT_ID = "example_test"
SECRET = "c" * 43


def make_app(testcase, **overrides):
    directory = tempfile.TemporaryDirectory()
    testcase.addCleanup(directory.cleanup)
    config = {
        "TESTING": True,
        "DATA_DIR": directory.name,
        "PARTNER_ORIGIN": ORIGIN,
        "MUSECAT_CLIENT_ID": CLIENT_ID,
        "MUSECAT_CLIENT_SECRET": SECRET,
        "SESSION_SECRET": "x" * 43,
        "DATA_KEY": Fernet.generate_key().decode(),
    }
    config.update(overrides)
    return create_app(config)


def csrf(http):
    http.get("/", base_url=ORIGIN)
    with http.session_transaction(base_url=ORIGIN) as sess:
        return sess["csrf"]
