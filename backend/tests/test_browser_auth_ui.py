from pathlib import Path


STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_browser_has_access_token_input():
    html = (STATIC / "index.html").read_text()
    assert 'id="api-access-token"' in html
    assert 'type="password"' in html
    assert 'autocomplete="off"' in html


def test_browser_api_requests_send_auth_headers():
    script = (STATIC / "app.js").read_text()
    assert 'headers.Authorization = `Bearer ${token}`;' in script
    assert script.count("headers: browserApiHeaders(),") == 3


def test_browser_handles_auth_and_server_errors():
    script = (STATIC / "app.js").read_text()
    for status in (401, 403, 500, 503):
        assert f"statusCode === {status}" in script
