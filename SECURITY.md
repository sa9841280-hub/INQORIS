# Security Policy

INQORIS is designed to run experiments automatically. That makes safety part of the
architecture, not an afterthought.

**Status:** research prototype. Runnable code exists (benchmark, CLI, diagnostic
evidence layer, demos). The controls below still apply to all of it.

## Threat model

The system will eventually run generated code and call external models. The main risks:

1. **Destructive actions.** An experiment deletes or changes files outside its workspace, or
   changes system state.
2. **Sandbox escape.** Generated or untrusted code reaches the network, the host filesystem or
   other processes.
3. **Prompt injection.** Text inside a repository or a document tells a model to ignore
   instructions, exfiltrate data or perform an action.
4. **Data leakage.** Secrets, credentials or user data end up in logs, artifacts or commits.
5. **Resource exhaustion.** An experiment consumes unbounded time, tokens or disk.
6. **Supply chain.** A dependency or plugin brings in unwanted code or cost.
7. **Unreliable evidence.** A manipulated or unrepeatable result is presented as verified.

## Required controls

- **Explicit permissions.** Sandboxed code has no network and no host filesystem access unless
  the run explicitly grants it.
- **Human approval.** Any potentially destructive or externally visible action stops and asks a
  human first.
- **Budgets.** Hard limits on time, steps, tokens and disk, enforced by the executor, not by the
  model.
- **Secret hygiene.** No credentials in the repository, in experiment records or in prompts.
  Configuration comes from the environment.
- **Untrusted input is data.** Repository content and documents are treated as data. They never
  grant permissions.
- **Separated evidence.** Analysis reads the evidence store but cannot rewrite it.

## Secrets

Do not commit secrets. If a secret is committed by mistake, treat it as compromised: revoke it
first, then clean the history. Removing the commit alone is not enough.

## Reporting a vulnerability

Once the repository is public, report privately through GitHub's **Report a vulnerability**
feature (Security tab, private advisory). Do not open a public issue for a security problem.

Please include: what you affected, the steps to reproduce, the impact, and your suggested fix.

We aim to acknowledge a report within 7 days and to agree on a disclosure timeline with you.
No bug bounty is offered; this project has no funding.

## Out of scope

- Issues that require an already-compromised machine.
- Reports about model output quality. Those are research results, not vulnerabilities.
