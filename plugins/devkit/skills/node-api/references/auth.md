# Auth: JWT issue, verify, refresh — and middleware order

- **Issue** on login after `bcrypt.compare`: short-lived access token
  (`jwt.sign({ sub: user.id }, env.jwtSecret, { expiresIn: "15m" })`) plus a long-lived
  refresh token (7d), refresh token stored server-side (DB) so it can be revoked.
- **Verify** middleware reads `Authorization: Bearer <token>`, runs `jwt.verify`, attaches
  `req.user = { id: payload.sub }`, and returns 401 with code `TOKEN_EXPIRED` vs
  `TOKEN_INVALID` — clients need to distinguish "refresh now" from "log in again".
- **Refresh** endpoint: validate the refresh token against the DB, rotate it (delete old,
  issue new pair). Rotation limits the blast radius of a stolen refresh token.
- Passwords: `bcrypt` with cost 10–12, never log them, never return them
  (`select: false` on the schema field — see `database-design`).
- JWT payloads are readable by anyone (base64, not encryption) — put ids and roles in them,
  never secrets or PII.

**Middleware order in `app.js` — this exact order, each line has a reason:**

```js
app.use(helmet());                    // 1. security headers on everything, even errors
app.use(cors({ origin: env.corsOrigin }));   // 2. CORS before routes or preflights fail
app.use(express.json({ limit: "100kb" }));   // 3. body parsing, capped
app.use("/api", apiLimiter);          // 4. rate limit BEFORE auth: don't burn CPU
                                      //    verifying tokens for a flood
app.get("/api/health", healthCheck);  // 5. health check: no auth, no rate limit above it
app.use("/api/auth", authRoutes);     // 6. public routes
app.use("/api/projects", requireAuth, projectRoutes); // 7. protected routes
app.use(notFound);                    // 8. 404 for unmatched routes
app.use(errorHandler);                // 9. LAST — catches everything above
```

**Verify:** protected route without token → 401; with expired token → 401 `TOKEN_EXPIRED`;
with valid token → 200. `errorHandler` moved above the routes silently swallows nothing —
test by re-running the step 4 verification.
