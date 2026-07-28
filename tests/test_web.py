from fastapi.testclient import TestClient

from reel_pipeline.web import app


def test_health_and_reel_api():
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        invalid = client.post("/api/v1/jobs", json={"url": "https://example.com/video"})
        assert invalid.status_code == 422
        created = client.post(
            "/api/v1/jobs",
            json={"url": "https://www.instagram.com/reel/Abc123/", "provider": "gemini"},
        )
        assert created.status_code == 202
        body = created.json()
        assert body["status"] == "queued"
        assert client.get(f"/api/v1/jobs/{body['id']}").status_code == 200


def test_setup_masks_secrets():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/setup",
            json={"default_provider": "gemini", "gemini_api_key": "top-secret"},
        )
        assert response.status_code == 200
        assert response.json()["gemini_api_key"] is True
        assert "top-secret" not in client.get("/api/v1/setup").text


def test_share_target_accepts_instagram_post_permalink():
    with TestClient(app, follow_redirects=False) as client:
        response = client.post("/share", data={"text": "https://www.instagram.com/p/Abc123/"})
        assert response.status_code == 303
        assert "job=" in response.headers["location"]
