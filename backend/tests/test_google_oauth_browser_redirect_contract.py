"""Static regression checks for the same-tab OAuth browser integration.

The secure callback and one-time session-bound state are implemented and
independently tested by the backend owner; these tests cover the JS boundary.
"""

from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[1] / "app" / "static"


def test_drive_connect_uses_same_tab_backend_authorization():
    script = (STATIC_DIR / "drive-picker.js").read_text(encoding="utf-8")

    assert 'GOOGLE_START_ENDPOINT = "/api/auth/google/authorize"' in script
    assert 'method: "POST"' in script
    assert "window.location.assign(target.href)" in script
    assert 'target.hostname !== "accounts.google.com"' in script
    assert 'target.pathname !== "/o/oauth2/v2/auth"' in script
    assert 'ux_mode: "popup"' not in script
    assert "initCodeClient" not in script
    assert 'GOOGLE_REDIRECT_URI = "postmessage"' not in script


def test_browser_refreshes_connection_only_from_authenticated_backend():
    script = (STATIC_DIR / "drive-picker.js").read_text(encoding="utf-8")

    assert 'getJson("/api/auth/google/connection", {cache: "no-store"})' in script
    assert 'url.searchParams.delete("google_oauth")' in script
    assert 'window.history.replaceState(' in script
    assert 'window.addEventListener("pageshow"' in script
    assert 'document.addEventListener("visibilitychange"' in script
    assert "await connectionCheck()" in script
    assert "choose.disabled = !connected || !config" in script


def test_browser_never_posts_google_code_or_token_to_connection_endpoint():
    script = (STATIC_DIR / "drive-picker.js").read_text(encoding="utf-8")

    assert 'method: "POST",' in script
    assert "authorization_code: result.code" not in script
    assert "redirect_uri: GOOGLE_REDIRECT_URI" not in script
    assert "authorization_url" in script
    assert 'window.dispatchEvent(new CustomEvent("cs45:submission-created"' in script
