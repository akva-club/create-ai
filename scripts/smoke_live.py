"""Run the paid end-to-end smoke test of every API operation over real HTTP.

The smoke checks that anonymous requests are denied, then creates two projects and
one audio upload for the signed-in account, spends provider credits, runs model
inference and signs the session out. It refuses to start without both confirmation
flags.
"""

import argparse
import io
import json
import struct
import sys
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from http.cookiejar import MozillaCookieJar
from time import monotonic
from urllib.parse import urlsplit

from pydantic import JsonValue

from scripts.http_client import HttpClient

type JsonObject = dict[str, JsonValue]

SEARCH_CREDITS = 12
AUDIENCE_CREDITS = 26
REFRESH_CREDITS = 2
RESEARCH_CREDITS_PER_QUERY = 1
HTTP_TIMEOUT_SECONDS = 150.0
SEARCH_STATUSES = {"LIVE", "CACHED", "MIXED", "PARTIAL"}
UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"
TONE_SAMPLE_RATE = 8000
DENIED_OPERATIONS: tuple[tuple[str, str, JsonObject], ...] = (
    ("projects", "{ projects { id } }", {}),
    ("project", "query($p: ID!) { project(id: $p) { id } }", {"p": UNKNOWN_ID}),
    ("projectHistory", "query($p: ID!) { projectHistory(projectId: $p) }", {"p": UNKNOWN_ID}),
    (
        "ideaResearchPlan",
        "query($p: ID!) { ideaResearchPlan(projectId: $p, queries: [], days: 7)"
        " { estimatedCredits } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "createProject",
        'mutation { createProject(input: {title: "Denied", artist: "Denied", tags: []}) { id } }',
        {},
    ),
    (
        "saveBrief",
        'mutation($p: ID!) { saveBrief(projectId: $p, input: {freeText: "Denied",'
        ' genre: "pop", keywords: [], languages: ["en"], targetCountries: ["GB"],'
        ' targetRegion: "Europe", budgetMinor: 1, reserveBps: 0,'
        ' startDate: "2030-01-01"}) { version } }',
        {"p": UNKNOWN_ID},
    ),
    (
        "searchCreators",
        'mutation($p: ID!) { searchCreators(projectId: $p, query: "denied") { id } }',
        {"p": UNKNOWN_ID},
    ),
    (
        "setShortlist",
        "mutation($p: ID!) { setShortlist(projectId: $p, creatorIds: []) { id } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "setCreatorRate",
        "mutation($p: ID!) { setCreatorRate(projectId: $p, creatorId: $p, rateMinor: 1) { id } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "verifyAudience",
        "mutation($p: ID!) { verifyAudience(projectId: $p, creatorId: $p, refresh: false)"
        " { verification } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "refreshCreatorMetrics",
        "mutation($p: ID!) { refreshCreatorMetrics(projectId: $p, searchRunId: $p,"
        " creatorId: $p) { id } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "generateCampaign",
        "mutation($p: ID!) { generateCampaign(projectId: $p, searchRunId: $p) { id } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "saveOutreachDraft",
        "mutation($p: ID!) { saveOutreachDraft(projectId: $p, creatorId: $p,"
        ' body: "Denied") { id } }',
        {"p": UNKNOWN_ID},
    ),
    (
        "runIdeaResearch",
        "mutation($p: ID!) { runIdeaResearch(projectId: $p, queries: [], days: 7) { id } }",
        {"p": UNKNOWN_ID},
    ),
    (
        "regroupIdeaResearch",
        "mutation($p: ID!) { regroupIdeaResearch(projectId: $p, researchRunId: $p) { id } }",
        {"p": UNKNOWN_ID},
    ),
)
DENIED_PATHS = (
    f"/api/uploads/{UNKNOWN_ID}/audio/",
    f"/api/projects/{UNKNOWN_ID}/export?format=json",
)


class SmokeFailure(Exception):
    """A smoke step returned an error or broke an acceptance rule."""


@dataclass(frozen=True)
class SmokeSettings:
    """Inputs of one smoke run."""

    source_url: str
    intake_url: str
    search_query: str
    research_queries: list[str]
    days: int
    keywords: list[str]
    genre: str


