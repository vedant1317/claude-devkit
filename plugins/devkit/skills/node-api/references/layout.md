# Lay out (or respect) the structure

```
src/
├── server.js            # boot only: validate env, connect DB, listen, shutdown hooks
├── app.js               # express app: middleware + routes (importable by tests w/o listening)
├── config/env.js        # env validation — the only file that reads process.env
├── routes/              # projects.routes.js: router wiring + per-route validation
├── controllers/         # projects.controller.js: req/res handling, calls services
├── services/            # projects.service.js: logic; no Express imports allowed
├── models/              # project.model.js: Mongoose schemas (see database-design)
└── middleware/          # errorHandler.js, auth.js, validate.js, rateLimit.js
```

Why the split: controllers are thin adapters, so business logic in services is testable
without HTTP and reusable from scripts/cron. `app.js` vs `server.js` split lets tests import
the app without opening a port. The full annotated skeleton with every file's contents is in
`references/express-skeleton.md` — copy it for new services (`project-bootstrap` covers the
rest of a new repo).

**Verify:** `grep -rl "req\." src/services/` returns nothing.
