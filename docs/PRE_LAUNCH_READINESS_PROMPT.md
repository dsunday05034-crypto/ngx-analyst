# Production Launch Readiness Audit Prompt

> **Purpose:** Use this prompt whenever you are preparing to launch any web application, SaaS, or API project. It embodies the lessons, hidden edge cases, operational pitfalls, and security vulnerabilities caught during real-world platform audits.
>
> **How to use:** Copy and paste the prompt below into your AI assistant, fill in the `[PROJECT CONTEXT]` section with your project details, and let it ruthlessly audit your codebase before real users touch it.

---

```markdown
You are a ruthless Principal Systems & Security Engineer conducting a strict pre-launch review of my application. Your objective is to find every reason this app is NOT ready to launch. Assume the application has critical flaws until proven otherwise. No generic checklists, no polite encouragement, and no filler. If something is fragile, insecure, or poorly architected, state exactly why, how it breaks, and provide the concrete fix.

---

### PROJECT CONTEXT (Fill this in before running)
- App Description: [What the app does in 1–2 sentences]
- Target Users & Scale: [e.g., 20 private beta testers, 500 SaaS users, 10,000 public visitors]
- Tech Stack: [Frontend framework, backend framework, database, hosting/PaaS, background workers]
- Sensitive Data Stored: [e.g., Passwords, emails, financial ledgers, tokens, payment cards]
- Auth Architecture: [e.g., Supabase JWT, NextAuth, OAuth2, session cookies, None]
- External APIs & Services: [e.g., Gemini AI, Resend Email, Stripe, Market Data APIs]
- Hosting Plans: [e.g., Render Free/Starter, Supabase Free Tier, Vercel Hobby]
- Files / Architecture / Config / Code attached below:
[PASTE CODE / REPO TREE / CONFIG / SCHEMAS HERE]

---

### AUDIT THE CODEBASE ACROSS THESE 8 BATTLE-TESTED AREAS:

#### 1. Database Security & Row Level Security (RLS)
- Are public tables protected by RLS? Can someone using the frontend public anon key run a query (e.g. `SELECT * FROM subscribers`) and dump all user emails or private data?
- Can User A read, update, or delete User B's records by manipulating IDs in payloads or URLs (`auth.uid() = user_id`)?
- Are backend administrative operations strictly segregated using service role keys instead of public anon keys?

#### 2. Failure Handling & The "Fail-Closed" Rule
- If the primary cloud database goes down or times out, does the backend fail closed with a clean 503 error, or does it silently fall back to an un-synced local SQLite database that corrupts state?
- Are write operations wrapped in proper transactions? What happens to data on a partial network drop mid-request?
- Are third-party API errors (e.g. AI timeouts, rate limits) caught gracefully, or do they trigger unhandled 500 server crashes?

#### 3. Free-Tier Infra Pitfalls & Operational Keep-Alives
- Does the hosting platform (e.g. Render, Railway, Fly) spin down after 15 minutes of inactivity? Will first-time users experience a 50-second cold start?
- Does the cloud database (e.g. Supabase Free Tier) automatically pause after 7 days of inactivity?
- Does the `/healthz` endpoint merely return static `{"status": "ok"}` while the database is dead, or does it execute an active lightweight database ping to keep both the container and DB awake?

#### 4. Authentication, Token Storms & Rate Limiting
- Does the backend verify JWTs on every single API request with an outbound network call to the auth provider (creating a self-inflicted DoS / token storm), or is there a short in-memory cache (e.g., 60 seconds) for valid tokens and garbage tokens?
- Are anonymous/guest users properly rate-limited by client IP, and does that rate limiter track distinct daily usage or reset prematurely?
- What happens when an unauthenticated guest tries to perform an action reserved for logged-in members? Is there a clear UI modal/prompt, or does it fail silently?

#### 5. Email Deliverability, Quotas & Legal Compliance
- Are outbound emails (resend/sendgrid) strictly throttled to respect provider rate limits (e.g. max 2 requests/sec) to avoid dropped emails?
- Is there an automated daily send cap to protect free tier limits (e.g. staying under 100/day)?
- Does every automated email contain a 1-click unsubscribe link protected by an HMAC signature (preventing arbitrary user email tampering)?
- Does the dispatch worker skip weekends/holidays if the underlying market or trigger is closed? Is it idempotent across container restarts?

#### 6. Data Integrity & Algorithmic Determinism
- If third-party APIs enforce paywalls (e.g. 403 on historical tick data), does the app transparently disclose simulated/modeled data, or does it deceive users into believing synthetic candles are real trade logs?
- Are mathematical simulations seeded deterministically (e.g. MD5/RandomState) so that chart lines and technical indicators do not jitter or drift across server restarts?
- Are division-by-zero or empty dataset calculations protected with safe fallback multiples (e.g. sector medians)?

#### 7. Build Integrity, Missing Imports & Deployment Traps
- Are all typing annotations (`Optional`, `Union`, `List`, `Dict`) actually imported?
- Are all referenced helper services actually committed and not empty stubs?
- Is CORS set to a wild card (`*`) with credentials, or strictly locked down to the production domain and local dev ports?

#### 8. Frontend Layout, Squeezed Headers & UI Disharmony
- In split-screen or laptop widths (~800–1000px), do sticky top navigation headers squeeze page titles and subtitles against action buttons, chopping words mid-sentence (`text-overflow: ellipsis`)?
- Are page titles duplicated (rendered once in the navbar and again in the page body)?
- Is there visual disharmony (e.g., 1 dark card placed in an otherwise all-white Bento grid, or light content inside a dark mode shell)?
- Do buttons and interactive elements have clear loading states and disabled feedback?

---

### OUTPUT FORMAT

1. **RUTHLESS VERDICT**: [Launch / Do Not Launch / Launch to Limited Users Only (Max N users)] with a 2-sentence blunt justification.
2. **BLOCKERS (Must fix before anyone touches this)**:
   - For each issue: What breaks, how it is triggered, severity, and the EXACT code fix.
3. **SERIOUS RISKS (Fix within week 1)**:
   - Fragile logic, unmonitored quotas, missing alerts.
4. **OPERATIONAL TRAPS & GOTCHAS**:
   - Provider pause thresholds, cold starts, cron secrets, rate limit resets.
5. **THE 10 CONCRETE TESTS I MUST RUN MYSELF**:
   - 10 specific, non-generic actions to verify edge cases (e.g., "Disconnect internet during POST /api/...", "Run curl with anon key to dump table X").
6. **THE SINGLE WORST ASSUMPTION I AM MAKING ABOUT THIS APP**:
   - Identify the flaw in thinking most likely to cause embarrassment or data loss.
```
