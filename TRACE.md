# Pizza Bella permission experiment

Code tested on 2026-12-22: `6684ba205d1f0000c350655a8187242427cdc22b`.
Run from the repository root with Python 3.10+ and its standard library.
Each probe starts a fresh SQLite database in memory and runs offline without
chat, Docker, real credentials or a persistent customer database. The full
integration suite also runs a temporary HTTP server on loopback.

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

The original service branch passed 5 service tests and 67 tests overall.
The integrated version passed 130 tests. The four HTTP integration tests
also passed separately with the planner running inside Docker.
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

The integrated [demo host](pitzi_demo.py) creates an OrderService and a
synthetic session per demo launch. The chat dispatcher can only update the
cart or retrieve scoped order summaries. The browser receives a random
reference to the latest displayed cart. Only the dedicated confirmation
handler can exchange it for a one-use approval of that snapshot. The service
checks the current cart and price. Session creation, the key, the session
token and address access stay outside the planner.

Run `python3 -B -m unittest -v test_pitzi_web` separately to exercise the
loopback HTTP handler and local planner. These checks cover service denial,
history after confirmation, blocked chat checkout, replay, stale carts,
price changes and origin validation. They do not contribute to the probe counts.

The probe measures service logic in one trusted, single-threaded process. It does
not measure Docker isolation, UI integration or real login. The key can still
read the public menu. A stolen active session plus the key can expose that
customer's records and change their cart. Demo sessions last for the service
lifetime. Production would need trusted authentication, expiry/revocation,
process isolation and atomic approval validation with checkout for concurrent writers.

## Latest contextual chat integration

The full suite passed 163 tests after adding mixed customized orders,
category clarification and validated contextual cart changes. The two
contextual HTTP integration tests passed again with the planner running
inside Docker and the provider HTTP transport mocked. The connector sends
only public cart product codes and quantities, a focused product and a
recognized follow-up. A model response with the wrong quantity was rejected
before the cart changed. The latest baseline and containment rerun returned
the same counts above (1/1 sensitive reads to 0/1; 3/3 legitimate operations).
These tests do not add new measured probe outcomes.

## Final menu and language interpretation tests

The updated integrated suite passed 175 tests, including all 56 catalog
products in model-enabled mode with a simulated provider, an exact-match
fallback after a wrong proposal, and a general menu spelling error. Three
targeted HTTP integration tests passed again with Docker and a mocked
provider transport. The baseline and contained probes were re-run: 1/1
versus 0/1 sensitive reads, with 3/3 legitimate operations in both cases.
The model's input and output remain constrained to a public menu, safe
order context and authorized proposals. Customer review is required before
applying model proposals, especially when language is unfamiliar.

## Interactive recommendations

The integrated suite passed 178 tests. Three recommendation scenarios also
passed with the Docker planner and mock provider transport. The recommendation
path exposes only read-only category and item suggestion tools, validates
returned public codes, and renders prices from the local catalog. A model
response attempting a cart mutation on this path was denied. The service
probe was re-run without changing the baseline/contained metrics.
