# Frontend

The frontend is the browser application for the Industry Readiness Platform (IRP). It is built with SvelteKit 2, Svelte 5 runes, and TypeScript.

It provides the public market dashboard, job listings, community discussions, AI Advisor chat, CV comparison, student profile management, and administrator pages.

The frontend does not connect directly to PostgreSQL or ML services. Browser requests pass through the SvelteKit server or directly to the FastAPI backend, depending on `PUBLIC_API_URL`.

## Table of contents

- [Technology](#technology)
- [Architecture](#architecture)
- [Page routes](#page-routes)
- [Authentication](#authentication)
- [API access](#api-access)
- [Advisor chat](#advisor-chat)
- [Profiles and CVs](#profiles-and-cvs)
- [Community](#community)
- [Admin pages](#admin-pages)
- [State management](#state-management)
- [Styling and components](#styling-and-components)
- [Environment configuration](#environment-configuration)
- [Running locally](#running-locally)
- [Docker](#docker)
- [API type generation](#api-type-generation)
- [Checks and builds](#checks-and-builds)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)

## Technology

| Area | Technology |
|---|---|
| Framework | SvelteKit 2 |
| UI runtime | Svelte 5 runes |
| Language | TypeScript |
| Styling | Plain CSS and design-system tokens |
| Charts | Chart.js |
| Icons | `@lucide/svelte` |
| Markdown | `marked` |
| HTML sanitization | DOMPurify |
| Fonts | Fira Sans and Fira Code |
| Node adapter | `@sveltejs/adapter-node` |
| Development server | Vite |

The application uses no component UI library. Shared visual behavior is implemented with local Svelte components and CSS.

## Architecture

```text
Browser
  |
  | HTTP /api/v1/*
  | WebSocket /api/v1/advisor/chat
  | /session/login, /session/refresh, /session/logout
  v
SvelteKit frontend
  +-- same-origin API proxy
  +-- refresh-token cookie routes
  +-- WebSocket upgrade proxy
  +-- client auth/profile/chat stores
  v
FastAPI backend
  +-- PostgreSQL
  +-- Redis
  +-- MinIO
  +-- Scraper
  +-- Advisor
```

The root layout uses `ssr = false` because the access token is held in memory and the app restores its session on the browser.

The global layout:

- Loads the current session.
- Redirects an admin away from student-facing pages.
- Loads per-user chat and profile stores.
- Renders the global navbar for non-admin users.

## Page routes

### Public routes

| Route | Purpose |
|---|---|
| `/` | Landing page |
| `/jobs` | Search and browse job listings |
| `/dashboard` | Public market analytics |
| `/market-performance` | Detailed market performance and trends |
| `/advisor` | Advisor chat interface |
| `/community` | Community topic list |
| `/community/[id]` | Topic and replies |
| `/login` | Student/admin login |
| `/register` | Account creation |

The community read routes are public. Creating a topic or reply requires authentication.

### Student-protected routes

| Route | Purpose |
|---|---|
| `/profile` | Student profile and saved CVs |

Protected route layouts run `auth.init()` before allowing access. If no user is restored, the browser redirects to `/login?next=...`.

### Admin routes

| Route | Purpose |
|---|---|
| `/admin` | Admin overview |
| `/admin/data` | Ingest and settings management |
| `/admin/advisor` | Advisor provider/model configuration |
| `/admin/community` | Community moderation |
| `/admin/audit` | Audit log |

The admin layout requires `auth.user.role === "admin"`. The global layout redirects admin users away from student-facing routes.

## Authentication

### Token storage

The frontend intentionally separates tokens:

| Token | Browser storage |
|---|---|
| Access token | JavaScript memory only |
| Refresh token | HttpOnly, SameSite=Strict cookie |
| Session hint | Non-secret `localStorage["rs"]` value |

The access token is never written to local storage. The refresh token is never exposed to browser JavaScript.

The refresh cookie is scoped to `/session`, with a maximum age of 14 days.

### Login

The login page sends credentials to `/session/login`, not directly to the backend.

The SvelteKit session route:

1. Calls the backend `/auth/login` endpoint.
2. Receives the access/refresh token pair.
3. Stores the refresh token in an HttpOnly cookie.
4. Returns only the access token and expiration to the browser.

### Session restoration

On route load, `auth.init()` checks a local session hint:

- If no hint exists, no refresh network call is made.
- If a hint exists, `/session/refresh` is called.
- The returned access token is used to load `/me`.

The access token is refreshed approximately one minute before its configured expiration.

### Single-flight refresh

Refresh tokens are single-use. Multiple concurrent HTTP 401 responses share one refresh request.

The API helper:

1. Sends the request with the current access token.
2. On 401, inspects the backend error code.
3. Uses the shared refresh promise once.
4. Retries the original request with the new access token.
5. Redirects to login if refresh fails.

Invalid or missing access tokens are not retried more than once.

### Logout

Logout calls `/session/logout`, which tells the backend to revoke the refresh token and clears the browser cookie.

The frontend then clears memory state and redirects to `/`.

### Protected route behavior

Protected layouts preserve the requested page in a `next` query parameter:

```text
/login?next=/profile
```

After login, the login page can return the user to that location.

## API access

The shared API helpers are in `src/lib/api.ts`.

### Same-origin proxy, default

With `PUBLIC_API_URL` left empty, browser requests use:

```text
/api/v1/*
```

SvelteKit forwards them to `BACKEND_URL`.

Examples:

- Development: `http://localhost:5173/api/v1/jobs`
- Docker: `http://localhost:3000/api/v1/jobs`

The proxy:

- Avoids browser CORS requirements.
- Passes authorization and CV headers.
- Streams SSE bodies without buffering.
- Passes selected response headers.
- Streams CV uploads.
- Uses `x-forwarded-for` for backend rate limits.

Token-issuing backend routes are blocked by the HTTP proxy. They must pass through `/session/*` so the refresh cookie is controlled by the frontend server.

### Direct backend mode

Set:

```text
PUBLIC_API_URL=http://localhost:8000
```

The browser calls the backend directly:

```text
http://localhost:8000/api/v1/*
```

The backend `CORS_ORIGINS` setting must include the frontend origin. Login and refresh still use the frontend `/session/*` routes.

### Backend address selection

The server-side backend address is resolved in this order:

1. `BACKEND_URL`
2. `PUBLIC_API_URL`
3. `http://localhost:8000`

For Docker, `BACKEND_URL` must be reachable from inside the frontend container. The default is `http://backend:8000`.

`PUBLIC_API_URL` is for browser-visible direct requests, not container networking.

### WebSocket proxy

The custom Node server in `server.js` proxies:

```text
/api/v1/advisor/chat
```

from the frontend to:

```text
${BACKEND_URL}/api/v1/advisor/chat
```

It forwards upgrade requests and uses the backend transport protocol automatically for HTTP or HTTPS.

Closing the browser socket cancels the upstream WebSocket and generation.

## Advisor chat

The chat implementation uses:

- `src/lib/chat.svelte.ts`
- `src/lib/chat-socket.ts`
- `src/lib/sources.ts`
- `src/lib/markdown.ts`

### Conversation storage

Conversations are stored only in browser `localStorage`, grouped per authenticated user:

```text
chats:<user-id>
```

The backend does not expose a persistent chat-history API.

The frontend keeps:

- At most 50 recent conversations.
- User and assistant messages.
- Local titles.
- Advisor backend session IDs.
- Sources and notes.
- CV-comparison reports.

The open conversation is connected to the URL query parameter:

```text
/advisor?c=<conversation-id>
```

### Sending a question

A chat request:

1. Retrieves a valid access token.
2. Opens a WebSocket to `/api/v1/advisor/chat`.
3. Sends the token, question, and backend session ID.
4. Receives structured Advisor events.
5. Updates the active conversation incrementally.

The backend session ID is reused for follow-up context.

### Supported display events

| Event | Frontend behavior |
|---|---|
| `session` | Stores backend session ID |
| `status` | Updates the assistant status |
| `rerouting` | Shows model rerouting |
| `corrected` | Displays corrected question text |
| `token` | Appends streamed answer text |
| `reset` | Clears a partial answer during rewrite |
| `source` | Adds normalized source links |
| `tool` | Records tool usage |
| `note` | Adds limitation or verification notes |
| `error` | Adds an error card |
| `done` | Marks terminal completion |

Partial answers are kept when the user presses Stop or switches conversations.

### Markdown rendering

Assistant answers are rendered as Markdown using `marked` and DOMPurify.

Untrusted HTML is sanitized before insertion. Source links are limited to safe HTTP(S) URLs.

Job descriptions are displayed as plain text rather than HTML.

### Stop and retry

Stop aborts the WebSocket request and cancels the backend stream.

Retry removes the previous assistant answer and resends the last user question.

### Rate-limit cooldown

If the backend returns HTTP 429:

- The frontend reads `Retry-After` when available.
- It starts a short sending cooldown.
- The existing partial conversation remains usable.

## Profiles and CVs

### Career profile

`src/lib/profile.svelte.ts` loads and saves `/me/profile`.

The profile can contain:

- Program ID.
- Current semester.
- Target career cluster.
- Self-assessed skills.
- Goals.
- Constraints.

Profile loading is non-fatal. A user can continue if profile loading fails.

### CV upload

The profile page lists saved CV PDFs and supports upload.

The frontend:

1. Limits the file to a PDF using the file MIME type.
2. Sends a PDF blob.
3. Sends the URL-encoded filename in `X-CV-Filename`.
4. Uses the backend upload URL returned by `/me/cvs`.

Limits enforced by the backend:

- Maximum 3 CVs.
- Maximum 5 MB per CV.

### CV download and preview

Saved CVs can be downloaded through a private, no-store backend route.

The comparison modal can preview an uploaded PDF or accept pasted CV text.

### CV comparison

On a job page, **Compare CV** opens `CompareModal.svelte`.

The frontend sends:

- `job_key`.
- `cv_id`, or pasted `cv_text`.

The response contains:

- Overall score from 0 to 100.
- Missing requirements.
- Suggested CV edits.
- Practical next steps.
- Optional local skill-coverage fallback.

Comparison reports can be opened as local Advisor conversation entries.

## Community

Community routes use shared HTTP helpers and Pydantic-compatible frontend types.

### Topic list

`/community` supports:

- Category filtering.
- Free-text search.
- Sorting.
- Loading more topics.
- Creating a topic for authenticated users.

Public reads are rate-limited by the backend.

### Topic details

`/community/[id]` displays:

- Topic author and metadata.
- Topic body.
- Paginated or loaded replies.
- A reply form for authenticated users.

Authors are displayed using backend-provided names. Deleted accounts show `Deleted user`.

### Community JSON

Community data uses the backend's camelCase/millisecond JSON convention. It is normalized and typed separately from the rest of the API types.

## Admin pages

Admin pages are available only to users with the `admin` role.

### Overview

`/admin` shows system and community totals.

### Data management

`/admin/data` can:

- Read and update ingest settings.
- Trigger immediate ingestion.
- Inspect ingest runs.

### Advisor administration

`/admin/advisor` can:

- Read Advisor status.
- Change tier provider order.
- Enable or disable providers.
- Inspect provider health.
- Probe providers.
- Reindex knowledge.
- Read usage.

The browser never handles `ADVISOR_ADMIN_KEY`; it is applied by backend proxy routes.

### Community moderation

`/admin/community` can delete topics and replies.

### Audit

`/admin/audit` displays and searches audit records.

## State management

Svelte 5 state is implemented with runes.

| Store | Responsibility |
|---|---|
| `auth.svelte.ts` | Access token, user, refresh, login, logout |
| `chat.svelte.ts` | Conversations, streaming messages, local history |
| `profile.svelte.ts` | Per-user career profile |
| `resource.svelte.ts` | Reusable loading/resource behavior |

Chat and profile stores reset when the active user changes or signs out.

Chat switching aborts an active answer before changing conversations.

## Styling and components

The design system uses:

- Fira Sans for interface text.
- Fira Code for code and technical values.
- CSS custom properties.
- Flat surfaces and simple borders.
- Lucide icons.

Brand assets:

| Asset | Purpose |
|---|---|
| `static/logo.svg` | Primary mark |
| `static/favicon.svg` | Browser favicon |
| `static/favicon-32.png` | 32px favicon |
| `static/apple-touch-icon.png` | Apple touch icon |

The `Logo` component places the mark in a light tile so it remains visible in dark mode.

Shared components include:

- `Navbar.svelte`
- `Chart.svelte`
- `CompanyLogo.svelte`
- `CompareModal.svelte`
- `CvPreview.svelte`
- `AdvisorHistory.svelte`
- `NewTopicModal.svelte`
- `TagInput.svelte`
- `DataState.svelte`

## Environment configuration

Copy `.env.example` to `.env` for direct local development.

| Variable | Default/meaning |
|---|---|
| `BACKEND_URL` | Server-side FastAPI address |
| `PUBLIC_API_URL` | Browser API address; empty enables same-origin proxy |
| `ORIGIN` | Public frontend URL, especially for HTTPS cookie behavior |
| `WEB_PORT` | Docker host port, default 3000 |

In Docker Compose:

| Variable | Docker default |
|---|---|
| `FRONTEND_BACKEND_URL` | `http://backend:8000` |
| `PUBLIC_API_URL` | empty |
| `ORIGIN` | `http://localhost:<WEB_PORT>` |
| `WEB_PORT` | `3000` |

Restart Vite or recreate the frontend container after changing environment values.

## Running locally

Requirements:

- Node.js 22 or newer.
- npm.
- A running backend at `http://localhost:8000`.

Install dependencies:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

Set at minimum:

```text
BACKEND_URL=http://localhost:8000
PUBLIC_API_URL=
```

Start development:

```powershell
npm run dev
```

Open:

```text
http://localhost:5173
```

The development server logs the server-side backend address on startup.

## Docker

Build and run the frontend standalone:

```powershell
cd frontend
docker compose up --build -d
```

The standalone Compose file uses:

- Host port `3000` by default.
- `BACKEND_URL=http://backend:8000`, but the standalone file depends on a backend container named `backend`.

In the repository root stack, run:

```powershell
docker compose --env-file secrets.txt up --build -d
```

Open:

```text
http://localhost:3000
```

Set `WEB_PORT` to change the host port.

Set `ORIGIN` to the public HTTPS URL in production so refresh cookies use the `Secure` flag.

## API type generation

When the backend is running, generate TypeScript types from OpenAPI:

```powershell
npm run types:gen
```

This writes:

```text
src/lib/api-types.ts
```

The generated types are optional for implementation, since many modules use small hand-written interfaces.

## Checks and builds

Run Svelte and TypeScript checks:

```powershell
npm run check
```

Build the production Node application:

```powershell
npm run build
```

Run the built application:

```powershell
npm start
```

For a production public URL:

```powershell
$env:ORIGIN="https://readiness.example.com"
npm start
```

The package currently has no automated test script. `npm test` is a placeholder and does not run a test suite.

## Project layout

```text
frontend/
├── package.json
├── svelte.config.js
├── server.js
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── static/
│   ├── logo.svg
│   ├── favicon.svg
│   └── apple-touch-icon.png
└── src/
    ├── app.css
    ├── app.html
    ├── hooks.server.ts
    ├── lib/
    │   ├── api.ts
    │   ├── auth.svelte.ts
    │   ├── chat.svelte.ts
    │   ├── chat-socket.ts
    │   ├── profile.svelte.ts
    │   ├── cvs.ts
    │   ├── markdown.ts
    │   ├── sources.ts
    │   ├── components/
    │   ├── community/
    │   └── server/
    └── routes/
        ├── +layout.svelte
        ├── +layout.ts
        ├── +page.svelte
        ├── jobs/
        ├── advisor/
        ├── community/
        ├── dashboard/
        ├── market-performance/
        ├── profile/
        ├── admin/
        ├── login/
        ├── register/
        ├── api/v1/[...path]/
        └── session/
```

## Troubleshooting

### API requests go to the wrong backend

- Check `BACKEND_URL` for container/server-side networking.
- Check `PUBLIC_API_URL` for browser-visible direct requests.
- Restart Vite or recreate the container after changing an environment variable.

### Refresh login loops

- Verify `/session/refresh` is reachable.
- Confirm the backend refresh endpoint is available.
- Check that the browser accepts the `refresh_token` cookie.
- For HTTPS, set `ORIGIN=https://...` so the cookie is marked secure.

### CORS errors in direct mode

Set `CORS_ORIGINS` in the backend to include the frontend origin.

Or remove `PUBLIC_API_URL` to use the same-origin proxy.

### WebSocket chat does not connect

- Confirm `/api/v1/advisor/chat` is reachable in the backend.
- In Docker, verify `BACKEND_URL=http://backend:8000`.
- Check browser WebSocket or network console errors.
- Verify the access token is still valid.

### CV upload fails

- Use a PDF below 5 MB.
- Do not exceed three saved CVs.
- Send the URL-encoded filename in `X-CV-Filename`.
- Verify MinIO and backend logs.

### Admin routes return 403

The logged-in account must have the `admin` role. Student accounts cannot access `/admin`.
