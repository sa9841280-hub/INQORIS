# INQORIS Phase 19 provider architecture

## Interfaces

- ModelProvider.complete(request, config) -> CompletionResponse
- SecretManager.get_secret(name)
- ModelRegistry.register/get/list
- UsageBudget.check/record
- CostEstimator.estimate
- StructuredOutputValidator.parse_json/require_keys
- AuditLogger.log
- ProviderRecovery.run

## Default provider

MockProvider is the only enabled provider by default.

## Proposed live provider

Groq, model openai/gpt-oss-20b, disabled by default.

Pricing used for estimation only:
- Input: 0.10 USD per 1M tokens
- Output: 0.30 USD per 1M tokens

No API key or live call is used.