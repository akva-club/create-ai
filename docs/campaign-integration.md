# Campaign integration

`CampaignService` receives a `CopyGenerator` interface through its constructor.
`application.py` composes and reuses an `OllamaClient` configured through Django
settings. No provider is imported dynamically or instantiated by domain helpers.

The service authorizes the project, acquires one persistent operation lock, retrieves
saved evidence, creates a run, and performs exactly one generator call outside a
database transaction. It validates semantic constraints before assembling and saving
the result. Failed operations persist `FAILED` with no substituted result and raise
a domain error. Unexpected bugs propagate with their original cause.

The client sends `POST /api/chat` with streaming and thinking disabled, the Pydantic output
schema, a bounded output-token budget, and instructions to produce English JSON.
It checks response size, completion, model identity, JSON structure, and the output
model. Network, protocol, and schema failures become sanitized `LLM_UNAVAILABLE`
errors with the original diagnostic cause retained.

| Module | Responsibility |
| --- | --- |
| `campaigns/contracts.py` | Typed context and generated result contracts |
| `campaigns/context.py` | Current brief, selected search, shortlist intersection, bound evidence |
| `campaigns/copy.py` | English text, citation membership, claim and source-copy checks |
| `campaigns/assembly.py` | Deterministic calendar, scripts, assumptions, and greeting |
| `campaigns/services.py` | Authorization, operation lifecycle, generation, and persistence |
| `integrations/ollama.py` | Bounded HTTP transport and structured output validation |

Source captions are untrusted data. Counters, handles, rates, schedules, and dates
are excluded from model-generated copy. Greeting, calendar, recipient identity, and
storyboards are assembled from validated context in application code.

```bash
docker compose exec -T web python manage.py test backend.core.tests.test_campaign backend.core.tests.test_ollama --noinput
```

Tests use real PostgreSQL evidence and in-memory HTTP responses. They do not contact
a model or paid provider.
