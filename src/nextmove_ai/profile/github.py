"""Read-only analysis of a user-authorized GitHub repository snapshot."""

import ast
import base64
import binascii
import json
import re
from pathlib import PurePosixPath
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, HttpUrl, ValidationError

from .models import (
    EvidenceKind,
    InputModel,
    Provenance,
    RepositoryRef,
    Sha,
    SkillFinding,
    Slug,
)
from .vocabulary import find_skills

_MAX_HTTP_BYTES = 8 * 1024 * 1024
_MAX_FILE_BYTES = 48 * 1024
_OTHER_SOURCE_SUFFIXES = {
    ".c",
    ".cpp",
    ".cs",
    ".go",
    ".java",
    ".js",
    ".jsx",
    ".rs",
    ".sql",
    ".ts",
    ".tsx",
}
_MANIFESTS = {
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "pom.xml",
    "cargo.toml",
    "go.mod",
}
_SKIP_DIRS = {
    "vendor",
    "vendored",
    "node_modules",
    ".venv",
    "examples",
    "dist",
    "build",
    "third_party",
}
_PYTHON_MODULES = {
    "pandas": "pandas",
    "numpy": "numpy",
    "sklearn": "scikit-learn",
    "torch": "pytorch",
    "tensorflow": "tensorflow",
    "fastapi": "fastapi",
    "django": "django",
    "flask": "flask",
    "sqlalchemy": "sqlalchemy",
    "pytest": "pytest",
    "httpx": "httpx",
    "psycopg": "postgresql",
    "redis": "redis",
    "pymongo": "mongodb",
}
_BLAME_QUERY = """
query ProfileBlame($owner: String!, $repo: String!, $commit: GitObjectID!, $path: String!) {
  repository(owner: $owner, name: $repo) {
    object(oid: $commit) {
      ... on Commit {
        blame(path: $path) {
          ranges { startingLine endingLine commit { oid author { user { login } } } }
        }
      }
    }
  }
}
"""


class GitHubError(ValueError):
    """An authorization, retrieval, or response-validation failure."""


class _Account(BaseModel):
    login: Slug


class _Repository(BaseModel):
    id: int = Field(gt=0)
    full_name: str
    default_branch: str
    description: str | None = None
    fork: bool = False


class _TreeRef(BaseModel):
    sha: Sha


class _CommitBody(BaseModel):
    tree: _TreeRef


class _Commit(BaseModel):
    sha: Sha
    commit: _CommitBody


class _TreeEntry(BaseModel):
    path: str
    mode: str
    type: str
    size: int = 0


class _Tree(BaseModel):
    tree: list[_TreeEntry]
    truncated: bool


class _Contents(BaseModel):
    encoding: str
    content: str


class _Author(BaseModel):
    user: _Account | None = None


class _Attribution(BaseModel):
    oid: Sha
    author: _Author | None = None


class _BlameRange(BaseModel):
    starting_line: int = Field(alias="startingLine", ge=1)
    ending_line: int = Field(alias="endingLine", ge=1)
    commit: _Attribution


class _Blame(BaseModel):
    ranges: list[_BlameRange]


class _CommitObject(BaseModel):
    blame: _Blame


class _BlameRepository(BaseModel):
    object: _CommitObject


class _BlameData(BaseModel):
    repository: _BlameRepository


class RepositoryAnalysis(InputModel):
    repository_id: int
    full_name: str
    url: HttpUrl
    snapshot_commit: Sha
    login: Slug
    description: str | None
    fork: bool
    inspected_paths: tuple[str, ...]
    warnings: tuple[str, ...]
    findings: tuple[SkillFinding, ...]


