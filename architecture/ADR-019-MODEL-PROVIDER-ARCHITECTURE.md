# ADR-019: Provider-independent model architecture

## Status

Accepted (Phase 19 architecture, no live provider).

## Decision

- INQORIS orchestration does not depend on a specific model provider.
- Provider integration is behind a ModelProvider interface.
- The default provider is a deterministic mock.
- Groq with openai/gpt-oss-20b is proposed only, disabled by default.
- No API keys, network calls or live execution by default.
- Secret management is abstracted.
- Token accounting and budgets are enforced before spending.
- Structured output validation is mandatory.
- Audit logging records provider usage.