# Validate env at boot

`src/config/env.js` — the only place `process.env` is read:

```js
const required = ["PORT", "MONGODB_URI", "JWT_SECRET", "CORS_ORIGIN"];
const missing = required.filter((k) => !process.env[k]);
if (missing.length) {
  console.error(`FATAL: missing env vars: ${missing.join(", ")}`);
  process.exit(1);
}
export const env = {
  port: Number(process.env.PORT),
  mongoUri: process.env.MONGODB_URI,
  jwtSecret: process.env.JWT_SECRET,
  corsOrigin: process.env.CORS_ORIGIN.split(","),
  isProd: process.env.NODE_ENV === "production",
};
```

(With zod already installed, prefer a `z.object(...).parse(process.env)` schema — same idea,
better messages.) **Verify:** unset a required var, start the server, confirm it exits
immediately with the variable named.
