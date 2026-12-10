"""Synthetic organizer fixtures and the real authenticated programme API."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nextmove_ai.api.app import create_app
from nextmove_ai.api.tokens import issue
from nextmove_ai.profile.service import create_user
from nextmove_ai.source_intelligence.schema import Programme

SOURCE = {
    "key": "fixture-campus",
    "organizer": "Synthetic Campus",
    "official_url": "https://campus.example/programmes",
    "identity_reference": "Synthetic organizer provenance",
}


def notice(**changes):
    return {
        "external_id": "fixture-research",
        "title": "Synthetic Research Fellowship",
        "category": "fellowship",
        "organizer": SOURCE["organizer"],
        "source_url": "https://campus.example/programmes/research",
        "application_url": "https://apply.example/research",
        "observed_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "locations": [{"name": "Bengaluru, India"}],
        "work_mode": "on-site",
        "eligibility": ["Synthetic engineering degree requirement"],
        "deadline": (datetime.now(UTC) + timedelta(days=20)).date().isoformat(),
        "duration_weeks": 8,
        "stages": ["Synthetic portfolio review"],
    } | changes


def test_programme_permissions_projection_expiry_and_replay(database, monkeypatch):
    operator, participant = create_user(database), create_user(database)
    monkeypatch.setenv("NEXTMOVE_SOURCE_OPERATOR_IDS", str(operator))
    admin = {"Authorization": f"Bearer {issue(database, operator)}"}
    member = {"Authorization": f"Bearer {issue(database, participant)}"}
    with TestClient(create_app(engine=database, user_limit=100)) as client:
        assert (
            client.post(
                "/v1/source-admin/programme-sources", json=SOURCE, headers=member
            ).status_code
            == 403
        )
        review = client.post(
            "/v1/source-admin/programme-sources", json=SOURCE, headers=admin
        )
        assert review.status_code == 201
        key = review.json()["key"]
        permission = f"/v1/source-admin/boards/{key}/permission"
        intake = f"/v1/source-admin/programme-sources/{key}/intake"
        batch = {"records": [notice()]}
        decision = {
            "status": "authorized",
            "reference": "Synthetic signed scope",
            "expires_at": (datetime.now(UTC) + timedelta(days=7)).isoformat(),
            "catalogue_display": True,
            "commercial_display": True,
            "fields": ["eligibility", "programme_schedule"],
            "takedown_reference": "Synthetic contact",
        }
        assert client.get("/v1/programmes").status_code == 401
        assert client.post(intake, json=batch, headers=admin).status_code == 409
        assert client.put(permission, json=decision, headers=admin).status_code == 200
        foreign = {"records": [notice(source_url="https://different.example/research")]}
        assert client.post(intake, json=foreign, headers=admin).status_code == 409
        invalid_time = {
            "records": [
                notice(observed_at=(datetime.now(UTC) + timedelta(days=1)).isoformat())
            ]
        }
        assert client.post(intake, json=invalid_time, headers=admin).status_code == 409
        invalid_intake = {"records": [notice(category="job")]}
        assert (
            client.post(intake, json=invalid_intake, headers=admin).status_code == 422
        )
        assert client.post(intake, json=batch, headers=member).status_code == 403
        assert client.post(intake, json=batch, headers=admin).json() == {"stored": 1}
        assert client.post(intake, json=batch, headers=admin).json() == {"stored": 0}
        too_soon = {"records": [notice(external_id="second-notice")]}
        assert client.post(intake, json=too_soon, headers=admin).status_code == 409
        response = client.get(
            "/v1/programmes?category=fellowship&location=bengaluru", headers=member
        )
        (row,) = response.json()["items"]
        assert row["duration_weeks"] == 8 and row["stages"] == []
        assert row["eligibility"] == ["Synthetic engineering degree requirement"]
        assert (
            client.get("/v1/programmes?location=chennai", headers=member).json()[
                "items"
            ]
            == []
        )
        report = client.get("/v1/source-admin/coverage", headers=admin).json()
        assert report["india_programmes"] == 1
        assert report["candidate_boards"] == 0
        assert report["programmes_by_category"] == {"fellowship": 1}
        assert (
            client.put(
                permission,
                json={"status": "revoked", "reference": "Synthetic removal"},
                headers=admin,
            ).json()["removed"]
            == 1
        )
        assert client.get("/v1/programmes", headers=member).json()["items"] == []
        with Session(database) as session:
            assert session.scalar(select(func.count()).select_from(Programme)) == 0


def test_programme_deadlines_and_noncommercial_sources_are_excluded(
    database, monkeypatch
):
    operator = create_user(database)
    monkeypatch.setenv("NEXTMOVE_SOURCE_OPERATOR_IDS", str(operator))
    admin = {"Authorization": f"Bearer {issue(database, operator)}"}
    with TestClient(create_app(engine=database)) as client:
        key = client.post(
            "/v1/source-admin/programme-sources", json=SOURCE, headers=admin
        ).json()["key"]
        endpoint = f"/v1/source-admin/programme-sources/{key}/intake"
        decision = {
            "status": "authorized",
            "reference": "Synthetic scope",
            "catalogue_display": True,
            "takedown_reference": "Synthetic removal",
            "fields": ["programme_schedule"],
            "expires_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        }
        assert (
            client.put(
                f"/v1/source-admin/boards/{key}/permission",
                json=decision,
                headers=admin,
            ).status_code
            == 200
        )
        payload = {
            "records": [
                notice(
                    deadline=(datetime.now(UTC) - timedelta(days=3)).date().isoformat()
                )
            ]
        }
        assert client.post(endpoint, json=payload, headers=admin).status_code == 409
        decision["commercial_display"] = True
        assert (
            client.put(
                f"/v1/source-admin/boards/{key}/permission",
                json=decision,
                headers=admin,
            ).status_code
            == 200
        )
        assert client.post(endpoint, json=payload, headers=admin).json() == {
            "stored": 1
        }
        assert client.get("/v1/programmes", headers=admin).json()["items"] == []
