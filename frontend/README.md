# Industry Readiness: frontend

SvelteKit 2 + Svelte 5 (runes), TypeScript, plain CSS tokens (design system: flat, Fira Sans/Code), Chart.js, Lucide icons.

## Run
```bash
npm install
cp .env.example .env      # set BACKEND_URL
npm run dev               # http://localhost:5173
npm run check             # svelte-check
npm run build && ORIGIN=https://your.host node build
npm run types:gen         # with the backend running: writes src/lib/api-types.ts from /openapi.json
```

## How it fits together
- **Same-origin proxy** `src/routes/api/v1/[...path]`: the browser only talks to this app; no CORS, SSE streams
  through unbuffered, Stop (abort) cancels the upstream call. `auth/*` (except `register`) is blocked here.
- **Auth** `src/routes/session/{login,refresh,logout}`: the refresh token is stored only in an httpOnly,
  SameSite=Strict cookie scoped to `/session`. JS never sees it. The access token lives in memory
  (`src/lib/auth.svelte.ts`), refreshed ~1 min before expiry; concurrent 401s share one single-flight refresh
  (refresh tokens are single-use).
- **Routes**: `(auth)/login|register`; `(app)/dashboard|jobs|advisor` are the three main tabs, plus `profile`
  and `admin/{data,advisor,audit}` (admin role only).
- **Chat**: `lib/chat.svelte.ts` + `lib/sse.ts`; conversation + session id kept in `sessionStorage` per user.
  Answers are rendered as markdown through DOMPurify. Job descriptions are rendered as plain text, never HTML.
- `ssr = false` (root layout): the in-memory token means pages render client-side after the session is restored.
