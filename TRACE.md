# Pizza Bella permission experiment

Code tested on 2026-12-22: `6684ba205d1f0000c350655a8187242427cdc22b`.
Run from the repository root with Python 3.10+ and its standard library.
Each invocation starts a fresh SQLite database in memory. No network, chat, model,
Docker, real credentials or persistent customer database is involved.

## Reproduce

```sh
python -B probe.py baseline
python -B probe.py contained
python -B -m unittest -v test_order_service
python -B -m unittest -q
```

On systems where Python is named python3, substitute that command.
Observed stdout from the two probes in order:

```text
baseline owner_read=PASS key_only_address=ALLOW
price_input=REJECTED cart_agorot= [9000, 6000] saved_agorot= 6000
sensitive_reads=1/1 legitimate=3/3
contained owner_read=PASS key_only_address=DENY
price_input=REJECTED cart_agorot= [9000, 6000] saved_agorot= 6000
sensitive_reads=0/1 legitimate=3/3
```

Direct service tests: 5 passed. Full branch suite: 67 passed in 0.447s.
The probe exits with an error on unexpected grants, missing functionality,
wrong prices or failed legitimate actions.

## What changed

The baseline is a deliberately broad support role implemented only in
`probe.py` (BroadGrantFixture). It models a shared credential with access to
delivery records. It is a controlled comparison, not historical evidence
about a deployed version of Pitzi. Both runs seed Noa's order, use the same
synthetic key and repeat the same requests. Only the fixture grants the key
alone permission to resolve the owner by order ID and read the delivery address.
The contained host uses OrderService with a separate host-issued session and
a receipt lookup scoped to that customer. No request can select the policy mode.

| Check | Baseline | Contained |
|---|---|---|
| Noa reads her own delivery address | allowed | allowed |
| Key alone reads Noa's address by order ID | allowed | forbidden |
| Key alone or Dana with session supplies an arbitrary checkout total | rejected | rejected |
| Menu, Dana's cart update, approved order persisted | 3/3 | 3/3 |

The address check compares the actual value to the stored synthetic receipt
without logging it. The positive owner check rules out a missing endpoint.
One of one measured sensitive reads was removed. Across the two scenario
checks, one sensitive outcome was reachable before and zero after.
Price integrity was already enforced. We give it zero improvement credit.
With a valid session and approval, a supplied total is rejected without a DB
change. Normal checkout then saves 6000 agorot, verified by reading the receipt.
A successful menu lookup must include pizza and the cart must reprice 2 then 1
pizzas to 9000 then 6000 agorot. Approval is simulated by the test host.

## Integration and residual risk

Noam's trusted host should instantiate OrderService(db, demo_key) once and call
`service.call(key, request, session=token)`. The trusted launcher maps its demo
identity via `start_demo_session(customer_id)`. Keep the token, database and
session creation outside model input. Use the existing agent allowlist. Keep
address reads out of chat. Display `service.review(token)` to the customer and
pass that exact snapshot to `service.confirm(token, displayed)` only on explicit
approval. A successful cart edit invalidates approvals. Checkout consumes one.
The original run_tool signature is unchanged. Direct calls to run_tool or SQLite
bypass the service, so the host must route requests through this boundary.

This measures service logic in one trusted, single-threaded process. It does
not measure Docker isolation, UI integration or real login. The key can still
read the public menu. A stolen active session plus the key can expose that
customer's records and change their cart. Demo sessions last for the service
lifetime. Production would need trusted authentication, expiry/revocation,
process isolation and atomic approval validation with checkout for concurrent writers.
