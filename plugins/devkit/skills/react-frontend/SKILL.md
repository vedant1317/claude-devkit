---
name: react-frontend
description: Build React frontends to production standard — component architecture, state
  management, data fetching with loading/error/empty states, forms, Tailwind conventions,
  Framer Motion animation, accessibility, and Vite configuration. Use this skill whenever you
  are creating or modifying React components, pages, or hooks; adding a new page or feature to
  a React + Vite app; fetching data from an API in the browser; adding forms or validation;
  writing Tailwind classes; adding animations; or when the user says "build a component",
  "add a page", "the UI flickers", "state is out of sync", "the fetch shows stale data",
  "make this responsive", or "the bundle is too big". Also load it before reviewing any
  frontend PR. Applies to the portfolio (React 19 + Vite + Framer Motion) and the client site
  (React + Vite + Tailwind), and generalizes to any React SPA.
---

# React Frontend Engineering

## Purpose

This skill turns "it renders on my machine" into a frontend a senior architect would ship:
components organized by feature, state kept at the lowest workable level, every fetch handling
loading/error/empty, and an accessibility floor that is never negotiable. Follow it for any
change to a React + Vite codebase.

## The standard

Professionally done means all of the following are true and checkable:

- **Every data fetch renders four states**: loading, error, empty, and success. If you cannot
  point at the JSX for each, the work is not done.
- **No fetch race conditions**: any effect that fetches uses `AbortController` (or a library
  like TanStack Query that handles it). Navigating quickly between pages must never show data
  from the previous page.
- **State lives at the lowest level that works.** Global stores hold only genuinely global
  state (auth session, theme). A form's draft text never lives in context.
- **Components are organized by feature, not by kind.** `src/features/contact/` contains the
  contact form, its hook, and its API call together — not scattered across `components/`,
  `hooks/`, and `api/` folders. Shared primitives (Button, Spinner) live in `src/components/`.
- **No component over ~150 lines** without a reason stated in review. Split by extracting a
  child component or a custom hook, whichever removes more from the parent.
- **Accessibility floor**: interactive elements are `<button>`/`<a>`, never clickable `<div>`s;
  every `<img>` has meaningful `alt` (or `alt=""` if decorative); every form input has a
  `<label>`; the page is operable with Tab + Enter alone; text contrast passes WCAG AA
  (4.5:1 for body text — check with the browser devtools contrast picker).
- **Secrets never reach the client bundle.** Only `VITE_`-prefixed env vars are exposed by
  Vite, and anything with that prefix ships to every visitor. API keys go in the backend
  (see `node-api`).
- **Animations never block interaction.** Framer Motion animates `transform` and `opacity`
  only (GPU-composited); animating `width`, `height`, or `top` causes layout thrash and jank.

## Workflow

Follow these steps for any new component, page, or feature. For an existing codebase, first
run `codebase-onboarding` to learn the local conventions, then apply this workflow to your
change only — do not restructure folders you are not touching (that is `refactoring-and-quality`
territory, done separately).

### 1. Place the code by feature

Decide where the code lives before writing it:

```
src/
├── components/        # shared, dumb primitives: Button, Spinner, ErrorMessage
├── features/
│   └── projects/      # one folder per user-facing feature
│       ├── ProjectsPage.jsx
│       ├── ProjectCard.jsx
│       ├── useProjects.js     # data hook for this feature
│       └── projectsApi.js     # fetch calls for this feature
├── hooks/             # shared hooks used by 2+ features (useFetch, useDebounce)
├── lib/               # non-React utilities (formatDate, apiClient)
└── App.jsx            # routes only
```

Why: the old container/presentational split and kind-based folders (`components/`, `containers/`)
die by a thousand cross-folder imports. Feature folders mean a feature can be understood,
modified, or deleted by looking at one directory.

**Verify:** a new engineer can find everything about "projects" by opening one folder.
**If it fails:** a file is imported by 2+ features — promote it to `components/`, `hooks/`,
or `lib/`; never import from a sibling feature folder.

### 2. Choose state on the ladder — start at the bottom

Work up this ladder and stop at the first rung that works:

