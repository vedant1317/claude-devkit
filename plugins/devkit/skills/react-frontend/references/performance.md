# React Performance: Measure First, Then Fix

Read `performance-optimization` for the general method (measure → hypothesize → fix → re-measure).
This file is the React-specific application. The single rule that prevents most wasted work:
**never add a memoization or a split without a profiler measurement showing the problem.**

## 1. How to measure (before touching anything)

- **React DevTools Profiler** (browser extension → Profiler tab): record the slow interaction,
  look at the flamegraph. Wide bars = expensive renders; many repeated bars = render storms.
  A component rendering in under ~1ms hundreds of times is usually fine; one rendering 50ms
  once per keystroke is the target.
- **Chrome Performance panel**: for jank (dropped frames), record and look for long tasks
  (>50ms, red-flagged) and forced layout (purple). This catches non-React causes too.
- Always profile the **production build** (`npm run build && npm run preview`) for final
  numbers — dev mode is 2–5x slower and includes StrictMode double-renders.

## 2. memo / useMemo / useCallback — when they help

React re-renders a component when its parent re-renders. That is usually cheap. These tools
skip work, but each adds a comparison cost, a stale-closure hazard, and reading friction.

**They help when (all three):**
1. The profiler shows a component re-rendering often, AND
2. its render is expensive (long bar) or it is a large subtree, AND
3. its props are actually unchanged between those renders.

**The tools:**
- `memo(Component)` — skips re-render if props are shallow-equal. Useless if any prop is a
  new object/array/function each render — which is why `memo` usually arrives together with…
- `useCallback(fn, deps)` — stable function identity, so a memoized child's `onClick` prop
  doesn't change every render. Pointless if the child is not memoized and the function isn't
  an effect dependency.
- `useMemo(() => compute(x), [x])` — caches an expensive computation (sorting/filtering
  thousands of rows, building chart data). For a `.map` over 20 items it costs more in
  reading time than it saves in CPU.

**The cargo-cult (what juniors and small models actually do):** wrapping every function in
`useCallback` and every component in `memo` "to be safe". Harm: it isn't free (every render
still evaluates deps and compares), wrong dep arrays cause stale-value bugs that are much
worse than a slow render, and it buries the two memoizations that matter under fifty that
don't. If you cannot name the profiler measurement that justified it, remove it.

**Fix the structure first** — these beat memoization and need no deps arrays:
- Push state down: if only the search box needs the query string, keep `useState` in the
  search box; don't put it in the page component and re-render everything per keystroke.
- Lift content up: `<Layout>{children}</Layout>` — when `Layout`'s own state changes,
  React skips `children` because the element reference is unchanged. No `memo` required.

React Compiler (stable in the React 19 era) auto-memoizes and makes most manual memoization
redundant — if the project has it enabled (check `vite.config`/babel config for
`babel-plugin-react-compiler`), write plain code and let it work.

## 3. Code splitting

Vite splits per dynamic `import()`. Split at **route boundaries** — users shouldn't download
the dashboard to view the landing page:

```jsx
import { lazy, Suspense } from "react";
const Dashboard = lazy(() => import("./features/dashboard/DashboardPage.jsx"));

<Suspense fallback={<Spinner />}>
  <Routes>
    <Route path="/" element={<Home />} />          {/* eager: first paint */}
    <Route path="/dashboard" element={<Dashboard />} />
  </Routes>
</Suspense>
```

Also split any single heavy dependency used on one page (chart library, markdown renderer,
syntax highlighter). Do NOT split tiny components — each chunk is an extra round trip, and
ten 3 kB chunks are slower than one 30 kB chunk.

Deploy note: after a redeploy, old chunk files are gone; users with the old HTML get a failed
dynamic import ("Failed to fetch dynamically imported module" in error logs). Catch it and
reload once:

```jsx
const Dashboard = lazy(() =>
  import("./features/dashboard/DashboardPage.jsx").catch(() => {
    window.location.reload();
    return { default: () => null };
  })
);
```

## 4. Bundle analysis

Budget for these SPAs: initial JS ≤ ~250 kB gzipped. When `npm run build`'s size summary
crosses that, find out why:

```bash
npm i -D rollup-plugin-visualizer
```

```js
// vite.config.js
import { visualizer } from "rollup-plugin-visualizer";
export default defineConfig({
  plugins: [react(), visualizer({ open: true, gzipSize: true })],
});
```

`npm run build` opens a treemap. Hunt in this order:
1. **A whole library for one function** — moment (use `Intl.DateTimeFormat` or date-fns/v3
   per-function imports), lodash (`import debounce from "lodash/debounce"`, never
   `import _ from "lodash"`).
2. **Duplicate libraries** — two date libraries, or two versions of one (`npm ls <pkg>` to
   see why; dedupe or align versions).
3. **A heavy page in the main chunk** — split it (section 3).
4. **Unsplittable heavyweights** (framer-motion is ~30–40 kB gzipped as of 2025 — accepted
   house cost; a 200 kB chart lib for one sparkline is not — inline an SVG instead).

Re-run the build after each change and compare gzip numbers — keep the before/after in the PR
description (see `code-review-standards`).

## 5. Non-JS wins (often bigger than all of the above)

- Images: serve WebP/AVIF, set explicit `width`/`height` (prevents layout shift), add
  `loading="lazy"` to below-the-fold images. A 2 MB hero PNG outweighs every memo you'll ever write.
- Fonts: `font-display: swap`, preload the one weight you use, subset if possible.
- Verify with Lighthouse (devtools → Lighthouse, mobile preset) on the production preview;
  keep Performance ≥ 90 for the portfolio and record the score in the PR when you change it.
