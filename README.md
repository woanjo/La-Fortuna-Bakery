# La Fortuna Bakeshop

The customer and administrator pages use HTML, CSS, and vanilla JavaScript. Flask provides the catalog, preferences, favorites, authentication, and recommendations. Neon PostgreSQL stores application data. The existing Brevo SMTP integration sends customer password reset codes. Cloudflare Workers AI is optional and disabled by default. The team is preparing for the first coordinated deployment.

## Local development

Use the existing virtual environment and keep `backend/.env` local. If setting up a new checkout, use `backend/.env.example` as a reference and supply authorized development credentials. From `backend`, run:

```powershell
.\venv\Scripts\python.exe app.py
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

Open `http://127.0.0.1:5000/` for the customer site or `http://127.0.0.1:5000/ADMIN/login.html` for admin. You can also serve the static pages on port 5500. Use either `127.0.0.1` or `localhost` consistently so the frontend and backend use the same cookie host.

All clients load `js/api_config.js`. Its default (`configuredOrigin = null`) uses the matching loopback host on port 5000 for local HTTP and relative `/api` requests elsewhere. Set it to `""` for a unified local instance on a custom port. For direct browser requests to a separate API, set the exact public HTTPS API origin, such as `https://api.example`, in that one file. This file is public and must contain no secrets. The assistant also accepts its earlier `data-api-base` override when present.

## Environment settings

