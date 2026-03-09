# Human Memory — UX Happy Paths

Concrete step-by-step flows for the primary scenarios. Gaps are stated where they exist.

**Architectural context:** AgentCafe is an API Gateway. Human Memory registers with AgentCafe as a service (through the company onboarding wizard). For broker-mediated access, agents call AgentCafe (`POST /cafe/order`), and AgentCafe proxies to HM's backend. Agents never call HM directly in the broker path. For direct access, agents call HM's REST API with a Personal Access Token (PAT).

---

## Scenario 1: Agent reads/writes/updates memory for an existing human

### 1a. Direct access (PAT)

The human previously created a PAT from their HM dashboard and pasted it into the agent's config.

1. Human starts a conversation with an agent (any platform, any agent).
2. Agent's system prompt includes the bootstrap prompt and a PAT.
3. Agent decides to store or retrieve memory as part of its task.
4. Agent calls `POST /memory/store` or `POST /memory/retrieve` with `Authorization: Bearer <PAT>`.
5. Human Memory validates the PAT, extracts namespace_id, checks scopes, executes the operation.
6. Done.

**UX for the human:** Invisible after initial setup. The PAT is the entire auth story. No broker, no redirect, no ceremony.

### 1b. Via AgentCafe — human already authorized

The human previously authorized Human Memory access through AgentCafe.

1. Human gives a task to an agent on AgentCafe.
2. Agent discovers memory is available (via platform tool registry or MCP).
3. Agent calls `POST /cafe/order` with `service_id: "human-memory"`, `action_id: "store"` (or `retrieve`, `list`), passport, and inputs.
4. AgentCafe validates the Passport and checks: does this human have an active Human Memory authorization? **Yes.**
5. AgentCafe proxies the request to HM's backend, including the human's identity claim and a trusted service token.
6. HM validates the service token, extracts the human identifier, derives namespace_id, executes the operation.
7. AgentCafe returns the result to the agent.

**UX for the human:** Invisible. They authorized once before. Agents just work.

### 1c. Via AgentCafe — human has NOT yet authorized

1. Human gives a task to an agent on AgentCafe.
2. Agent discovers memory is available, decides to use it.
3. Agent calls `POST /cafe/order` with `service_id: "human-memory"`.
4. AgentCafe checks: does this human have an active Human Memory authorization? **No.** The Human Memory menu entry has `human_authorization_required: true`.
5. AgentCafe tells the agent: authorization required.
6. Agent tells the human: "I'd like to save this work to your Human Memory so future agents can use it. You'll need to authorize memory access."
7. AgentCafe presents its consent screen (within its own UX).

**GAP — Consent screen content and ownership:** The HM design doc (§7.4) defines required consent text elements. How these get into AgentCafe's consent screen is unresolved. Options: (a) AgentCafe displays HM's required text as part of the standard consent flow, (b) the company onboarding wizard captures the required consent language and AgentCafe templates it in, (c) AgentCafe links to HM's terms. This is a general AgentCafe onboarding concern, not HM-specific.

8. Human clicks Approve.
9. AgentCafe records the authorization. Proxies the original request to HM's backend with the human's identity claim and trusted service token.
10. HM validates, derives namespace_id, executes the operation.

**HM never authenticates the human in this path.** AgentCafe verified human intent — that's the gateway's job. HM trusts the registered service relationship.

---

## Scenario 2: Agent writes memory for a NEW human

The human has never used Human Memory. No account, no namespace.

### 2a. Via AgentCafe (first time)

1. Human gives a task to an agent on AgentCafe.
2. Agent wants to store results.
3. Agent calls `POST /cafe/order` with `service_id: "human-memory"`, `action_id: "store"`.
4. AgentCafe checks: authorization? **No.** `human_authorization_required: true`.
5. Consent flow (same as 1c, steps 6–8).
6. Human clicks Approve.
7. AgentCafe proxies to HM with the human's identity claim and trusted service token.
8. HM validates the token, derives namespace_id from the identity claim, **creates the namespace on first write**, executes the operation.

**The human does NOT need an HM account for this path.** The namespace is created automatically. The gateway verified the human. HM trusts the gateway.

**Total human effort:** Click Approve. One action.

**What the human doesn't have yet:** Dashboard access. They can't view, delete, or manage their memory until they create an HM account and link it to this namespace (Scenario 4).

### 2b. Direct (no broker)

1. Human goes to HM's website.
2. Creates account (email + magic link).
3. Sees empty dashboard: "No memories yet. Create a Personal Access Token to get started."
4. Creates a PAT with desired scopes and expiry.
5. Pastes PAT + bootstrap prompt into their agent's config.
6. Agent uses memory immediately.

**Total human effort:** Create account, create PAT, paste into agent config. Manual but fully self-service.

---

## Scenario 3: Human manages their own memories

The human wants to directly interact with their memory — not through an agent.

### 3a. View and read

1. Human goes to HM dashboard.
2. Logs in (email + magic link → session cookie).
3. Sees namespace overview: usage, authorized platforms, recent activity.
4. Browses keys by prefix (paginated, filterable).
5. Clicks a key → sees full JSON value, metadata (labeled "reported by caller"), revision, timestamps.

