# Graceful shutdown + health check

```js
const server = app.listen(env.port);
async function shutdown(signal) {
  console.log(`${signal} received: closing`);
  server.close(async () => {           // stop new conns, finish in-flight
    await mongoose.connection.close();
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 10_000).unref();  // force-exit backstop
}
process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
```

Health check returns fast and cheap: `res.json({ data: { status: "ok", uptime: process.uptime() } })`.
It is the target of Render health checks and the GitHub Actions keepalive ping
(see `deployment-cicd`) — keep it free of DB queries so a slow DB doesn't mark the whole
service dead.

**Verify:** start locally, send a request, `kill -TERM <pid>` mid-flight — the in-flight
request completes, then the process exits 0.
