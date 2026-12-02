# Annotated Express Starter

Complete minimal-but-professional skeleton. Copy files verbatim into a new service, then
delete what you don't need (e.g. auth files for a public read-only API). Node 20+, ESM
(`"type": "module"` in package.json). Sections:

1. package.json  2. server.js  3. config/env.js  4. app.js  5. errors + middleware
6. one full feature slice (routes → controller → service → model)  7. proxy/cache slice
8. smoke test

## 1. package.json (deps that matter)

```json
{
  "type": "module",
  "scripts": {
    "dev": "node --watch src/server.js",
    "start": "node src/server.js",
    "test": "node --test"
  },
  "dependencies": {
    "express": "^4.19.0", "mongoose": "^8.0.0", "zod": "^3.23.0",
    "jsonwebtoken": "^9.0.0", "bcrypt": "^5.1.0", "cors": "^2.8.5",
    "helmet": "^7.1.0", "express-rate-limit": "^7.2.0", "dotenv": "^16.4.0"
  }
}
```

Versions are the 2025/2026 baselines — take current minors, but re-read release notes before
a major bump (Express 5 changes async error handling; the asyncHandler below stays safe).

## 2. src/server.js — boot only

```js
import "dotenv/config";                    // load .env BEFORE anything reads env
import mongoose from "mongoose";
import { env } from "./config/env.js";     // exits here if env invalid
import { app } from "./app.js";

await mongoose.connect(env.mongoUri, { serverSelectionTimeoutMS: 5000 });
console.log("Mongo connected");

const server = app.listen(env.port, () => console.log(`Listening on :${env.port}`));

async function shutdown(signal) {
  console.log(`${signal}: shutting down`);
  server.close(async () => {
    await mongoose.connection.close();
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 10_000).unref();  // backstop if close hangs
}
process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
```

Why separate from app.js: tests import `app` and drive it with supertest — no port, no DB
race, no dotenv surprises.

## 3. src/config/env.js — fail fast, typed access

```js
import { z } from "zod";

const schema = z.object({
  NODE_ENV: z.enum(["development", "test", "production"]).default("development"),
  PORT: z.coerce.number().default(3000),
  MONGODB_URI: z.string().min(1, "MONGODB_URI is required"),
  JWT_SECRET: z.string().min(32, "JWT_SECRET must be >= 32 chars"),
  JWT_REFRESH_SECRET: z.string().min(32),
  CORS_ORIGIN: z.string().min(1),          // comma-separated origins
});

const parsed = schema.safeParse(process.env);
if (!parsed.success) {
  console.error("FATAL: invalid environment:");
  for (const i of parsed.error.issues) console.error(`  ${i.path.join(".")}: ${i.message}`);
  process.exit(1);
}
export const env = {
  ...parsed.data,
  isProd: parsed.data.NODE_ENV === "production",
  corsOrigins: parsed.data.CORS_ORIGIN.split(",").map((s) => s.trim()),
};
```

Ship a `.env.example` with every key (values blanked) and gitignore `.env` — see `git-workflow`.

## 4. src/app.js — middleware order is the contract

```js
import express from "express";
import helmet from "helmet";
import cors from "cors";
import rateLimit from "express-rate-limit";
import { env } from "./config/env.js";
import { authRoutes } from "./routes/auth.routes.js";
import { projectRoutes } from "./routes/projects.routes.js";
import { requireAuth } from "./middleware/auth.js";
import { notFound, errorHandler } from "./middleware/errorHandler.js";

export const app = express();
app.set("trust proxy", 1);                    // Render/Vercel sit behind a proxy;
                                              // needed for correct client IPs (rate limit)
app.use(helmet());
app.use(cors({ origin: env.corsOrigins }));
app.use(express.json({ limit: "100kb" }));    // cap bodies; nobody's contact form is 1 MB

const apiLimiter  = rateLimit({ windowMs: 15 * 60_000, max: 100, standardHeaders: true });
const authLimiter = rateLimit({ windowMs: 15 * 60_000, max: 5,   standardHeaders: true });

app.get("/api/health", (req, res) =>
  res.json({ data: { status: "ok", uptime: process.uptime() } }));  // no auth, no DB, no limiter

app.use("/api", apiLimiter);
app.use("/api/auth", authLimiter, authRoutes);          // public + strict limit
app.use("/api/projects", requireAuth, projectRoutes);   // protected
app.use(notFound);
app.use(errorHandler);                                  // LAST, always
```

## 5. Errors and middleware

