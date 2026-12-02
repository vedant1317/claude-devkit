# Worked React Patterns

Copy these, adapt names, keep the structure. Each pattern notes what breaks if you skip a part.
All examples assume React 19 + Vite (house stack) but work on React 18+.

## 1. Custom fetch hook (reusable, abortable, refetchable)

The one-off hook in SKILL.md step 3 is fine for a single use. When 2+ features fetch, promote
to this shared hook in `src/hooks/useFetch.js`:

```jsx
import { useState, useEffect, useCallback } from "react";

const API = import.meta.env.VITE_API_URL ?? ""; // "" => same-origin (dev proxy)

export function useFetch(path) {
  const [state, setState] = useState({ status: "loading", data: null, error: null });
  const [nonce, setNonce] = useState(0);            // bump to refetch
  const refetch = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading", data: null, error: null });

    fetch(`${API}${path}`, { signal: controller.signal })
      .then(async (res) => {
        if (!res.ok) {
          // Try to surface the API's error message (see node-api response envelope)
          const body = await res.json().catch(() => null);
          throw new Error(body?.error?.message ?? `HTTP ${res.status}`);
        }
        return res.json();
      })
      .then((body) => setState({ status: "success", data: body.data ?? body, error: null }))
      .catch((err) => {
        if (err.name === "AbortError") return; // expected on unmount/re-run — not an error
        setState({ status: "error", data: null, error: err });
      });

    return () => controller.abort();
  }, [path, nonce]);

  return { ...state, refetch };
}
```

Usage:

```jsx
function ProjectsPage() {
  const { status, data, error, refetch } = useFetch("/api/projects");
  if (status === "loading") return <Spinner />;
  if (status === "error")
    return <ErrorMessage message={error.message} onRetry={refetch} />;
  if (data.length === 0) return <p className="text-gray-500">No projects yet.</p>;
  return <ProjectGrid projects={data} />;
}
```

What breaks if you skip parts:
- No `controller.abort()` cleanup → race conditions and "setState on unmounted component".
- No `res.ok` check → `fetch` resolves on 404/500; you render an error body as data.
- Treating `AbortError` as an error → error flash on every navigation.
- `path` missing from deps → hook never refetches when the path prop changes.

If the app grows past ~5 fetching features or needs caching/deduplication, switch to
TanStack Query rather than growing this hook — it solves the same problems plus caching,
and the migration is mechanical.

## 2. Error boundary (stop one crash from blanking the app)

React unmounts the whole tree on an uncaught render error. One boundary near the top plus one
around each risky feature keeps the rest of the page alive. Class component is required —
there is no hook equivalent for `componentDidCatch` (still true as of React 19).

`src/components/ErrorBoundary.jsx`:

```jsx
import { Component } from "react";

export class ErrorBoundary extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error, info) {
    console.error("ErrorBoundary caught:", error, info.componentStack);
    // Send to your error tracker here if you have one (see observability-and-incidents)
  }
  render() {
    if (this.state.error) {
      return this.props.fallback ?? (
        <div role="alert" className="p-4 text-red-700">
          <p>Something went wrong rendering this section.</p>
          <button className="underline" onClick={() => this.setState({ error: null })}>
            Try again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
```

Placement:

```jsx
<ErrorBoundary>                 {/* app-level: last resort */}
  <Layout>
    <ErrorBoundary>             {/* feature-level: LetterboxdWidget crashing */}
      <LetterboxdWidget />      {/* must not take down the whole portfolio  */}
    </ErrorBoundary>
  </Layout>
</ErrorBoundary>
```

Note: boundaries catch **render** errors only. Fetch failures are not render errors — handle
those with the error state in pattern 1. An event-handler `throw` is also not caught; use
try/catch in the handler.

## 3. Protected route (JWT apps — the client site)

The client only *hides* UI; the API must enforce auth on every request (see `node-api`).
A user editing localStorage can always see the client-side page shell — that is acceptable
because the API returns 401 for the data. Storing the JWT in localStorage means any XSS can
steal it — an accepted tradeoff for SPA + separate-API setups, but record the decision and
keep token expiry short, per `security-baseline` §3.

`src/features/auth/AuthContext.jsx`:

```jsx
import { createContext, useContext, useState } from "react";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem("token"));
  const login  = (t) => { localStorage.setItem("token", t); setToken(t); };
  const logout = ()  => { localStorage.removeItem("token"); setToken(null); };
  return (
    <AuthContext.Provider value={{ token, isAuthed: !!token, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}
export const useAuth = () => useContext(AuthContext);
```

`src/features/auth/RequireAuth.jsx` (React Router v6+):

```jsx
import { Navigate, useLocation, Outlet } from "react-router-dom";
import { useAuth } from "./AuthContext";

export function RequireAuth() {
  const { isAuthed } = useAuth();
  const location = useLocation();
  if (!isAuthed)
    return <Navigate to="/login" state={{ from: location }} replace />;
  return <Outlet />;
}
```

Routes:

```jsx
<Route element={<RequireAuth />}>
  <Route path="/dashboard" element={<Dashboard />} />
  <Route path="/settings"  element={<Settings />} />
</Route>
```

After login, redirect back: `navigate(location.state?.from?.pathname ?? "/dashboard")`.

Attach the token to requests in one place (a wrapper around fetch in `src/lib/apiClient.js`),
and on any 401 response call `logout()` and redirect to `/login` — expired tokens otherwise
strand the user on a page full of failed requests.

## 4. Optimistic update (instant UI, safe rollback)

Use for low-stakes, high-frequency actions (like/toggle/reorder). Do NOT use for payments,
deletes without undo, or anything the user would be upset to see silently reverted.

```jsx
function LikeButton({ project }) {
  const [liked, setLiked] = useState(project.liked);
  const [pending, setPending] = useState(false);

  async function toggle() {
    const previous = liked;
    setLiked(!previous);            // 1. update UI immediately
    setPending(true);
    try {
      const res = await fetch(`/api/projects/${project.id}/like`, {
        method: previous ? "DELETE" : "POST",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
    } catch {
      setLiked(previous);           // 2. roll back on failure
      // 3. tell the user — silent rollback looks like a glitch
      toast("Couldn't save your like. Try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <button onClick={toggle} disabled={pending} aria-pressed={liked}>
      {liked ? "♥" : "♡"}
    </button>
  );
}
```

The three non-negotiable parts: capture `previous` before mutating, roll back in `catch`,
and surface the failure to the user. `disabled={pending}` prevents double-fire races; if you
need rapid repeated toggling instead, track a request counter and only apply the last result.