def _source_uses(text: str) -> list[tuple[str, ast.Call]]:
    tree = ast.parse(text)
    nodes = list(ast.walk(tree))
    rebound = {
        node.id
        for node in nodes
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del))
    }
    rebound.update(node.arg for node in nodes if isinstance(node, ast.arg))
    rebound.update(
        node.name
        for node in nodes
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    )
    top_level = set(tree.body)
    for node in nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in top_level:
            rebound.update(
                alias.asname or alias.name.split(".")[0] for alias in node.names
            )

    bindings = {}
    for node in tree.body:
        if isinstance(node, ast.Import):
            pairs = (
                (alias.asname or alias.name.split(".")[0], alias.name.split(".")[0])
                for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            pairs = (
                (alias.asname or alias.name, node.module.split(".")[0])
                for alias in node.names
            )
        else:
            continue
        for binding, module in pairs:
            if binding in bindings:
                rebound.add(binding)
            bindings[binding] = _PYTHON_MODULES.get(module)

    uses = []
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        while isinstance(target, ast.Attribute):
            target = target.value
        if (
            isinstance(target, ast.Name)
            and target.id not in rebound
            and (key := bindings.get(target.id))
        ):
            uses.append((key, node))
    return uses


def _attributable_uses(path: str, content: str) -> list[tuple[str, int, int]]:
    """Find high-specificity framework usage; GitHub blame still determines attribution."""
    suffix = PurePosixPath(path).suffix.casefold()
    patterns = {}
    if suffix in {".js", ".jsx", ".ts", ".tsx"} and re.search(
        r"""from\s+['"]react['"]""", content
    ):
        patterns["react"] = (
            r"(?:React\.)?(?:useEffect|useState|useReducer|createContext)\s*(?:<[^>]+>)?\("
        )
    if suffix == ".java" and "import org.springframework." in content:
        patterns["spring-boot"] = (
            r"^\s*(?:@RestController|@SpringBootApplication|SpringApplication\.run\()"
        )
    return [
        (skill, number, number)
        for number, line in enumerate(content.splitlines(), 1)
        if not line.lstrip().startswith(("//", "*", "/*"))
        for skill, pattern in patterns.items()
        if re.search(pattern, line)
    ]


def _file_url(url: str, commit: str, path: str, line: int, end: int) -> str:
    fragment = f"L{line}-L{end}" if end != line else f"L{line}"
    return f"{url}/blob/{commit}/{quote(path)}#{fragment}"


class GitHubClient:
    """Use a caller-supplied read token and HTTP session without retaining credentials in storage."""

    def __init__(self, client: httpx.Client, token: str) -> None:
        if not token.strip():
            raise ValueError("A GitHub user access token is required.")
        self._client = client
        self._token = token

    def _request(
        self,
        path: str,
        model: type[BaseModel],
        *,
        payload: dict | None = None,
        params: dict | None = None,
    ):
        try:
            with self._client.stream(
                "POST" if payload is not None else "GET",
                f"https://api.github.com{path}",
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/vnd.github+json",
                },
                follow_redirects=False,
                timeout=httpx.Timeout(10, connect=5),
                params=params,
                json=payload,
            ) as response:
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65_536):
                    data.extend(chunk)
                    if len(data) > _MAX_HTTP_BYTES:
                        raise GitHubError("GitHub response exceeds the size limit.")
                raw = json.loads(data)
        except httpx.HTTPStatusError as exc:
            raise GitHubError(
                f"GitHub returned HTTP {exc.response.status_code}."
            ) from None
        except (httpx.RequestError, ValueError) as exc:
            if isinstance(exc, GitHubError):
                raise
            raise GitHubError(
                f"GitHub retrieval failed ({type(exc).__name__})."
            ) from None

        if payload is not None:
            if not isinstance(raw, dict) or raw.get("errors"):
                raise GitHubError("GitHub did not provide line attribution.")
            raw = raw.get("data")
        try:
            return model.model_validate(raw)
        except ValidationError:
            raise GitHubError("GitHub returned an unexpected response shape.") from None

    def _text(self, endpoint: str, path: str, commit: str) -> str:
        result = self._request(
            f"{endpoint}/contents/{quote(path)}", _Contents, params={"ref": commit}
        )
        if result.encoding != "base64" or len(result.content) > _MAX_FILE_BYTES * 2:
            raise GitHubError("GitHub file encoding or size is unsupported.")
        try:
            data = base64.b64decode("".join(result.content.split()), validate=True)
            if len(data) > _MAX_FILE_BYTES or b"\x00" in data:
                raise GitHubError("GitHub file is binary or exceeds the size limit.")
            return data.decode("utf-8")
        except (UnicodeError, binascii.Error):
            raise GitHubError("GitHub file is not valid UTF-8 text.") from None

    def _blame(self, ref: RepositoryRef, path: str, commit: str) -> list[_BlameRange]:
        result = self._request(
            "/graphql",
            _BlameData,
            payload={
                "query": _BLAME_QUERY,
                "variables": {
                    "owner": ref.owner,
                    "repo": ref.repository,
                    "commit": commit,
                    "path": path,
                },
            },
        )
        return result.repository.object.blame.ranges

    def analyze(self, ref: RepositoryRef) -> RepositoryAnalysis:
        account = self._request("/user", _Account)
        full_name = f"{ref.owner}/{ref.repository}"
        endpoint = f"/repos/{full_name}"
        repo = self._request(endpoint, _Repository)
        if repo.full_name.casefold() != full_name.casefold():
            raise GitHubError("GitHub returned a different repository identity.")
        revision = self._request(
            f"{endpoint}/commits/{quote(repo.default_branch, safe='')}", _Commit
        )
        tree = self._request(
            f"{endpoint}/git/trees/{revision.commit.tree.sha}",
            _Tree,
            params={"recursive": "1"},
        )
        url = f"https://github.com/{repo.full_name}"
        warnings = ["Repository tree is incomplete."] if tree.truncated else []
        context_files = []
        python_files = []
        other_source_files = []

        for entry in sorted(
            tree.tree, key=lambda item: (item.path.count("/"), item.path)
        ):
            path = PurePosixPath(entry.path)
            if (
                entry.type != "blob"
                or entry.mode not in {"100644", "100755"}
                or not 0 < entry.size <= _MAX_FILE_BYTES
                or path.is_absolute()
                or ".." in path.parts
                or any(part.casefold() in _SKIP_DIRS for part in path.parts[:-1])
                or any(ord(character) < 32 for character in entry.path)
            ):
                continue
            if (
                path.name.casefold() in _MANIFESTS
                or path.stem.casefold()
                in {"readme", "architecture", "design", "contributing"}
                or path.suffix.casefold() in {".md", ".rst"}
                and "docs" in path.parts[:-1]
            ):
                context_files.append(entry.path)
            elif path.suffix == ".py":
                python_files.append(entry.path)
            elif path.suffix.casefold() in _OTHER_SOURCE_SUFFIXES:
                other_source_files.append(entry.path)

        context_sample = context_files[:6]
        other_sample = other_source_files[: max(2, 8 - len(python_files))]
        python_sample = python_files[: 8 - len(other_sample)]
        if (
            len(context_files) > len(context_sample)
            or len(python_files) + len(other_source_files) > 8
        ):
            warnings.append("Inspection reached its file sampling limit.")
        findings = {}
        inspected = []
        for path in [*context_sample, *python_sample, *other_sample]:
            try:
                text = self._text(endpoint, path, revision.sha)
            except GitHubError as exc:
                warnings.append(f"{path}: {exc}")
                continue

            inspected.append(path)
            lines = text.splitlines()
            if path not in python_sample:
                for line, content in enumerate(lines, 1):
                    for key in find_skills(content):
                        findings.setdefault(
                            (key, EvidenceKind.UNAVAILABLE),
                            SkillFinding(
                                skill=key,
                                kind=EvidenceKind.UNAVAILABLE,
                                provenance=Provenance(
                                    origin="github_context",
                                    method="github-context-v1",
                                    quote=content[:1000],
                                    path=path,
                                    line=line,
                                    url=_file_url(url, revision.sha, path, line, line),
                                    snapshot_commit=revision.sha,
                                ),
                            ),
                        )
            if path in context_sample:
                continue
            is_python = path in python_sample
            try:
                uses = (
                    [
                        (skill, node.lineno, node.end_lineno or node.lineno)
                        for skill, node in _source_uses(text)
                    ]
                    if is_python
                    else _attributable_uses(path, text)
                )
            except (SyntaxError, ValueError, RecursionError):
                warnings.append(f"{path}: Python source could not be parsed.")
                continue
            if not uses:
                continue
            try:
                ranges = self._blame(ref, path, revision.sha)
            except GitHubError as exc:
                warnings.append(f"{path}: {exc}")
                ranges = []
            owned = [
                region
                for region in ranges
                if region.commit.author
                and region.commit.author.user
                and region.commit.author.user.login.casefold()
                == account.login.casefold()
            ]

            for skill, line, end in uses:
                excerpt = "\n".join(lines[line - 1 : end]).strip()[:1000]
                if not excerpt:
                    continue
                match = next(
                    (
                        region
                        for region in owned
                        if region.starting_line <= line <= end <= region.ending_line
                    ),
                    None,
                )
                kind = EvidenceKind.PROJECT if match else EvidenceKind.UNAVAILABLE
                evidence = Provenance(
                    origin="github_source",
                    method="github-python-ast-blame-v1"
                    if is_python
                    else "github-framework-usage-blame-v1",
                    quote=excerpt,
                    line=line,
                    end_line=end,
                    path=path,
                    snapshot_commit=revision.sha,
                    url=_file_url(url, revision.sha, path, line, end),
                    attributed_commit=match.commit.oid if match else None,
                    attributed_login=account.login if match else None,
                )
                findings.setdefault(
                    (skill, kind),
                    SkillFinding(skill=skill, kind=kind, provenance=evidence),
                )
                if match and is_python:
                    findings.setdefault(
                        ("python", kind),
                        SkillFinding(skill="python", kind=kind, provenance=evidence),
                    )

        return RepositoryAnalysis(
            repository_id=repo.id,
            full_name=repo.full_name,
            url=url,
            snapshot_commit=revision.sha,
            login=account.login,
            fork=repo.fork,
            description=repo.description,
            inspected_paths=tuple(inspected),
            warnings=tuple(warnings),
            findings=tuple(findings.values()),
        )
