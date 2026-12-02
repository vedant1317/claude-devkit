---
paths:
  - "**/*.{js,jsx,ts,tsx}"
---
# Frontend stack

- Frontends are React + Vite + Tailwind + Framer Motion, tested with Vitest.
- In split repos use `npm --prefix frontend ...` or `npm --prefix backend ...`; do not `cd`.
- Run `npm --prefix frontend run build` and Vitest before calling work done.
- Deploys: frontend to Vercel, API to Render. Do not hardcode API URLs; use env vars.
