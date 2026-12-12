# Campaign integration

`CampaignService` receives a `CopyGenerator` interface through its constructor.
`application.py` composes and reuses an `OllamaClient` configured through Django
settings. No provider is imported dynamically or instantiated by domain helpers.

The service authorizes the project, acquires one persistent operation lock, retrieves
saved evidence, creates a run, and performs exactly one generator call outside a
database transaction. It validates semantic constraints before assembling and saving
the result. Failed operations persist `FAILED` with no substituted result and raise
a domain error. Unexpected bugs propagate with their original cause.

The client sends `POST /api/chat` with streaming and thinking disabled, the Pydantic
output schema, an explicit context window (`num_ctx` 6144 or 12288 based on input size), a bounded output-token
budget (`num_predict` 900), and instructions to produce English JSON. A context
longer than 22776 characters, two per token of the window left after output, is
refused before the request, so the model never sees a silently truncated prompt. It
checks response size, completion, model identity, JSON structure, and the output
model; output cut at the token limit (`done_reason` `length`) is rejected. Each call
carries its caller's timeout: 60 seconds for campaigns, at most 45 for idea
research. Network, protocol, and schema failures become sanitized `LLM_UNAVAILABLE`
errors with the original diagnostic cause retained.

| Module | Responsibility |
| --- | --- |
| `campaigns/contracts.py` | Typed context and generated result contracts |
| `campaigns/context.py` | Current brief, selected search, shortlist intersection, bound evidence |
| `campaigns/rules.py` | Campaign copy rules: shared terms plus audience claims |
| `campaigns/copy.py` | English text, citation membership, claim and source-copy checks |
| `common/copy.py` | `CopyRules` (one term list for validation and the model instruction), `SourceCaptions` |
| `campaigns/assembly.py` | Deterministic calendar, scripts, assumptions, and greeting |
| `campaigns/services.py` | Authorization, operation lifecycle, generation, and persistence |
| `integrations/ollama.py` | Bounded HTTP transport and structured output validation |

Source captions are untrusted data. The model context carries at most 8 captions per
source, each cut to 240 characters; validation compares hooks with every saved
caption. Counters, handles, rates, schedules, and dates are excluded from
model-generated copy. The prohibited words, stems, and symbols the validator rejects
are listed verbatim in the context rules by `CopyRules.instruction()`, so the model
and the validator share one source. Greeting, calendar, recipient identity, and
storyboards are assembled from validated context in application code.

```bash
docker compose exec -T web python manage.py test backend.core.tests.test_campaign backend.core.tests.test_ollama backend.core.tests.test_copy --noinput
```

Tests use real PostgreSQL evidence and in-memory HTTP responses. They do not contact
a model or paid provider.

Live confirmation: one generation through `CampaignService` against a local Ollama with
`qwen3:4b`, two shortlisted creators and six saved sources completed as `OLLAMA` in
about 18 seconds, with every copy rule passing.