```js
// src/lib/AppError.js — operational errors carry status + machine-readable code
export class AppError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// src/middleware/asyncHandler.js
export const asyncHandler = (fn) => (req, res, next) =>
  Promise.resolve(fn(req, res, next)).catch(next);

// src/middleware/errorHandler.js
import { env } from "../config/env.js";
import { AppError } from "../lib/AppError.js";

export const notFound = (req, res) =>
  res.status(404).json({ error: { code: "NOT_FOUND", message: `No route ${req.method} ${req.path}` } });

export function errorHandler(err, req, res, next) {
  if (err.name === "CastError")                 // malformed Mongo ObjectId in a param
    err = new AppError(400, "INVALID_ID", "Invalid id format");
  if (err.code === 11000)                       // Mongo duplicate key
    err = new AppError(409, "DUPLICATE", "Resource already exists");
  const status = err.status ?? 500;
  if (status >= 500) console.error(err);        // stack to logs only
  res.status(status).json({
    error: {
      code: err.code ?? "INTERNAL_ERROR",
      message: status >= 500 && env.isProd ? "Something went wrong" : err.message,
    },
  });
}

// src/middleware/auth.js
import jwt from "jsonwebtoken";
import { env } from "../config/env.js";
import { AppError } from "../lib/AppError.js";

export function requireAuth(req, res, next) {
  const token = req.headers.authorization?.replace(/^Bearer /, "");
  if (!token) return next(new AppError(401, "NO_TOKEN", "Authentication required"));
  try {
    const payload = jwt.verify(token, env.JWT_SECRET);
    req.user = { id: payload.sub, role: payload.role };
    next();
  } catch (err) {
    next(new AppError(401,
      err.name === "TokenExpiredError" ? "TOKEN_EXPIRED" : "TOKEN_INVALID",
      "Invalid or expired token"));
  }
}
```

`validate.js` is in SKILL.md step 3 — same file, unchanged.

## 6. Feature slice: projects

```js
// src/routes/projects.routes.js — wiring + validation only
import { Router } from "express";
import { z } from "zod";
import { validate } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import * as ctrl from "../controllers/projects.controller.js";

const createSchema = z.object({
  body: z.object({ title: z.string().trim().min(1).max(200), url: z.string().url().optional() }),
  query: z.object({}).passthrough(),
  params: z.object({}),
});
export const projectRoutes = Router();
projectRoutes.get("/", asyncHandler(ctrl.list));
projectRoutes.post("/", validate(createSchema), asyncHandler(ctrl.create));

// src/controllers/projects.controller.js — HTTP in, HTTP out, nothing else
import * as projectService from "../services/projects.service.js";
export async function list(req, res) {
  res.json({ data: await projectService.listProjects(req.user.id) });
}
export async function create(req, res) {
  const project = await projectService.createProject(req.user.id, req.validated.body);
  res.status(201).json({ data: project });
}

// src/services/projects.service.js — logic; no req/res, throws AppError
import { Project } from "../models/project.model.js";
import { AppError } from "../lib/AppError.js";
export const listProjects = (ownerId) =>
  Project.find({ owner: ownerId }).sort({ createdAt: -1 }).lean();
export async function createProject(ownerId, input) {
  const count = await Project.countDocuments({ owner: ownerId });
  if (count >= 100) throw new AppError(409, "LIMIT_REACHED", "Max 100 projects");
  return Project.create({ ...input, owner: ownerId });
}
```

Model files belong to `database-design` — see its Mongoose section for schema standards.

## 7. Proxy/cache slice (portfolio pattern: GitHub/LeetCode/Letterboxd)

```js
// src/services/upstreamCache.js — in-memory TTL cache with stale fallback
const cache = new Map();  // key -> { data, fetchedAt }
const TTL_MS = 60 * 60_000;   // 1h house default

export async function cached(key, fetcher) {
  const hit = cache.get(key);
  const fresh = hit && Date.now() - hit.fetchedAt < TTL_MS;
  if (fresh) return { data: hit.data, stale: false };
  try {
    const data = await fetcher();
    cache.set(key, { data, fetchedAt: Date.now() });
    return { data, stale: false };
  } catch (err) {
    if (hit) {                       // upstream down: serve stale rather than error
      console.warn(`Upstream ${key} failed; serving stale`, err.message);
      return { data: hit.data, stale: true };
    }
    throw err;                       // no cache to fall back on — surface the error
  }
}

// src/services/github.service.js
import { cached } from "./upstreamCache.js";
export const getRepos = (user) =>
  cached(`github:${user}`, async () => {
    const res = await fetch(`https://api.github.com/users/${user}/repos?sort=updated`, {
      headers: { "User-Agent": "portfolio-api" },   // GitHub rejects UA-less requests
      signal: AbortSignal.timeout(8000),            // never wait forever on upstream
    });
    if (!res.ok) throw new Error(`GitHub ${res.status}`);
    return res.json();
  });
```

Notes: in-memory cache resets on every deploy/restart (fine for 1h TTL on a portfolio); on
Render free tier the instance sleeps and the cache dies with it — the keepalive in
`deployment-cicd` mitigates both. Upstream API keys live in env, are attached here
server-side, and never appear in any response body.

## 8. Smoke test (node:test + supertest)

```js
// test/health.test.js — proves app.js imports and the envelope holds
import test from "node:test";
import assert from "node:assert/strict";
import request from "supertest";
import { app } from "../src/app.js";

test("GET /api/health returns ok envelope", async () => {
  const res = await request(app).get("/api/health");
  assert.equal(res.status, 200);
  assert.equal(res.body.data.status, "ok");
});

test("unknown route returns 404 envelope", async () => {
  const res = await request(app).get("/api/nope");
  assert.equal(res.status, 404);
  assert.equal(res.body.error.code, "NOT_FOUND");
});
```

Run with env vars set for test (`NODE_ENV=test MONGODB_URI=... npm test`). Grow the suite per
`testing-and-validation`.
