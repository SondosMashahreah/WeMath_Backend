# Algo AI — Phase 2: Context Awareness

Apply after Phase 1. Deploy backend first, then frontend. No new environment
variables or database migrations are required.

React sends only the current pathname in optional context_path (no query or
fragment). It is an untrusted selection, not proof of what is on screen.
FastAPI authenticates roles, resolves curriculum IDs from PostgreSQL,
checks book/unit/lesson relationships and the student's grade/track,
and verifies the selected child belongs to the signed-in parent.
For teachers, the curriculum grade is the selected grade, not a personal grade.
Only the page category and minimum curriculum metadata (grade, period, titles,
activity type) enter system_prompt. User IDs, full URLs, names, phone numbers,
identity numbers, grades/results and document contents are not included.
The model cannot fetch private data or perform actions through this patch.
Parent chat state resets when changing selected child.

## n8n

Reuse existing Webhook, AI Agent, provider and Respond to Webhook.
The context is appended to the same server-generated system_prompt, so the
Phase 1 System Message expression remains valid:

    {{ $json.body.system_prompt }}

If existing shared platform knowledge is appended in the n8n expression, keep it.
Keep the existing User Message history expression.
Do not add a database tool or unrestricted HTTP Request tool.
No user identity or credentials should be made available to the LLM.
If the n8n workflow stores execution logs, configure retention and access;
questions can still contain personal details typed directly by users.

## Verification

    python -m pytest -q tests/test_ai_roles.py tests/test_ai_context.py

Frontend:

    node --test tests/ai-agent-role.test.mjs tests/ai-agent-context.test.mjs

The context contains lesson titles, not full textbook passages. RAG, grades
and performance analysis, tool calling, real navigation and adaptive learning
are later phases. Only URL-addressable selections can be resolved in this phase.