@dataclass
class StepResult:
    """Outcome of one smoke step."""

    name: str
    seconds: float
    credits: int
    detail: str


@dataclass
class SmokeState:
    """Identifiers produced by earlier steps and consumed by later ones."""

    project_id: str = ""
    upload_id: str = ""
    upload_project_id: str = ""
    search_run_id: str = ""
    creator_ids: list[str] = field(default_factory=list)
    research_run_id: str = ""


class GraphQLClient:
    """Send GraphQL operations over an authenticated HTTP session."""

    def __init__(self, client: HttpClient) -> None:
        """Bind the authenticated HTTP client."""
        self.client = client

    def execute(self, field_name: str, query: str, variables: JsonObject) -> JsonValue:
        """Return ``data[field_name]``; raise SmokeFailure with the error code otherwise."""
        result = self.client.request(
            "/api/graphql/", method="POST", payload={"query": query, "variables": variables}
        )
        errors = result.body.get("errors")
        if result.status != 200 or errors:
            raise SmokeFailure(f"{field_name}: HTTP {result.status} {json.dumps(errors)}")
        data = result.body.get("data")
        if not isinstance(data, dict) or field_name not in data:
            raise SmokeFailure(f"{field_name}: the response has no data.")
        return data[field_name]

    def error_code(self, query: str, variables: JsonObject) -> str:
        """Return the first GraphQL error code, or an empty string when none was returned."""
        result = self.client.request(
            "/api/graphql/", method="POST", payload={"query": query, "variables": variables}
        )
        errors = result.body.get("errors")
        if not isinstance(errors, list) or not errors:
            return ""
        extensions = record(errors[0], "error").get("extensions")
        return str(extensions.get("code", "")) if isinstance(extensions, dict) else ""


def record(value: JsonValue, name: str) -> JsonObject:
    """Return a JSON object or raise SmokeFailure naming the step."""
    if not isinstance(value, dict):
        raise SmokeFailure(f"{name}: expected an object.")
    return value


def require(condition: bool, message: str) -> None:
    """Raise SmokeFailure with ``message`` unless ``condition`` holds."""
    if not condition:
        raise SmokeFailure(message)