1. **`useState` in the component** — default. Form drafts, toggles, local UI state.
2. **Lifted state** — two siblings need it: move it to the closest common parent, pass props.
3. **Context** — many components at different depths need the *same, rarely-changing* value:
   auth session, theme. Context re-renders every consumer on every change, so it is wrong for
   frequently-updating values (keystroke input, cursor position, live data).
4. **External store** (Zustand/Redux) — only when context re-renders become a measured problem
   or state logic is complex enough to need devtools/middleware. Neither house project needs one.

Server data (API responses) is not client state — it belongs in a fetch hook with caching
(step 3), not in context or a store.

**Verify:** for each piece of state, you can say which rung it is on and why the rung below
failed. **If unsure:** go one rung down. Lifting later is a mechanical refactor; unwinding a
premature global store is not.

### 3. Fetch data correctly — all four states, no races

Use this pattern (full annotated version in `references/react-patterns.md`):

```jsx
function useProjects() {
  const [state, setState] = useState({ status: "loading", data: null, error: null });

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading", data: null, error: null });
    fetch(`${import.meta.env.VITE_API_URL}/api/projects`, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => setState({ status: "success", data, error: null }))
      .catch((err) => {
        if (err.name !== "AbortError")   // aborts are expected, not errors
          setState({ status: "error", data: null, error: err });
      });
    return () => controller.abort();     // cancels stale requests on unmount/re-run
  }, []);

  return state;
}
```

And render all four states:

```jsx
const { status, data, error } = useProjects();
if (status === "loading") return <Spinner />;
if (status === "error")   return <ErrorMessage retry={...} />;
if (data.length === 0)    return <p>No projects yet.</p>;
return <ProjectGrid projects={data} />;
```

Why `AbortController`: without it, navigating A→B→A fast can resolve the first request last
and overwrite fresh data with stale data. The cleanup function aborts the in-flight request
whenever the effect re-runs or the component unmounts.

**Verify:** throttle to "Slow 3G" in devtools Network tab, click between pages rapidly —
each page must show only its own data, and the spinner must appear. Kill the API server and
confirm the error state renders with a retry path, not a blank screen or crash.

### 4. Forms: controlled inputs, validate on submit, disable while pending

- Controlled inputs (`value` + `onChange`) for anything you validate or submit.
- Validate on submit first; add per-field validation on blur only where users get it wrong
  often. Validating on every keystroke before first submit is hostile.
- On submit: `event.preventDefault()`, set a `pending` flag, disable the submit button,
  show inline errors next to the fields they belong to, re-enable on settle.
- Every input has a `<label htmlFor>`; errors are text near the field, not only a red border
  (color alone fails accessibility).

**Verify:** double-clicking submit sends exactly one request (check Network tab). Submitting
with the API down shows a readable error and preserves the user's input.

### 5. Tailwind that stays maintainable

- Order classes consistently: layout → spacing → typography → color → state variants.
  `flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 hover:bg-blue-700`.
- Repeated 3+ times → extract a component (`<Button variant="primary">`), not an `@apply` class.
  Components carry behavior and props; `@apply` just hides the classes.
- Put design tokens (brand colors, fonts) in the Tailwind config/theme, then use `bg-brand`,
  not `bg-[#3b82f6]` scattered through JSX. Arbitrary values are for true one-offs.
- Mobile-first: base classes are the mobile layout, `md:`/`lg:` add up. Check every page at
  375px width before calling it done.

### 6. Framer Motion without jank

- Animate `opacity`, `x`, `y`, `scale` — these compile to `transform`/`opacity` and run on the
  compositor. Never animate `width`/`height`/`top`/`margin` (use `layout` prop if size must change).
- Keep durations 0.15–0.4s for UI transitions; longer feels broken.
- Wrap route/list exits in `<AnimatePresence>` — exit animations do nothing without it.
- Respect `prefers-reduced-motion`: use `useReducedMotion()` and drop non-essential motion.

**Verify:** open devtools Performance panel, record the animation — frames stay near 60fps
with no long purple (layout) blocks during the animation.

### 7. Vite specifics

- Client env vars: `VITE_API_URL` in `.env.local` (gitignored), read via
  `import.meta.env.VITE_API_URL`. Set per-environment values in Vercel, not in code
  (see `deployment-cicd`). Never put a secret behind a `VITE_` prefix.
