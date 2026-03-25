#!/usr/bin/env bash
set -euo pipefail

BASE="https://memory.agentcafe.io"
EMAIL="jeremyhancock975@gmail.com"
PASS=0
FAIL=0

green() { printf '\033[32m✓ %s\033[0m\n' "$1"; PASS=$((PASS+1)); }
red()   { printf '\033[31m✗ %s\033[0m\n' "$1"; FAIL=$((FAIL+1)); }
bold()  { printf '\033[1m%s\033[0m\n' "$1"; }
check() {
  # usage: check "label" <actual> <expected>
  if [ "$2" = "$3" ]; then green "$1"; else red "$1 (expected '$3', got '$2')"; fi
}

bold "═══ Human Memory Live Test ═══"
echo ""

# ── 1. Health ──
bold "1. Health"
HEALTH=$(curl -sf "$BASE/health")
STATUS=$(echo "$HEALTH" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
check "GET /health returns ok" "$STATUS" "ok"
echo "   $HEALTH" | python3 -m json.tool
echo ""

# ── 2. Bootstrap ──
bold "2. Bootstrap"
BOOT=$(curl -sf "$BASE/bootstrap")
BOOT_HAS_PROMPT=$(echo "$BOOT" | python3 -c "import sys,json; d=json.load(sys.stdin); print('yes' if d.get('prompt') else 'no')")
check "GET /bootstrap returns prompt" "$BOOT_HAS_PROMPT" "yes"
echo ""

# ── 3. MCP Discovery ──
bold "3. MCP Discovery"
MCP_DISC=$(curl -sf "$BASE/.well-known/mcp.json")
check "GET /.well-known/mcp.json returns JSON" "$(echo "$MCP_DISC" | python3 -c "import sys,json; json.load(sys.stdin); print('ok')")" "ok"
echo ""

# ── 4. Login (triggers magic link email) ──
bold "4. Login — sending magic link to $EMAIL"
LOGIN_RESP=$(curl -sf -X POST "$BASE/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\": \"$EMAIL\"}")
echo "   $LOGIN_RESP" | python3 -m json.tool
LOGIN_STATUS=$(echo "$LOGIN_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))")
check "POST /auth/login accepted" "$LOGIN_STATUS" "magic_link_sent"
echo ""

bold "══ Check your email for the magic link. ══"
echo "Copy the token from the URL (the ?token=... part) and paste it here."
echo ""
read -rp "Token: " MAGIC_TOKEN

if [ -z "$MAGIC_TOKEN" ]; then
  red "No token provided, aborting."
  exit 1
fi

# ── 5. Verify magic link → get session cookie ──
bold "5. Verify magic link"
COOKIE_JAR=$(mktemp)
VERIFY_HTTP=$(curl -s -o /dev/null -w "%{http_code}" -L \
  -c "$COOKIE_JAR" \
  "$BASE/auth/verify?token=$MAGIC_TOKEN")
# Should redirect to dashboard (200 after redirect)
check "GET /auth/verify redirects to dashboard" "$VERIFY_HTTP" "200"
echo ""

# ── 6. Create a PAT with all scopes ──
bold "6. Create PAT (all scopes)"
PAT_RESP=$(curl -sf -X POST "$BASE/api/tokens" \
  -b "$COOKIE_JAR" \
  -H "Content-Type: application/json" \
  -d '{"name": "live-test-pat", "scopes": ["memory:store","memory:retrieve","memory:list","memory:search"], "expires_in_days": 1}')
PAT=$(echo "$PAT_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
PAT_JTI=$(echo "$PAT_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['jti'])")
check "PAT created" "$([ -n "$PAT" ] && echo 'yes' || echo 'no')" "yes"
echo "   JTI: $PAT_JTI"
echo ""

AUTH="Authorization: Bearer $PAT"

# ── 7. Store ──
bold "7. Store"
STORE_RESP=$(curl -sf -X POST "$BASE/memory/store" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"key": "test/live/hello", "value": {"message": "Hello from live test", "timestamp": "2026-03-25"}, "metadata": {"source": "live-test-script"}}')
STORE_STATUS=$(echo "$STORE_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
check "POST /memory/store" "$STORE_STATUS" "stored"
echo "   $STORE_RESP" | python3 -m json.tool
echo ""

# Store a second document for search/list testing
STORE2_RESP=$(curl -sf -X POST "$BASE/memory/store" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"key": "test/live/search-target", "value": {"description": "This document contains the unique word pineapple for search testing"}}')
STORE2_STATUS=$(echo "$STORE2_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
check "POST /memory/store (second doc)" "$STORE2_STATUS" "stored"
echo ""

# ── 8. Retrieve ──
bold "8. Retrieve"
RET_RESP=$(curl -sf -X POST "$BASE/memory/retrieve" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"key": "test/live/hello"}')
RET_FOUND=$(echo "$RET_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['found'])")
check "POST /memory/retrieve (found)" "$RET_FOUND" "True"
echo "   $RET_RESP" | python3 -m json.tool
echo ""

# Retrieve non-existent key — should return found: false, NOT 404
RET_MISS=$(curl -sf -X POST "$BASE/memory/retrieve" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"key": "test/live/does-not-exist"}')
RET_MISS_FOUND=$(echo "$RET_MISS" | python3 -c "import sys,json; print(json.load(sys.stdin)['found'])")
check "POST /memory/retrieve (missing key → found: false)" "$RET_MISS_FOUND" "False"
echo ""

# ── 9. List ──
bold "9. List"
LIST_RESP=$(curl -sf -X POST "$BASE/memory/list" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"prefix": "test/live/"}')
LIST_COUNT=$(echo "$LIST_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['total_count'])")
check "POST /memory/list (prefix test/live/) returns ≥2" "$([ "$LIST_COUNT" -ge 2 ] && echo 'yes' || echo 'no')" "yes"
echo "   total_count: $LIST_COUNT"
echo ""

# ── 10. Search ──
bold "10. Search"
SEARCH_RESP=$(curl -sf -X POST "$BASE/memory/search" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"query": "pineapple"}')
SEARCH_COUNT=$(echo "$SEARCH_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['total_results'])")
check "POST /memory/search (pineapple) finds ≥1" "$([ "$SEARCH_COUNT" -ge 1 ] && echo 'yes' || echo 'no')" "yes"
echo "   $SEARCH_RESP" | python3 -m json.tool
echo ""

# ── 11. Briefing ──
bold "11. Briefing"
BRIEF_RESP=$(curl -sf -X POST "$BASE/memory/briefing" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{}')
BRIEF_DOCS=$(echo "$BRIEF_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['total_documents'])")
check "POST /memory/briefing returns total_documents ≥2" "$([ "$BRIEF_DOCS" -ge 2 ] && echo 'yes' || echo 'no')" "yes"
echo "   $BRIEF_RESP" | python3 -m json.tool
echo ""

# ── 12. MCP ──
bold "12. MCP"
MCP_INIT=$(curl -sf -X POST "$BASE/mcp" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"live-test","version":"1.0"}}}')
check "POST /mcp initialize" "$(echo "$MCP_INIT" | python3 -c "import sys,json; print('ok' if json.load(sys.stdin).get('result') else 'fail')")" "ok"

MCP_TOOLS=$(curl -sf -X POST "$BASE/mcp" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}')
TOOL_COUNT=$(echo "$MCP_TOOLS" | python3 -c "import sys,json; print(len(json.load(sys.stdin)['result']['tools']))")
check "POST /mcp tools/list returns 5 tools" "$TOOL_COUNT" "5"

MCP_RETRIEVE=$(curl -sf -X POST "$BASE/mcp" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"human_memory_retrieve","arguments":{"key":"test/live/hello"}}}')
check "POST /mcp tools/call retrieve" "$(echo "$MCP_RETRIEVE" | python3 -c "import sys,json; print('ok' if json.load(sys.stdin).get('result') else 'fail')")" "ok"
echo ""

# ── 13. Scope enforcement ──
bold "13. Scope enforcement"
# Create a read-only PAT
RO_PAT_RESP=$(curl -sf -X POST "$BASE/api/tokens" \
  -b "$COOKIE_JAR" \
  -H "Content-Type: application/json" \
  -d '{"name": "live-test-readonly", "scopes": ["memory:retrieve"], "expires_in_days": 1}')
RO_PAT=$(echo "$RO_PAT_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
RO_JTI=$(echo "$RO_PAT_RESP" | python3 -c "import sys,json; print(json.load(sys.stdin)['jti'])")

# Try to store with read-only PAT — should fail
SCOPE_RESP=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/memory/store" \
  -H "Authorization: Bearer $RO_PAT" -H "Content-Type: application/json" \
  -d '{"key": "test/live/should-fail", "value": {"nope": true}}')
check "Store with retrieve-only PAT rejected (403)" "$SCOPE_RESP" "403"
echo ""

# ── 14. Revoke PATs ──
bold "14. Cleanup — revoking test PATs"
curl -sf -X POST "$BASE/api/tokens/$PAT_JTI/revoke" -b "$COOKIE_JAR" > /dev/null
green "Revoked live-test-pat ($PAT_JTI)"
curl -sf -X POST "$BASE/api/tokens/$RO_JTI/revoke" -b "$COOKIE_JAR" > /dev/null
green "Revoked live-test-readonly ($RO_JTI)"

# Verify revoked token is rejected
REVOKED_RESP=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/memory/retrieve" \
  -H "$AUTH" -H "Content-Type: application/json" \
  -d '{"key": "test/live/hello"}')
check "Revoked PAT rejected (401)" "$REVOKED_RESP" "401"
echo ""

# ── Cleanup cookie jar ──
rm -f "$COOKIE_JAR"

# ── Summary ──
echo ""
bold "═══ Results: $PASS passed, $FAIL failed ═══"
[ "$FAIL" -eq 0 ] && green "All tests passed!" || red "Some tests failed."
exit "$FAIL"
