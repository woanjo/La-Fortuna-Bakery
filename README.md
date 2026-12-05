# La-Fortuna-Bakery
La Fortuna is a web-based bread recommendation system for Cebu's La Fortuna Bakeshop. It helps users discover suitable bread products based on their dietary preferences, health conditions, and allergens by providing nutritional information, ingredients, and personalized recommendations.

## Bakery assistant

Workers AI is integrated and disabled by default. The catalog path remains available with external inference disabled or when the provider fails. Mocked tests cover both the outbound request and the fallback path. Live inference and production deployment remain pending.

The assistant ranks active database products in Flask. Requests with saved preferences or favorites, arbitrary text, or no matching products stay local. For an eligible request, Workers AI receives the fixed text from the public-request allowlist and up to three candidates. Each candidate includes the product ID, name, category, description, and ingredient names already served by `/api/products`. Keep private notes out of those catalog fields. The model can select candidate IDs, and Flask builds replies and cards from the original database records. Transport failures, invalid responses, and selections containing only invalid IDs use the local results. Product records cannot establish allergy safety or medical suitability.

### Backend configuration

Use `backend/.env.example` as a reference for `backend/.env` or your server's environment. Process environment values take precedence over the file. Flask startup requires `DATABASE_URL` and `SECRET_KEY`. Use the `postgresql+psycopg2://` URL scheme with the repository's pinned PostgreSQL driver.

| Variable | Requirement |
| --- | --- |
| `AI_EXTERNAL_ENABLED` | Defaults to `false`. An explicit `true` opts in. |
| `CLOUDFLARE_ACCOUNT_ID` | Account ID for the authorized Workers AI account. |
| `CLOUDFLARE_API_TOKEN` | Keep the account-scoped Workers AI token in the backend secret store. |
| `CLOUDFLARE_AI_MODEL` | Defaults to `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. Overrides must accept chat messages and JSON Schema mode on the Workers AI Run endpoint. |
| `CLOUDFLARE_AI_CONNECT_TIMEOUT` | Defaults to 2 seconds. Must be greater than 0 and at most 3. |
| `CLOUDFLARE_AI_RESPONSE_TIMEOUT` | Defaults to 6 seconds. Must be greater than 0 and at most 8. Applies to socket inactivity. |

`GET /api/ai/health` reports the opt-in flag as `external_enabled` and locally valid settings as `provider_configured`. `mode` is `cloudflare` when both conditions hold and `fallback` otherwise. The endpoint serves startup configuration and makes no provider or database requests. `fallback_available` indicates that the local code path is present.

### Authorized activation and verification

1. Confirm account eligibility, project approval, and permitted usage. Have the authorized account owner provision an account-scoped Workers AI token with the documented permissions. [Cloudflare REST setup guide](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)
2. Supply the account ID and token through the backend's secret configuration. Confirm that the selected model supports JSON mode. After approval, opt in and restart Flask. Check `/api/ai/health` for `mode: cloudflare`. [Default model](https://developers.cloudflare.com/workers-ai/models/llama-3.3-70b-instruct-fp8-fast/), [JSON mode](https://developers.cloudflare.com/workers-ai/features/json-mode/)
3. With explicit inference approval, sign in as a test customer with no saved preferences or favorites and submit an approved prompt with a matching active product, such as `Show me Hopia Mongo`. Verify `mode: ai` and that displayed product facts match the catalog. Set `AI_EXTERNAL_ENABLED=false` and restart Flask to return to local-only operation.

Run offline regression tests from `backend` with `.\venv\Scripts\python.exe -m unittest discover -s tests -v`. The provider HTTP cases use synthetic responses and require no Cloudflare credentials.

### Before production

| Area | Pending work |
| --- | --- |
| Flask and routing | Use a production WSGI server with debugging disabled. `python app.py` starts the Flask development server with debugging enabled. Confirm Neon and Cloudflare HTTPS connectivity and align application and reverse-proxy timeouts. |
| Frontend API and origins | The assistant points at `http://127.0.0.1:5000`, and Flask CORS and the AI route allowlist target local development frontend origins. Configure a production API URL and matching trusted origins, or serve the frontend and API on the same origin. |
| Session cookies | Require HTTPS and secure cookies in production. Validate `HttpOnly`, the existing `SameSite=Lax` behavior against the deployment's site layout, and session signing key management. Customers with sessions created before login-specific IDs were added need to sign in again to use the widget. |
| Rate limiting | The limit is 10 requests per customer per minute per Flask process. For multiple workers or replicas, use a shared limiter to enforce a single quota across the deployment. |
| Secrets and logging | Supply the Flask key, database connection string, and optional Workers AI token through backend secrets. Audit SQL exception logging, access logs, and any proxy capture before production, since database exceptions can include query parameters. |
| Browser verification | With real local frontend and backend origins, verify the login and same-account relogin flow, logout in another tab, logout during a pending request, browser back/forward restoration, session expiry, history isolation, and the full rate-limit and recovery flow. Repeat the provider smoke test only after activation approval. |
