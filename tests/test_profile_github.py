"""Synthetic GitHub API fixtures. No credentials or network access are used."""

import base64
import json

import httpx
import pytest

from nextmove_ai.profile.github import GitHubClient, GitHubError
from nextmove_ai.profile.models import EvidenceKind, RepositoryRef, ReviewState
from nextmove_ai.profile.service import (
    create_user,
    get_profile,
    ingest_github,
    list_documents,
)

_SNAPSHOT = "a" * 40
_TREE = "b" * 40
_AUTHOR = "c" * 40
_OTHER_AUTHOR = "d" * 40
_REF = RepositoryRef(owner="sample-owner", repository="synthetic-project")
_ROOT = "/repos/sample-owner/synthetic-project"

_FILES = {
    "README.md": "# SYNTHETIC GITHUB FIXTURE\nTech stack mentions Docker and TensorFlow.\n",
    "requirements.txt": "numpy>=1\npandas>=2\n",
    "loader.py": "import pandas as pd\nimport numpy as np\n\ndata = pd.read_csv('sample.csv')\nvalues = np.array([1])\n",
    "shadowed.py": "import httpx as client\n\ndef example(client):\n    return client.get('https://example.test')\n",
    "frontend/app.ts": "import React from 'react';\n",
}


def _mock(request: httpx.Request, *, blame_available: bool = True) -> httpx.Response:
    assert request.url.host == "api.github.com"
    assert request.headers["authorization"] == "Bearer synthetic-fixture-token"
    path = request.url.path
    if path == "/user":
        return httpx.Response(200, json={"login": "sample-user"})
    if path == _ROOT:
        return httpx.Response(
            200,
            json={
                "id": 123,
                "full_name": "sample-owner/synthetic-project",
                "default_branch": "main",
                "fork": False,
                "description": "Synthetic GitHub project fixture",
                "language": "Rust",
            },
        )
    if path == f"{_ROOT}/commits/main":
        return httpx.Response(
            200, json={"sha": _SNAPSHOT, "commit": {"tree": {"sha": _TREE}}}
        )
    if path == f"{_ROOT}/git/trees/{_TREE}":
        assert request.url.params["recursive"] == "1"
        return httpx.Response(
            200,
            json={
                "truncated": False,
                "tree": [
                    {
                        "path": name,
                        "type": "blob",
                        "mode": "100644",
                        "size": len(content),
                    }
                    for name, content in _FILES.items()
                ]
                + [
                    {
                        "path": "secrets.env",
                        "type": "blob",
                        "mode": "100644",
                        "size": 42,
                    },
                    {
                        "path": "vendor/ignored.py",
                        "type": "blob",
                        "mode": "100644",
                        "size": 30,
                    },
                    {"path": "link.py", "type": "blob", "mode": "120000", "size": 20},
                ],
            },
        )
    if path.startswith(f"{_ROOT}/contents/"):
        name = path.removeprefix(f"{_ROOT}/contents/")
        assert request.url.params["ref"] == _SNAPSHOT
        return httpx.Response(
            200,
            json={
                "encoding": "base64",
                "content": base64.b64encode(_FILES[name].encode()).decode(),
            },
        )
    if path == "/graphql":
        arguments = json.loads(request.content)["variables"]
        assert arguments == {
            "owner": _REF.owner,
            "repo": _REF.repository,
            "commit": _SNAPSHOT,
            "path": "loader.py",
        }
        if not blame_available:
            return httpx.Response(
                200,
                json={"errors": [{"message": "Authorization failed"}], "data": None},
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "repository": {
                        "object": {
                            "blame": {
                                "ranges": [
                                    {
                                        "startingLine": 4,
                                        "endingLine": 4,
                                        "commit": {
                                            "oid": _AUTHOR,
                                            "author": {
                                                "user": {"login": "sample-user"}
                                            },
                                        },
                                    },
                                    {
                                        "startingLine": 5,
                                        "endingLine": 5,
                                        "commit": {
                                            "oid": _OTHER_AUTHOR,
                                            "author": {"user": {"login": "other-user"}},
                                        },
                                    },
                                ]
                            }
                        }
                    }
                }
            },
        )
    pytest.fail(f"Unexpected synthetic request: {request.method} {path}")


def test_github_only_credits_concrete_calls_on_attributed_lines():
    with httpx.Client(transport=httpx.MockTransport(_mock)) as client:
        report = GitHubClient(client, "synthetic-fixture-token").analyze(_REF)
    assert set(report.inspected_paths) == set(_FILES)
    supported = {
        item.skill: item
        for item in report.findings
        if item.kind == EvidenceKind.PROJECT
    }
    assert set(supported) == {"pandas", "python"}
    assert supported["pandas"].provenance.attributed_login == "sample-user"
    assert supported["pandas"].provenance.attributed_commit == _AUTHOR
    assert supported["pandas"].provenance.snapshot_commit == _SNAPSHOT
    assert supported["pandas"].provenance.line == 4
    assert str(supported["pandas"].provenance.url).endswith("/loader.py#L4")
    assert "pd.read_csv" in supported["pandas"].provenance.quote
    weak = {
        item.skill for item in report.findings if item.kind == EvidenceKind.UNAVAILABLE
    }
    assert {"numpy", "docker", "tensorflow", "react"} <= weak
    assert "rust" not in {item.skill for item in report.findings}
    assert "httpx" not in {item.skill for item in report.findings}


def test_missing_blame_keeps_context_without_attributing_code():
    def respond(request: httpx.Request) -> httpx.Response:
        return _mock(request, blame_available=False)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report = GitHubClient(client, "synthetic-fixture-token").analyze(_REF)
    assert all(item.kind == EvidenceKind.UNAVAILABLE for item in report.findings)
    assert any("line attribution" in issue for issue in report.warnings)


def test_github_denies_unavailable_repository_without_persisting_records(database):
    user = create_user(database)

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(200, json={"login": "sample-user"})
        return httpx.Response(403)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(GitHubError, match="HTTP 403"):
            ingest_github(
                database, user, GitHubClient(client, "synthetic-fixture-token"), _REF
            )
    assert list_documents(database, user) == ()


def test_github_ingestion_persists_pinned_evidence_without_token(database):
    user = create_user(database)
    with httpx.Client(transport=httpx.MockTransport(_mock)) as client:
        github = GitHubClient(client, "synthetic-fixture-token")
        first = ingest_github(database, user, github, _REF)
        second = ingest_github(database, user, github, _REF)
    assert first.id == second.id
    assert first.project_id == second.project_id
    assert first.metadata["snapshot_commit"] == _SNAPSHOT
    assert "synthetic-fixture-token" not in first.model_dump_json()
    profile = get_profile(database, user)
    assert len(profile.projects) == 1
    assert any(
        item.kind == EvidenceKind.PROJECT and item.state == ReviewState.PENDING
        for skill in profile.skills
        for item in skill.evidence
    )
