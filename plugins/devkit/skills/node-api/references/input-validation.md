# Validate every input at the boundary

Use zod (house choice; express-validator is the acceptable alternative — pick one per repo,
never mix). One reusable middleware:

```js
// middleware/validate.js
export const validate = (schema) => (req, res, next) => {
  const result = schema.safeParse({ body: req.body, query: req.query, params: req.params });
  if (!result.success) {
    return res.status(400).json({
      error: {
        code: "VALIDATION_ERROR",
        message: "Invalid request",
        details: result.error.issues.map((i) => ({
          field: i.path.join("."), message: i.message,
        })),
      },
    });
  }
  req.validated = result.data;   // handlers read this, never req.body directly
  next();
};
```

Per-route schema, applied in the route file:

```js
const createContactSchema = z.object({
  body: z.object({
    name: z.string().trim().min(1).max(100),
    email: z.string().email(),
    message: z.string().trim().min(1).max(5000),
  }),
  query: z.object({}).passthrough(),
  params: z.object({}),
});
router.post("/", validate(createContactSchema), contactController.create);
```

Why boundary validation: everything past the middleware can trust its inputs — no defensive
re-checking in services, and no NoSQL injection via `{"$gt": ""}` objects where strings were
expected (zod's `z.string()` rejects objects; see `security-baseline`).

**Verify:** `curl -X POST localhost:3000/api/contact -H 'content-type: application/json' -d '{}'`
returns 400 with a `details` array naming each missing field.
