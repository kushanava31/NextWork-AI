"""Phase 17 evidence boundaries and private feedback integration."""

from fastapi.testclient import TestClient

from nextmove_ai.api.app import create_app
from nextmove_ai.api.tokens import issue
from nextmove_ai.growth.projects import project_key
from nextmove_ai.profile.service import create_user
from nextmove_ai.profile.taxonomy import DOMAIN_SKILLS, PREREQUISITES
from nextmove_ai.profile.vocabulary import VOCABULARY, find_skills
from nextmove_ai.recommendations.skill_signals import skill_mentions


def test_taxonomy_and_local_requirement_context():
    assert all(set(members) <= VOCABULARY.keys() for members in DOMAIN_SKILLS.values())
    assert all(
        set(values) | {key} <= VOCABULARY.keys()
        for key, values in PREREQUISITES.items()
    )
    assert find_skills("React Native and TypeScript; SQLTooling") == (
        "react-native",
        "typescript",
    )
    mentions = skill_mentions(
        "About us: We use Docker.\nRequired skills: Python; knowledge of SQL preferred.\n"
        "Preferred qualifications:\nKubernetes is not required.\nResponsibilities:\nNo prior experience with GraphQL."
    )
    assert {(item.skill, item.signal) for item in mentions} == {
        ("docker", "incidental"),
        ("python", "required"),
        ("sql", "preferred"),
        ("kubernetes", "incidental"),
        ("graphql", "incidental"),
    }


def test_private_feedback_merges_and_blocks_cross_user_access(database):
    owner, other = create_user(database), create_user(database)
    headers = [
        {"Authorization": f"Bearer {issue(database, user)}"} for user in (owner, other)
    ]
    project = project_key("Reproducible event data pipeline")
    url = f"/v1/career/feedback/project/{project}"
    with TestClient(create_app(engine=database)) as client:
        assert (
            client.patch(
                url, json={"project_rating": 4}, headers=headers[0]
            ).status_code
            == 204
        )
        assert (
            client.patch(
                url, json={"reason": "Needs a sample input"}, headers=headers[0]
            ).status_code
            == 204
        )
        assert (
            client.patch(url, json={"outcome": "offer"}, headers=headers[0]).status_code
            == 422
        )
        own = client.get(url, headers=headers[0]).json()
        assert own["payload"]["project_rating"] == 4
        assert own["payload"]["reason"] == "Needs a sample input"
        assert own["provenance"] == "user-entered"
        assert client.get(url, headers=headers[1]).json() is None
        assert client.delete(url, headers=headers[1]).status_code == 204
        assert client.get(url, headers=headers[0]).json()["target"] == str(project)
        assert client.get("/v1/career/evidence", headers=headers[0]).json()[
            "user_id"
        ] == str(owner)


def test_skill_share_changes_require_two_independent_monthly_samples():
    from nextmove_ai.growth.market import _skill_changes

    periods = {"2026-10": [{"python"}, {"sql"}], "2026-11": [{"python"}, {"python"}]}
    assert _skill_changes(periods, minimum=3) == ()
    changes = {
        row.skill: row.change_percentage_points
        for row in _skill_changes(periods, minimum=2)
    }
    assert changes == {"python": 50.0, "sql": -50.0}