- Dev CORS: proxy API calls in `vite.config.js` so dev fetches same-origin:
  ```js
  server: { proxy: { "/api": { target: "http://localhost:3000", changeOrigin: true } } }
  ```
- Before shipping: `npm run build && npm run preview` and click through the preview build —
  dev mode hides prod-only failures (missing env vars, case-sensitive imports).

### 8. Verify the change end to end

Run the checks in **Definition of done** below, plus `testing-and-validation` for tests and
`code-review-standards` before opening the PR.

## Definition of done

- [ ] `npm run build` succeeds with zero errors and no new warnings.
- [ ] Every fetch on touched pages renders loading, error, and empty states (test by
      throttling network and stopping the API).
- [ ] Rapid navigation between pages never shows another page's data (AbortController in place).
- [ ] Page is fully operable with keyboard only (Tab, Enter, Escape).
- [ ] Every image has `alt`; every input has a `<label>`; no clickable `<div>`s.
- [ ] Layout checked at 375px and 1280px widths.
- [ ] No `VITE_`-prefixed variable contains a secret; grep the built `dist/` for any key
      you are unsure about: `grep -r "sk-" dist/ || echo clean`.
- [ ] No component over ~150 lines added without a stated reason.
- [ ] Console is free of errors and React warnings (keys, act, hydration) on every touched page.

## Failure modes

- **Symptom:** flash of wrong data when navigating quickly. **Cause:** fetch effect without
  abort; the slow old request resolves last. **Fix:** AbortController pattern in step 3.
- **Symptom:** "Cannot read properties of null" on first render. **Cause:** rendering
  `data.map(...)` before the fetch resolves. **Fix:** render by `status`, never assume `data`.
- **Symptom:** whole app re-renders on every keystroke. **Cause:** form draft state stored in
  context or a global store. **Fix:** move it to `useState` in the form (ladder rung 1).
- **Symptom:** `import.meta.env.VITE_API_URL` is `undefined` in production. **Cause:** env var
  set only in `.env.local`, not in the Vercel dashboard; or missing the `VITE_` prefix.
  **Fix:** set it in Vercel project settings and redeploy — Vite inlines env vars at build time,
  so changing them requires a rebuild.
- **Symptom:** API key visible in the browser Sources tab. **Cause:** secret given a `VITE_`
  prefix. **Fix:** move the call behind the Express API (see `node-api`); rotate the leaked key
  (see `security-baseline`).
- **Symptom:** `memo`/`useMemo`/`useCallback` sprinkled everywhere "for performance".
  **Cause:** cargo-cult; they add cost and hide bugs when deps are wrong. **Fix:** only memoize
  after measuring with React DevTools Profiler — see `references/performance.md`.
- **Symptom:** exit animation never plays. **Cause:** no `<AnimatePresence>` around the
  conditional. **Fix:** step 6.
- **Symptom:** works with `npm run dev`, blank page on Vercel. **Cause:** case-sensitive import
  (`./header` vs `./Header.jsx`) — macOS dev is case-insensitive, the build host is not; or a
  missing SPA rewrite. **Fix:** `npm run build` locally to catch imports; rewrites are covered
  in `deployment-cicd`.
- **Symptom:** list re-orders visually or inputs lose focus when data updates. **Cause:**
  `key={index}` on a list that reorders. **Fix:** key by a stable id from the data.

## References

- `references/react-patterns.md` — copy-adapt worked patterns: full custom fetch hook, error
  boundary, protected route (JWT apps), optimistic update. Open when implementing any of these.
- `references/performance.md` — when memoization actually helps, the cargo-cult to avoid,
  code splitting with `React.lazy`, and bundle analysis. Open when the app feels slow or the
  bundle grows past ~250 kB gzipped — and read `performance-optimization` for the general method.

Related skills: `node-api` (the API these frontends call), `deployment-cicd` (Vercel, env vars
per environment), `testing-and-validation` (component tests), `debugging` (systematic diagnosis),
`security-baseline` (XSS, secret handling), `project-bootstrap` (starting a new app from zero).