| Setting | Requirement |
| --- | --- |
| `APP_ENV` | Defaults to `development`. Set `production` in the host's process environment. That skips the local dotenv file, turns debug off, and requires a trusted Origin on API writes. |
| `APP_HOST`, `APP_PORT`, `PORT` | Development binds to loopback port 5000. `APP_PORT` takes precedence over a host-supplied `PORT`. Pass the bind address and port to the WSGI server in production. |
| `APP_DEBUG`, `SERVE_FRONTEND` | Debug is opt-in in development. Frontend serving defaults to `true`. Set `SERVE_FRONTEND=false` for API-only hosting. |
| `DATABASE_URL`, `SECRET_KEY` | Required backend secrets. Retain the existing Neon database and its TLS parameters. Use the `postgresql+psycopg2://` scheme with the pinned driver. Use a strong signing key and keep it consistent across instances. |
| `TRUSTED_FRONTEND_ORIGINS` | Required in production. List exact HTTPS browser origins, comma-separated, including the frontend origin for a unified deployment. Omit paths, trailing slashes, credentials, and wildcards. Development defaults cover the local frontend and Flask ports. An explicit list replaces the defaults. |
| `SESSION_COOKIE_SAMESITE` | Defaults to `Lax`. Production cookies are `Secure`, `HttpOnly`, and host-only. `None` requires production HTTPS and browsers may still block third-party cookies. |
| `BREVO_SMTP_LOGIN`, `BREVO_SMTP_KEY`, `BREVO_SENDER_EMAIL` | Keep the existing Brevo setup. The teammate managing Brevo will verify the dedicated Gmail sender and supply backend credentials. `BREVO_SMTP_HOST`, `BREVO_SMTP_PORT`, and `BREVO_SENDER_NAME` retain their defaults. |
| `AI_EXTERNAL_ENABLED` | Defaults to `false`. Keep it disabled for the first release. Local recommendations need no Cloudflare credentials. |
| `AI_GLOBAL_DAILY_LIMIT` | La Fortuna's application cap defaults to 100 external inference attempts per Manila day. Set `AI_GLOBAL_DAILY_LIMIT=100` on every deployment instance. Check the Cloudflare account's allowance separately. Set it to `0` to pause external AI. Invalid values also pause external AI. |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Supply these through backend secrets only for authorized inference. |
| `CLOUDFLARE_AI_MODEL` | Defaults to `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. Overrides must support chat and JSON Schema output on Workers AI. |
| `CLOUDFLARE_AI_CONNECT_TIMEOUT`, `CLOUDFLARE_AI_RESPONSE_TIMEOUT` | Defaults are 2 and 6 seconds. The maximums are 3 and 8 seconds, respectively. The response timeout measures socket inactivity. |

Authorized account owners must rotate **all previously shared credentials** before production. Coordinate signing-key rotation because it invalidates sessions and outstanding reset tokens. Keep secrets out of commits, frontend builds, test fixtures, and logs.

Image uploads use the existing PostgreSQL database. Apply Alembic revision `2ba0d16794ae` with `flask --app app db upgrade 2ba0d16794ae` from `backend` before enabling uploads on Railway. No volume or additional environment variables are required. Existing public URLs stay valid. Previously stored private provider references require re-upload. Rolling back to `8cd6e04de9b2` deletes database-backed images and clears their references. Back up the image table and references before a downgrade.

## Hosting recommendation

Choose **unified Flask hosting (Option B)** on a Python host that provides HTTPS and supports the existing Brevo SMTP connection. One origin keeps session cookies first-party and gives the team one service and one release to maintain. Both options retain Neon, Brevo, and Cloudflare Workers AI.

| | Option A — Vercel and Render | Option B — Unified Flask |
| --- | --- | --- |
| Releases | Two deployments and a separate frontend artifact. A Vercel `/api` rewrite can keep requests same-origin in the browser. | One WSGI deployment serves the pages and the API. The host terminates HTTPS. |
| Authentication | Direct calls across unrelated domains need credentialed CORS and cross-site cookies. A rewrite simplifies cookie handling but needs live verification of Origin forwarding, cookies, and caching. | Relative API requests and `SameSite=Lax` cookies use one origin. |
| Free-tier limits | Vercel Hobby has plan limits. Render Free can sleep after 15 idle minutes and blocks outbound SMTP on ports 25, 465, and 587. Splitting the frontend leaves these backend limits in place. | Limits depend on the chosen host. Unified hosting on Render Free carries the same cold start and SMTP restrictions. |

Brevo documents port 2525 as an alternative to 587. If the chosen host blocks 587, have the teammate verify that the existing STARTTLS flow works on an approved alternative before changing hosted configuration. [Vercel Hobby](https://vercel.com/docs/plans/hobby), [Vercel external rewrites](https://vercel.com/docs/routing/rewrites), [Render free limits](https://render.com/docs/free), [Brevo SMTP ports](https://help.brevo.com/hc/en-us/articles/10905415650322-Which-SMTP-port-should-I-use-Port-587-465-or-2525)

## Team integration and release

1. Review the Phase 6.9 diff and compare `feature/ai-integration` with the current team integration branch. At the start of the phase, `main` was an ancestor of AI checkpoint `417d112`. Recheck shared app startup, authentication, and frontend script loading against the current branch, then rerun the tests after any authorized merge.
2. Choose the host and confirm HTTPS, Neon TLS connectivity, SMTP egress, and trusted browser origins. Unified Flask exposes only the allowed frontend pages and assets. For split hosting, build a separate artifact containing only the reviewed `User`, `ADMIN`, `js`, `css`, and `img` files. Keep the repository root, backend, VCS files, and environment files out of that artifact.
3. Set production environment values through backend secrets. After installation approval, use `backend/requirements-wsgi.txt` on a Linux host. From `backend`, start the WSGI app with the host's bind address and port:
   ```sh
   gunicorn --bind "${APP_HOST:-0.0.0.0}:${APP_PORT:-${PORT:-5000}}" --workers 1 --threads 4 --timeout 45 app:app
   ```
   Use `/api/health` for liveness, `/api/health/db` for a separate database check, and `/api/ai/health` for assistant mode. Keep `AI_EXTERNAL_ENABLED=false` for the fallback-only release. That mode needs no quota migration or seed. [Flask WSGI deployment](https://flask.palletsprojects.com/en/stable/deploying/gunicorn/)
4. Smoke-test staging with isolated accounts for customer and admin login, signup, catalog, preferences, favorites, and assistant fallback. Verify password recovery with the verified sender only after mail testing is approved. Verify real HTTPS cookies, Origin forwarding, rejection of untrusted writes, logout and cross-tab state, browser Back behavior, session expiry, and 429 recovery. Customers with older sessions need to sign in again for the assistant.
5. Record the released commit and environment configuration names. On rollback, restore the previous approved artifact and routing configuration. For split hosting, restore both revisions together. Keep the existing Neon database and the authorized signing key. If no earlier release exists, withdraw the failed release and correct it in staging. To disable external inference later, set `AI_EXTERNAL_ENABLED=false` and restart Flask.

## AI activation and remaining limits

### Bakery knowledge

`backend/bakery_knowledge.json` holds local company and FAQ answers. Each published entry needs an approved answer and its source. Leave both fields empty for unverified facts. The catalog remains authoritative for active products and their recorded ingredients, allergens, and nutrition. Keep product facts in the catalog and verify branch details, hours, contact channels, prices, and ordering policies with the bakery before adding them.

The assistant recognizes common English, Cebuano, and Tagalog phrasings for bakery facts and catalog searches. These additions run locally. Cloudflare still receives only its existing approved public requests and candidate fields.

The assistant ranks active database products locally. In authorized external mode, it sends only an allowlisted public request and candidate catalog fields. Personalization, arbitrary messages, preferences, favorites, account data, and history stay local. Flask checks returned IDs against the candidate list and builds replies from database records. Provider failures fall back to local recommendations. Catalog records cannot establish allergy safety or medical suitability.

`/api/ai/health` reports configuration and mode without contacting Cloudflare. Review and approve migration `8cd6e04de9b2` before applying it to the target database and enabling external inference. It adds two daily counter tables to PostgreSQL and does not backfill existing records. The authenticated `/api/ai/usage` endpoint reports the customer's remaining allowance and whether the shared limit has been reached. If the counter tables are unavailable, the assistant continues in catalog mode.

After separate activation authorization, supply the scoped backend token and account ID, enable the flag, and test with a customer who has no saved preferences or favorites and an allowlisted prompt for an active product. Verify `mode: ai`, check the selected cards against the catalog, and confirm the allowance decreased by one. [Workers AI REST setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/), [JSON Mode](https://developers.cloudflare.com/workers-ai/features/json-mode/)

- Verify the chosen proxy preserves the browser Origin and keeps API replies private. The production CSRF guard checks exact Origins on unsafe API methods. Keep state changes off GET routes.
- Review password recovery token lifecycle and abuse limits for login and account recovery before public signup. Review host and proxy logging for cookies, email tokens, identifiers, and other sensitive content.
- External inference has a persistent limit of 20 attempts per customer per day and a configurable shared cap. A new date starts at midnight in Asia/Manila. Both counters are committed together before contacting Cloudflare, and failed attempts still count. Ordinary catalog requests and personalized requests use neither daily counter.
- The separate request throttle remains 10 assistant chats per customer per minute per process. A shared limiter is needed to enforce that minute-level throttle across multiple processes.
- Verify the chosen production Python runtime and approved WSGI installation, including the startup command and external service connectivity.
