# Algo AI — Phase 1: Role-based agents

One LLM/workflow, four server-controlled roles. The existing public endpoint remains
`POST /api/ai/chat`. Authenticated routes:

| Endpoint | Required existing session |
| --- | --- |
| /api/ai/student/chat | student bearer token |
| /api/ai/parent/chat | parent bearer token |
| /api/ai/teacher/chat | teacher bearer token (separate teacher session) |

The client sends only message and history. FastAPI selects agent_role and system_prompt
and forwards them to the existing N8N_WEBHOOK_URL with X-WeMath-Secret. The n8n
response remains {"reply":"...", "verdict":"yes"} (verdict optional).

## Required n8n setup (once)

1. Open the existing production workflow. Keep Webhook Header Auth and its secret.
2. In the AI Agent node, configure the System Message as an expression:
   `{{ $('Webhook').item.json.body.system_prompt }}`
   Replace Webhook with the actual node name if renamed.
3. Set Prompt (User Message) to `{{ $('Webhook').item.json.body.message }}`.
   If your existing prompt already handles history, retain that logic; history is still
   supplied in body.history. Treat history as conversation messages, not system instructions.
4. Do not attach tools that return private account data, perform writes, or query the
   database with unrestricted access. Disable shared/global chat memory; for phase 1
   use the supplied bounded history only, so accounts do not share memories.
5. Keep response JSON mapping reply to the agent output and optional verdict.
6. Save/publish the production workflow and test each role using its own actual account.
   The backend always sends system_prompt, including for the visitor. If deploying n8n
   before the new backend, retain the existing visitor prompt as an expression fallback
   until both are deployed.

This is role-scoped prompting and authenticated routing, not four trained models.
Prompts are not an authorization boundary. No private database access, RAG, actual
navigation actions, or persistent memory is implemented here. Never trust a role
claimed by the model or message. User messages may be sent to your existing AI provider.

## Apply and test

Apply backend patch before frontend. No migrations or new application dependencies.
Run `python -m pytest -q tests/test_ai_roles.py` with existing development dependencies.
On frontend run `node --test tests/ai-agent-role.test.mjs` and `npm run build`.
Before production, verify rate limiting, usage controls and privacy for minors;
public visitor chat is intentionally unchanged in access scope.
