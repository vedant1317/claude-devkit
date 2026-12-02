# Secrets

- Never echo, print, log, or commit a secret (API key, token, password, connection string).
- Never read `.env` files. Reference variable names only; keep `.env.example` current with placeholders.
- When a secret is needed, ask the user to put it in `.env` themselves.
- If a secret appears in chat, say once that it should be rotated, then continue without repeating it.
- Before committing, check the staged diff for keys and credentials.