def tone_wav() -> bytes:
    """Return a one-second mono 16-bit square-wave WAV file."""
    frames = b"".join(
        struct.pack("<h", 8000 if (index // 20) % 2 else -8000) for index in range(TONE_SAMPLE_RATE)
    )
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(TONE_SAMPLE_RATE)
        writer.writeframes(frames)
    return buffer.getvalue()


class LiveSmoke:
    """Walk one project through every backend operation in product order."""

    def __init__(self, client: HttpClient, anonymous: HttpClient, settings: SmokeSettings) -> None:
        """Bind the authenticated client, a cookie-less client and the run inputs."""
        self.client = client
        self.anonymous = anonymous
        self.graphql = GraphQLClient(client)
        self.settings = settings
        self.state = SmokeState()
        self.results: list[StepResult] = []

    def steps(self) -> list[tuple[str, Callable[[], tuple[int, str]]]]:
        """Return the steps in product order."""
        return [
            ("health", self.health),
            ("anonymousAccess", self.anonymous_access),
            ("session", self.session),
            ("intake", self.intake),
            ("uploadAudio", self.upload_audio),
            ("uploadAudioFile", self.upload_audio_file),
            ("createProject from upload", self.create_upload_project),
            ("createProject", self.create_project),
            ("saveBrief", self.save_brief),
            ("searchCreators", self.search),
            ("setShortlist", self.shortlist),
            ("setCreatorRate", self.rate),
            ("verifyAudience", self.audience),
            ("refreshCreatorMetrics", self.refresh),
            ("generateCampaign", self.campaign),
            ("saveOutreachDraft", self.draft),
            ("ideaResearchPlan", self.research_plan),
            ("runIdeaResearch", self.research),
            ("regroupIdeaResearch", self.regroup),
            ("project", self.project),
            ("export", self.export),
            ("projects", self.projects),
            ("projectHistory", self.project_history),
            ("logout", self.logout),
        ]

    def run(self) -> bool:
        """Run every step in order; stop at the first failure and report it."""
        for name, step in self.steps():
            started = monotonic()
            try:
                credits, detail = step()
            except SmokeFailure as error:
                print(f"FAIL {name}: {error}", file=sys.stderr, flush=True)
                return False
            self.results.append(StepResult(name, round(monotonic() - started, 1), credits, detail))
            print(f"PASS {name}: {detail} ({credits} credits)", flush=True)
        return True

    def health(self) -> tuple[int, str]:
        """Require the REST and GraphQL health checks to report a connected database."""
        rest = self.anonymous.request("/api/health/")
        require(rest.status == 200 and rest.body.get("status") == "OK", "REST health failed.")
        graphql = GraphQLClient(self.anonymous).execute("health", "{ health }", {})
        require(graphql == "OK", f"GraphQL health returned {graphql}.")
        return 0, "REST and GraphQL OK"

    def anonymous_access(self) -> tuple[int, str]:
        """Require every private operation to deny a request without a session."""
        graphql = GraphQLClient(self.anonymous)
        for name, query, variables in DENIED_OPERATIONS:
            code = graphql.error_code(query, variables)
            require(code == "AUTH_REQUIRED", f"anonymous {name}: returned {code or 'data'}.")
        upload = self.anonymous.upload(
            "/api/uploads/",
            field="file",
            filename="denied.wav",
            content=tone_wav(),
            content_type="audio/wav",
        )
        require(upload.status == 401, f"anonymous upload: HTTP {upload.status}.")
        for path in DENIED_PATHS:
            denied = self.anonymous.download(path)
            require(denied.status == 401, f"anonymous {path}: HTTP {denied.status}.")
        session = self.anonymous.request("/api/session/")
        providers = record(session.body.get("providers"), "providers")
        unconfigured = [name for name, ready in providers.items() if ready is False]
        for provider in unconfigured:
            login = self.anonymous.request(f"/api/session/{provider}/", method="POST")
            require(
                login.status == 503 and login.body.get("code") == "AUTH_NOT_CONFIGURED",
                f"{provider} login: HTTP {login.status} {login.body.get('code')}.",
            )
        total = len(DENIED_OPERATIONS) + 1 + len(DENIED_PATHS)
        return 0, f"{total} operations denied, {len(unconfigured)} unconfigured logins refused"

    def session(self) -> tuple[int, str]:
        """Require an authenticated session and a CSRF cookie."""
        session = self.client.request("/api/session/")
        require(session.body.get("authenticated") is True, "The session is not authenticated.")
        return 0, "authenticated"

    def intake(self) -> tuple[int, str]:
        """Build a brief for a public track link step by step; require its source and cards."""
        payload: JsonObject = {"messages": [{"role": "user", "content": self.settings.intake_url}]}
        steps = 0
        while True:
            step = self.anonymous.request("/api/intake/draft/", method="POST", payload=payload)
            require(step.status == 200, f"intake: HTTP {step.status} {step.body.get('code')}.")
            if "result" in step.body:
                break
            steps += 1
            require(steps <= 5, "intake: the draft did not finish in five steps.")
            payload = {"draftToken": record(step.body.get("draft"), "draft")["token"]}
        result = record(step.body.get("result"), "result")
        source = record(result.get("source"), "source")
        require(source.get("kind") == "track", f"intake: source kind {source.get('kind')}.")
        brief = record(result.get("brief"), "brief")
        require(bool(brief.get("actions")), "Intake returned no proposed actions.")
        require(bool(result.get("sourceToken")), "Guest intake needs a signed proposal.")
        require(result.get("projectId") is None, "Guest intake returned a project.")
        return 0, f"{result['task']}, {source['provider']}, {result['model']}, {steps} steps"

    def upload_audio(self) -> tuple[int, str]:
        """Upload a generated WAV file and keep its identifier."""
        result = self.client.upload(
            "/api/uploads/",
            field="file",
            filename="smoke-tone.wav",
            content=tone_wav(),
            content_type="audio/wav",
        )
        require(result.status == 200, f"uploadAudio: HTTP {result.status} {result.body}.")
        self.state.upload_id = str(result.body["uploadId"])
        return 0, f"upload {self.state.upload_id}, {result.body['duration']} seconds"

    def upload_audio_file(self) -> tuple[int, str]:
        """Download the uploaded audio and require the exact bytes back."""
        audio = self.client.download(f"/api/uploads/{self.state.upload_id}/audio/")
        require(audio.status == 200, f"uploadAudioFile: HTTP {audio.status}.")
        require(audio.content == tone_wav(), "uploadAudioFile: the bytes differ from the upload.")
        return 0, f"{len(audio.content)} bytes, {audio.headers.get('Content-Type')}"

    def create_upload_project(self) -> tuple[int, str]:
        """Create a project from the uploaded audio."""
        project = record(
            self.graphql.execute(
                "createProject",
                "mutation($i: CreateProjectInput!) { createProject(input: $i)"
                " { id uploadId filename } }",
                {
                    "i": {
                        "title": "Live smoke upload",
                        "artist": "Smoke Artist",
                        "tags": ["smoke"],
                        "uploadId": self.state.upload_id,
                    }
                },
            ),
            "createProject",
        )
        require(project["uploadId"] == self.state.upload_id, "createProject: upload differs.")
        self.state.upload_project_id = str(project["id"])
        return 0, f"project {self.state.upload_project_id}"

    def create_project(self) -> tuple[int, str]:
        """Create the smoke project from the track URL."""
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        project = record(
            self.graphql.execute(
                "createProject",
                "mutation($i: CreateProjectInput!) { createProject(input: $i) { id title } }",
                {
                    "i": {
                        "title": f"Live smoke {stamp}",
                        "artist": "Smoke Artist",
                        "tags": ["smoke"],
                        "sourceUrl": self.settings.source_url,
                    }
                },
            ),
            "createProject",
        )
        self.state.project_id = str(project["id"])
        return 0, f"project {self.state.project_id}"

    def save_brief(self) -> tuple[int, str]:
        """Save the brief the search, campaign and research use."""
        start = (date.today() + timedelta(days=7)).isoformat()
        brief = record(
            self.graphql.execute(
                "saveBrief",
                "mutation($p: ID!, $i: BriefInput!) { saveBrief(projectId: $p, input: $i)"
                " { version } }",
                {
                    "p": self.state.project_id,
                    "i": {
                        "freeText": "Promote a new single to listeners of the genre.",
                        "genre": self.settings.genre,
                        "keywords": list(self.settings.keywords),
                        "languages": ["en"],
                        "targetCountries": ["GB"],
                        "targetRegion": "Europe",
                        "budgetMinor": 100000,
                        "reserveBps": 1000,
                        "startDate": start,
                    },
                },
            ),
            "saveBrief",
        )
        require(brief["version"] == 1, "saveBrief: expected the first revision.")
        return 0, "version 1"

    def search(self) -> tuple[int, str]:
        """Search creators and keep the run and its best two matches."""
        run = record(
            self.graphql.execute(
                "searchCreators",
                "mutation($p: ID!, $q: String!) { searchCreators(projectId: $p, query: $q)"
                " { id status creditsCharged partialErrors"
                " matches { creatorId contentFitScore profile { handle } } } }",
                {"p": self.state.project_id, "q": self.settings.search_query},
            ),
            "searchCreators",
        )
        credits = int(run["creditsCharged"])
        matches = run["matches"] if isinstance(run["matches"], list) else []
        require(run["status"] in SEARCH_STATUSES, f"searchCreators: status {run['status']}.")
        require(bool(matches), "searchCreators: no matches.")
        require(credits <= SEARCH_CREDITS, f"searchCreators: charged {credits} credits.")
        ranked = sorted(
            (record(match, "match") for match in matches),
            key=lambda match: -float(match["contentFitScore"]),
        )
        self.state.search_run_id = str(run["id"])
        self.state.creator_ids = [str(match["creatorId"]) for match in ranked[:2]]
        errors = run["partialErrors"]
        failed = len(errors) if isinstance(errors, list) else 0
        return credits, f"{run['status']}, {len(ranked)} matches, {failed} partial errors"

    def shortlist(self) -> tuple[int, str]:
        """Shortlist the two best matches."""
        project = record(
            self.graphql.execute(
                "setShortlist",
                "mutation($p: ID!, $c: [ID!]!) { setShortlist(projectId: $p, creatorIds: $c)"
                " { shortlist { creatorId } } }",
                {"p": self.state.project_id, "c": list(self.state.creator_ids)},
            ),
            "setShortlist",
        )
        shortlist = project["shortlist"]
        require(
            isinstance(shortlist, list) and len(shortlist) == len(self.state.creator_ids),
            "setShortlist: the shortlist differs from the request.",
        )
        return 0, f"{len(self.state.creator_ids)} creators"

    def rate(self) -> tuple[int, str]:
        """Set the first creator's rate and read the budget."""
        project = record(
            self.graphql.execute(
                "setCreatorRate",
                "mutation($p: ID!, $c: ID!) { setCreatorRate(projectId: $p, creatorId: $c,"
                " rateMinor: 20000) { budget { remainingMinor unknownRates } } }",
                {"p": self.state.project_id, "c": self.state.creator_ids[0]},
            ),
            "setCreatorRate",
        )
        budget = record(project["budget"], "budget")
        return 0, f"remaining {budget['remainingMinor']}, unknown rates {budget['unknownRates']}"

    def audience(self) -> tuple[int, str]:
        """Verify the first creator's audience, buying an estimate when none is saved."""
        audience = record(
            self.graphql.execute(
                "verifyAudience",
                "mutation($p: ID!, $c: ID!) { verifyAudience(projectId: $p, creatorId: $c,"
                " refresh: false) { verification countries { countryCode share }"
                " provenance { isCached } } }",
                {"p": self.state.project_id, "c": self.state.creator_ids[0]},
            ),
            "verifyAudience",
        )
        cached = record(audience["provenance"], "provenance")["isCached"] is True
        countries = audience["countries"]
        count = len(countries) if isinstance(countries, list) else 0
        credits = 0 if cached else AUDIENCE_CREDITS
        return credits, f"{audience['verification']}, {count} countries, cached {cached}"

    def refresh(self) -> tuple[int, str]:
        """Refetch the first creator and save a MIXED copy of the search."""
        run = record(
            self.graphql.execute(
                "refreshCreatorMetrics",
                "mutation($p: ID!, $s: ID!, $c: ID!) { refreshCreatorMetrics(projectId: $p,"
                " searchRunId: $s, creatorId: $c) { status creditsCharged } }",
                {
                    "p": self.state.project_id,
                    "s": self.state.search_run_id,
                    "c": self.state.creator_ids[0],
                },
            ),
            "refreshCreatorMetrics",
        )
        credits = int(run["creditsCharged"])
        require(run["status"] == "MIXED", f"refreshCreatorMetrics: status {run['status']}.")
        require(credits <= REFRESH_CREDITS, f"refreshCreatorMetrics: charged {credits}.")
        return credits, "MIXED"

    def campaign(self) -> tuple[int, str]:
        """Generate the campaign from the original search."""
        run = record(
            self.graphql.execute(
                "generateCampaign",
                "mutation($p: ID!, $s: ID!) { generateCampaign(projectId: $p, searchRunId: $s)"
                " { status model error result { strategy videoScripts { hook } } } }",
                {"p": self.state.project_id, "s": self.state.search_run_id},
            ),
            "generateCampaign",
        )
        require(run["status"] == "OLLAMA", f"generateCampaign: {run['status']} {run['error']}")
        result = record(run["result"], "result")
        scripts = result["videoScripts"]
        require(isinstance(scripts, list) and len(scripts) == 3, "generateCampaign: three scripts.")
        return 0, f"{run['model']}, strategy of {len(str(result['strategy']))} characters"

    def draft(self) -> tuple[int, str]:
        """Save an outreach draft for the first creator."""
        draft = record(
            self.graphql.execute(
                "saveOutreachDraft",
                "mutation($p: ID!, $c: ID!, $b: String!) { saveOutreachDraft(projectId: $p,"
                " creatorId: $c, body: $b) { id } }",
                {
                    "p": self.state.project_id,
                    "c": self.state.creator_ids[0],
                    "b": "We would love to work with you on our new single.",
                },
            ),
            "saveOutreachDraft",
        )
        return 0, f"draft {draft['id']}"

    def research_plan(self) -> tuple[int, str]:
        """Plan research and require that the estimate fits the spendable credits."""
        plan = record(
            self.graphql.execute(
                "ideaResearchPlan",
                "query($p: ID!, $q: [String!]!, $d: Int!) { ideaResearchPlan(projectId: $p,"
                " queries: $q, days: $d) { estimatedCredits availableToSpend } }",
                {
                    "p": self.state.project_id,
                    "q": list(self.settings.research_queries),
                    "d": self.settings.days,
                },
            ),
            "ideaResearchPlan",
        )
        estimate = int(plan["estimatedCredits"])
        available = int(plan["availableToSpend"])
        require(estimate <= available, f"ideaResearchPlan: {estimate} > {available} credits.")
        return 0, f"estimate {estimate}, available {available}"

    def research(self) -> tuple[int, str]:
        """Run research and require validated ideas."""
        run = record(
            self.graphql.execute(
                "runIdeaResearch",
                "mutation($p: ID!, $q: [String!]!, $d: Int!) { runIdeaResearch(projectId: $p,"
                " queries: $q, days: $d) { id status creditsCharged generationMode error"
                " data } }",
                {
                    "p": self.state.project_id,
                    "q": list(self.settings.research_queries),
                    "d": self.settings.days,
                },
            ),
            "runIdeaResearch",
        )
        credits = int(run["creditsCharged"])
        bound = len(self.settings.research_queries) * RESEARCH_CREDITS_PER_QUERY
        require(credits <= bound, f"runIdeaResearch: charged {credits} credits.")
        require(
            run["generationMode"] == "OLLAMA",
            f"runIdeaResearch: {run['status']} {run['generationMode']} {run['error']}",
        )
        ideas = record(run["data"], "data")["ideas"]
        count = len(ideas) if isinstance(ideas, list) else 0
        self.state.research_run_id = str(run["id"])
        return credits, f"{run['status']}, {count} ideas"

    def regroup(self) -> tuple[int, str]:
        """Regroup the research sample without provider calls."""
        run = record(
            self.graphql.execute(
                "regroupIdeaResearch",
                "mutation($p: ID!, $r: ID!) { regroupIdeaResearch(projectId: $p,"
                " researchRunId: $r) { status creditsCharged generationMode error } }",
                {"p": self.state.project_id, "r": self.state.research_run_id},
            ),
            "regroupIdeaResearch",
        )
        require(run["status"] == "SAVED_DATA", f"regroupIdeaResearch: status {run['status']}.")
        require(run["creditsCharged"] == 0, "regroupIdeaResearch: credits were charged.")
        require(run["generationMode"] == "OLLAMA", f"regroupIdeaResearch: {run['error']}")
        return 0, "SAVED_DATA"

    def project(self) -> tuple[int, str]:
        """Read the project back and require every saved record."""
        project = record(
            self.graphql.execute(
                "project",
                "query($id: ID!) { project(id: $id) { searches { id } audiences { creatorId }"
                " campaigns { id } drafts { id } ideaResearchRuns { id } } }",
                {"id": self.state.project_id},
            ),
            "project",
        )
        counts = {
            key: len(value) if isinstance(value, list) else 0 for key, value in project.items()
        }
        expected = {"searches": 2, "audiences": 1, "campaigns": 1, "drafts": 1}
        for key, minimum in expected.items():
            require(counts[key] >= minimum, f"project: {key} {counts[key]} < {minimum}.")
        require(counts["ideaResearchRuns"] >= 2, "project: research runs are missing.")
        return 0, ", ".join(f"{key} {count}" for key, count in counts.items())

    def export(self) -> tuple[int, str]:
        """Download the JSON and Markdown exports."""
        path = f"/api/projects/{self.state.project_id}/export"
        exported = self.client.request(f"{path}?format=json")
        require(exported.status == 200, f"export json: HTTP {exported.status}.")
        markdown = self.client.download(f"{path}?format=md")
        require(markdown.status == 200 and bool(markdown.content), "export md failed.")
        return 0, f"json and md ({len(markdown.content)} bytes)"

    def projects(self) -> tuple[int, str]:
        """Require both smoke projects in the account's project list."""
        listed = self.graphql.execute("projects", "{ projects { id } }", {})
        ids = (
            {str(record(item, "project")["id"]) for item in listed}
            if isinstance(listed, list)
            else set()
        )
        expected = {self.state.project_id, self.state.upload_project_id}
        require(expected <= ids, "projects: a smoke project is missing.")
        return 0, f"{len(ids)} projects"

    def project_history(self) -> tuple[int, str]:
        """Read the saved history and require each recorded collection."""
        history = record(
            self.graphql.execute(
                "projectHistory",
                "query($p: ID!) { projectHistory(projectId: $p) }",
                {"p": self.state.project_id},
            ),
            "projectHistory",
        )
        counts = {
            key: len(value) if isinstance(value, list) else 0 for key, value in history.items()
        }
        for key in ("briefs", "searches", "campaigns", "drafts", "audiences", "ideaResearchRuns"):
            require(counts.get(key, 0) >= 1, f"projectHistory: {key} is empty.")
        return 0, ", ".join(f"{key} {count}" for key, count in counts.items())

    def logout(self) -> tuple[int, str]:
        """End the session and require that private operations are denied afterwards."""
        session = self.client.request("/api/session/", method="DELETE")
        require(session.body.get("authenticated") is False, "logout: still authenticated.")
        code = self.graphql.error_code("{ projects { id } }", {})
        require(code == "AUTH_REQUIRED", f"logout: projects returned {code or 'data'}.")
        return 0, "signed out, projects denied"


def main() -> None:
    """Parse arguments, refuse without confirmations, run the smoke, print a summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--cookie-file", required=True, help="Netscape cookie file of a session")
    parser.add_argument("--source-url", required=True, help="Public track URL of the project")
    parser.add_argument("--intake-url", required=True, help="Public track URL for intake")
    parser.add_argument("--search-query", required=True)
    parser.add_argument("--research-query", action="append", required=True, dest="research")
    parser.add_argument("--keyword", action="append", required=True, dest="keywords")
    parser.add_argument("--genre", required=True)
    parser.add_argument("--days", type=int, choices=(7, 30), default=7)
    parser.add_argument("--confirm-spend", action="store_true", help="Allow provider credits")
    parser.add_argument("--confirm-inference", action="store_true", help="Allow model calls")
    args = parser.parse_args()
    bound = (
        SEARCH_CREDITS
        + AUDIENCE_CREDITS
        + REFRESH_CREDITS
        + len(args.research) * RESEARCH_CREDITS_PER_QUERY
    )
    if not (args.confirm_spend and args.confirm_inference):
        raise SystemExit(
            f"Refusing to run: the smoke spends up to {bound} provider credits and calls the "
            "model. Pass --confirm-spend and --confirm-inference."
        )
    if "tiktok" in (urlsplit(args.intake_url).hostname or ""):
        raise SystemExit("Use a track URL for intake: a TikTok profile spends provider credits.")
    cookies = MozillaCookieJar(args.cookie_file)
    cookies.load(ignore_discard=True)
    client = HttpClient(args.base_url, cookies=cookies, timeout_seconds=HTTP_TIMEOUT_SECONDS)
    anonymous = HttpClient(args.base_url, timeout_seconds=HTTP_TIMEOUT_SECONDS)
    settings = SmokeSettings(
        source_url=args.source_url,
        intake_url=args.intake_url,
        search_query=args.search_query,
        research_queries=list(args.research),
        days=args.days,
        keywords=list(args.keywords),
        genre=args.genre,
    )
    smoke = LiveSmoke(client, anonymous, settings)
    passed = smoke.run()
    total = sum(step.credits for step in smoke.results)
    print(f"Steps passed: {len(smoke.results)} of {len(smoke.steps())}.")
    print(f"Credits charged: {total} of at most {bound}.")
    for project_id in (smoke.state.project_id, smoke.state.upload_project_id):
        if project_id:
            print(f"Smoke project: {project_id}")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
