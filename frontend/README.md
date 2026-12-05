# Industry Readiness: frontend

SvelteKit 2 + Svelte 5 (runes), TypeScript, plain CSS tokens (design system: flat, Fira Sans/Code), Chart.js, Lucide icons.

## Run
```bash
npm install
cp .env.example .env      # set BACKEND_URL
npm run dev               # http://localhost:5173
npm run check             # svelte-check
npm run build && ORIGIN=https://your.host npm start
npm run types:gen         # with the backend running: writes src/lib/api-types.ts from /openapi.json
```

## How it fits together
- **Same-origin proxy** `src/routes/api/v1/[...path]` forwards HTTP requests. Vite and `server.js` forward
  Advisor WebSocket upgrades to the backend. `auth/*` (except `register`) is blocked by the HTTP proxy.
- **Auth** `src/routes/session/{login,refresh,logout}`: the refresh token is stored only in an httpOnly,
  SameSite=Strict cookie scoped to `/session`. JS never sees it. The access token lives in memory
  (`src/lib/auth.svelte.ts`), refreshed ~1 min before expiry; concurrent 401s share one single-flight refresh
  (refresh tokens are single-use).
- **Routes**:
  - Public: landing and market data, job listings and details, the Advisor chat interface, and community discussions.
  - Login is required for CV comparisons, sending chat messages, creating discussions, and replying.
  - Profile and admin pages are protected routes. Admin pages require the admin role.
  - Global top navbar on every page: Jobs, Advisor, Community, Log in / Create account (or the account menu).
- **Chat**: `lib/chat.svelte.ts` + `lib/chat-socket.ts`. The browser opens a WebSocket per question and closes it when the user clicks Stop. Conversations and session IDs are kept in `localStorage` per user.
  Answers are rendered as markdown through DOMPurify. Job descriptions are rendered as plain text, never HTML.
- `ssr = false` (root layout): the in-memory token means pages render client-side after the session is restored.

## Docker

Run from the project root:

~~~powershell
docker compose --env-file secrets.txt up --build -d
~~~

The root Compose file includes the frontend service. Open http://localhost:3000 by default.
The frontend proxies HTTP and Advisor WebSocket traffic to http://backend:8000 on the Compose network.
Set WEB_PORT to choose another host port or ORIGIN to the public HTTPS URL in production.
Set FRONTEND_BACKEND_URL only when the Docker frontend should use a different backend address.

## Which URL does the browser call?
- **Default** (`PUBLIC_API_URL` empty): the browser calls this app's own `/api/v1/*`, which proxies to `BACKEND_URL`.
  Network tab shows `localhost:5173/api/...` (dev) or `localhost:3000/api/...` (Docker). This is intended.
- **Direct**: set `PUBLIC_API_URL=http://localhost:8000` and the browser calls the backend itself
  (your backend's `CORS_ORIGINS` must include the app's origin; login/refresh still go through this app's cookie routes).
- In Docker, `BACKEND_URL` must be reachable *from the container* (`http://backend:8000` by default in the root stack), while `PUBLIC_API_URL` is what the *browser* uses.
- Changed an env value? Restart `npm run dev` / recreate the container. The server logs `[backend] server-side requests go to ...` on start.

## CV comparison

Open a job with a description and select **Compare CV**. Choose a saved PDF from your profile or paste CV text.
The comparison appears in the job dialog and includes the score, missing requirements, CV edits, and next steps.

## Brand
`static/logo.svg` (mark), `static/favicon.svg`, `favicon-32.png`, `apple-touch-icon.png`. The `Logo` component puts the mark on a light tile in dark mode (its navy corner is invisible on dark backgrounds).
