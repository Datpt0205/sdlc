from app import handle


def test_hello_returns_200() -> None:
    status, body = handle("/hello")
    assert status == 200
    assert body == {"message": "hello"}


def test_unknown_path_returns_404() -> None:
    status, _ = handle("/nope")
    assert status == 404
