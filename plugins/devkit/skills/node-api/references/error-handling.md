# Handle errors once

Three pieces (full code in `references/express-skeleton.md`):

1. **`AppError`** — operational errors carry a status and code:
   `throw new AppError(404, "NOT_FOUND", "Project not found")`.
2. **Async wrapper** — Express 4 does not catch rejected promises (Express 5 does, but the
   wrapper is harmless there and the house repos may be on either as of 2026 — check
   `package.json`):
   ```js
   export const asyncHandler = (fn) => (req, res, next) =>
     Promise.resolve(fn(req, res, next)).catch(next);
   ```
   Every async controller is wrapped: `router.get("/", asyncHandler(ctrl.list))`.
3. **Central error middleware** — registered LAST, after all routes:
   ```js
   export function errorHandler(err, req, res, next) {
     const status = err.status ?? 500;
     if (status >= 500) console.error(err);          // full stack to server logs only
     res.status(status).json({
       error: {
         code: err.code ?? "INTERNAL_ERROR",
         message: status >= 500 && env.isProd
           ? "Something went wrong"                   // never leak internals in prod
           : err.message,
       },
     });
   }
   ```

**Verify:** add a temporary route that throws inside an async function; with
`NODE_ENV=production` the response is the generic envelope with no stack, and the stack IS in
the server log. Remove the route after.