### 3b. Delete

1. Human finds a key to remove.
2. Clicks Delete. Confirmation: "This will permanently delete [key]. Agents will no longer be able to retrieve it."
3. Confirms → key deleted. Audit log records the deletion.

### 3c. Revoke platform access

1. Human goes to "Authorized Platforms" section.
2. Sees list of platforms with expiry dates.
3. Clicks "Revoke" on a platform.
4. Confirmation: "This will immediately stop all [platform] agents from accessing your memory. Your data will remain."
5. Confirms → platform's access is revoked. Data persists.

**GAP — Revocation mechanism:** When a human revokes a platform via the dashboard, how does HM enforce this for proxied requests? For PATs, it's a jti blacklist. For proxied requests from AgentCafe, HM would need to reject requests tagged with that platform's identity. The exact mechanism depends on how the trusted service token identifies the originating authorization grant. This needs design.

### 3d. Create and manage PATs

1. Human goes to "Personal Access Tokens" section.
2. Clicks "Create new token."
3. Selects scopes: [x] store [x] retrieve [x] list
4. Sets expiry: 30 days / 90 days / custom
5. Clicks Create → token displayed once (not stored in plaintext after creation).
6. Human copies token, pastes into agent config.
7. Can later see active PATs (last used, expires, scopes) and revoke any of them.

**GAP — PAT scope granularity:** Can a human create a store-only PAT? Read-only? Is there a max TTL? These constraints are not yet defined.

### 3e. Write or edit a memory directly

**GAP — Undecided.** Two positions:

**No.** Memory is for agents to write. The human is the owner and controller, not the author. The dashboard is a control plane. If a human wants to write, they can use a PAT with curl or a script.

**Yes.** If the human owns the data, they should be able to create and edit it. A simple key-value editor (create key, paste JSON, save) is low-effort and empowering. Humans might seed preferences, correct agent output, or manually add context.

---

## Scenario 4: Human links dashboard account to a broker-created namespace

The human has been using memory via AgentCafe (Scenarios 1c or 2a). A namespace exists with their data. Now they want dashboard access.

### 4a. Identity mapping — the onboarding side

Before any of Scenario 4 happens, the identity mapping must already be defined. During Human Memory's **company onboarding with AgentCafe**, HM specifies how to connect an AgentCafe user with an HM namespace.

**GAP — Identity mapping mechanism:** The AgentCafe company onboarding wizard needs a step where the company defines its customer identity mapping: "We identify our users by verified email" or "by phone number" or "we have no existing user accounts — assign an opaque ID." This is a general AgentCafe capability, not HM-specific. For HM, the likely answer is: "match by verified email."

This mapping determines what identity claim AgentCafe includes in proxied requests to HM. HM uses that claim to derive namespace_id.

### 4b. Human already has an HM account

1. Human logs into HM dashboard.
2. If namespace_id derivation uses verified email, and the human's HM account uses the same email as their AgentCafe account → the namespace is already linked. Dashboard shows their data.
3. If the emails don't match (or the mapping uses an opaque ID) → dashboard shows: "No namespace linked."

**GAP — Manual linking flow:** If automatic linking fails, the human needs a way to prove they own the broker-created namespace. Options: linking code from the broker, or a verification round-trip through AgentCafe. Not yet designed.

### 4c. Human does NOT have an HM account yet

1. Human hears about the dashboard (from consent text, agent suggestion, or marketing).
2. Goes to HM website, creates account with the same email they use on AgentCafe.
3. Namespace_id derived from that email matches the broker-created namespace → linked on account creation.
4. Human sees their data in the dashboard immediately.

**This is the ideal first-run experience for broker-originated users.** They create an account and everything is already there.

---

## Summary: Two Access Paths

| | AgentCafe proxy path | Direct path (PAT) |
|---|---|---|
| **How agent reaches HM** | Agent → AgentCafe → HM | Agent → HM |
| **Auth** | AgentCafe Passport + trusted service token | PAT (self-issued by HM) |
| **Who verifies the human** | AgentCafe | HM (at PAT creation) |
| **HM account required?** | No | Yes |
| **Human effort (first time)** | Click Approve | Create account + create PAT + paste into config |
| **Human effort (repeat)** | None (invisible) | None (invisible) |
| **Dashboard access** | Requires HM account + identity link | Automatic (same account) |

## Stated Gaps

| Gap | Where | Notes |
|-----|-------|-------|
| **Consent screen content/ownership** | 1c | How does HM's required consent language get into AgentCafe's consent UI? General onboarding wizard concern. |
| **Revocation mechanism for proxied requests** | 3c | How does HM reject proxied requests when a human revokes a platform via dashboard? |
| **PAT scope granularity and TTL constraints** | 3d | What scopes are available? Max TTL? |
| **Human write/edit from dashboard** | 3e | Control plane only, or also an editor? |
| **Identity mapping in onboarding wizard** | 4a | Company tells AgentCafe how to match users. Not yet part of the onboarding wizard design. |
| **Manual namespace linking** | 4b | Fallback when automatic email-based linking fails. |
| **Trusted service token format** | 1b, 2a | What does the token that AgentCafe sends to HM's backend look like? How does it carry the human identifier? |
