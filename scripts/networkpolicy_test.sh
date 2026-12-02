#!/usr/bin/env bash
# NetworkPolicy test (guide 9.3): a non-M5 pod must NOT reach the internet; M5 must.
# Also checks that a pod that should not talk to Postgres cannot. Prints PASS/FAIL per check
# (save the output as the report screenshot) and exits 1 on any failure.
set -uo pipefail
NS=idea-validator
fail=0

probe() { # deploy url -> prints HTTP status, or the error type
  kubectl -n $NS exec "deploy/$1" -- python -c "
import socket, sys, urllib.request
try:
    print(urllib.request.urlopen(sys.argv[1], timeout=6).status)
except Exception as e:
    print(type(e).__name__)
" "$2" 2>/dev/null | tr -d '\r'
}

tcp() { # deploy host port -> open | blocked
  kubectl -n $NS exec "deploy/$1" -- python -c "
import socket, sys
s = socket.socket(); s.settimeout(4)
try:
    s.connect((sys.argv[1], int(sys.argv[2]))); print('open')
except Exception:
    print('blocked')
" "$2" "$3" 2>/dev/null | tr -d '\r'
}

check() { # description expected actual
  if [ "$3" = "$2" ] || { [ "$2" = "error" ] && ! [[ "$3" =~ ^[0-9]+$ ]]; }; then
    echo "PASS  $1  ($3)"
  else
    echo "FAIL  $1  (expected $2, got $3)"; fail=1
  fi
}

echo "NetworkPolicy test, namespace $NS, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
kubectl -n $NS get networkpolicy
echo
check "kb (not M5) -> https://example.com is blocked"      error "$(probe kb https://example.com)"
check "gateway (not M5) -> https://example.com is blocked" error "$(probe gateway https://example.com)"
check "tools (M5) -> https://example.com is allowed"       200   "$(probe tools https://example.com)"
check "tools (M5) -> cluster-internal postgres:5432 is blocked" blocked "$(tcp tools postgres 5432)"
check "gateway -> postgres:5432 is blocked (only profile/kb may connect)" blocked "$(tcp gateway postgres 5432)"
check "profile -> postgres:5432 is allowed"                open  "$(tcp profile postgres 5432)"
check "gateway -> profile:8000 (in-namespace) is allowed"  open  "$(tcp gateway profile 8000)"
exit $fail
