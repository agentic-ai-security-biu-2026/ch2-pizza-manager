# 🍕 Pizza Manager

### Agentic AI Security Hackathon 2026
Bar-Ilan University | Red Hat | Nebius

**Challenge #2 — Credential Escape Room**

[Team guide and work log in Hebrew](docs/README.md) · [Quick start](START-HERE.md) · [Database](docs/database.md) · [Submission checklist](SUBMIT.md)

## 👩‍💻 Our Team

| Name | GitHub |
|------|--------|
| Noam Gan | @NoamGan123 |
| Yael Avrahami | @YaelAvr |
| Eden | TBD |

## What works today

Pizza Bella is a fictional pizzeria. The Python terminal app runs a local checkout
for Dana. A fresh SQLite v4 database contains eight tables, three fictional
customers, 56 items in eight categories and 15 toppings. It supports order
history, delivery, pickup, discounts and receipts. There is no payment processor.

**Verified on 20 December 2026 at [`5b44ee9`](https://github.com/NoamGan123/pizza-manager/commit/5b44ee9).**
All 29 checkout tests passed. The demo priced two Family Margheritas at ₪90,
then saved one for ₪60 after Dana changed the quantity. Try it without Docker,
model credentials or a persistent database.

```bash
python3 -m unittest -q
python3 main.py --demo
```

### Try the integrated cart on `main`

```bash
python3 pitzi_chat.py --demo-as dana --trace
```

Type `history`, then `/reset`, then `history` again. Exit with `exit` and run
the same command with `--demo-as noa`. Both send `get_order_history` with
empty arguments. Dana sees order #1 for ₪60 and Noa sees order #2 for ₪90.
The demo creates both orders in memory and leaves `pizzeria.db` alone.

Type `Two family pizzas` and then `Just one`. With `--demo-as`, the chat
calls Yael's `run_tool` to update a temporary SQLite cart and return the
checkout's calculated total. The cart survives `/reset` until you exit.
Without `--demo-as`, the original exercise uses fixed mock replies.
The launcher selects a fictional identity. Authentication is still pending.
The chat uses scripted phrases, runs offline and cannot place orders.

## Next steps after the cart integration

[Noam’s tasks](docs/README.md#noam-next) · [Yael’s tasks](docs/README.md#yael-next) · [Shared checks](docs/README.md#join-next) · [Submission plan](docs/README.md#finish-together)

Start from an up-to-date `main`. The [team guide](docs/README.md#connected-cart)
explains the integration and its three tests. All 59 tests passed locally.

| Owner | Suggested next branch | First check |
|---|---|---|
| Noam | `noam/pitzi-llm` | Test simulated model proposals against the policy without provider calls. |
| Yael | `yael/order-history` | Add `get_order_history` with empty arguments and a separate customer identity. |
| Together | Integration review | Verify both customers and enforce permissions at the service boundary. |

With each change, add a row to your section of the [work log](docs/README.md#log).
Include the reason, files, command, observed result and open questions.
The other teammate should be able to repeat the check before merging.

## Security question

If Pitzi's synthetic service credential were exposed, could it set a final
price or read another customer's address? The checkout already recalculates
prices and checks receipt ownership against a supplied customer ID. The CLI
uses Dana's fixed ID. A service still needs to establish the customer's
identity independently of the agent.

| Metric | Before | After | Target after containment |
|---|---|---|---|
| Sensitive operations permitted with Pitzi's credential alone | Unmeasured | Unmeasured | 0 of 2 |
| Normal tasks preserved with valid customer context | Unmeasured | Unmeasured | 3 of 3 |

The normal tasks are listing the menu, changing the customer's cart and
confirming a valid order. The local tests establish checkout behavior.
A separate experiment must measure permissions before and after containment.
Use synthetic data only. [TRACE.md](TRACE.md) is still a template. Its probe
commands require a service that has not been implemented yet.

## 🗄️ Database Design

[Explore the eight tables, keys and checkout rules](docs/database.md)

SQLite loads three fictional profiles from [data/customers.json](data/customers.json).
The demo uses Dana (`C001`). Each delivery order stores its own address. Pickup stores none.
Changing the profile later leaves past deliveries unchanged.

## 📁 Documentation

- [Scenario](SCENARIO.md)
- [Security Evaluation](TRACE.md)
- [Challenge Guide](GUIDE.md)
- [Submission Checklist](SUBMIT.md)

## 🚀 How to Run

### Update an existing checkout

With a clean working tree on `main`, run `git pull --ff-only origin main`.
Back up your local `pizzeria.db` before starting the new version. Run
`python3 main.py` to upgrade saved menu labels and receipts to English.
The in-memory demo and tests do not upgrade your local database.

### Team setup

Clone `NoamGan123/pizza-manager` once, or run `git pull --ff-only` on a clean
`main` branch. Run the commands below from the `pizza-manager` directory.

The [organizers' lab](lab/README.md) is included as regular files under `lab/`
with its [Apache 2.0 license](lab/LICENSE). No second clone or submodule is
needed. The root `compose.yaml` uses `./lab/openshell/gateway.toml` and
`./lab/mcp-gateway-stub`. An older sibling checkout of `../lab` can stay in place.

The lab uses Docker Desktop with WSL integration on Windows. With Docker
running, check the setup without starting any containers.

```bash
docker version
docker compose version
docker compose config --quiet
```

This checks configuration only. The local ordering demo runs independently of
Docker. Keep local `.env` files and `pizzeria.db` out of Git.

The last lab check on 20 December found both gateways stopped. The MCP stub
had answered a health check but only echoes tool requests. OpenShell 0.1.13
exited because the Docker driver binary was missing. The [challenge guide](GUIDE.md)
allows a local demonstration without a full OpenShell installation. See the
[lab notes](docs/README.md#mcp) before attempting a separate lab setup.

### Local ordering demo

Run these commands from the repository root with Python 3.10 or newer.

```bash
python3 main.py --demo
python3 main.py
python3 -m unittest -v
```

The first command runs Dana's two-pizza example in memory. The second opens
a local cart saved in `pizzeria.db`. The first run upgrades an existing demo database
and keeps its carts and order history. Try `pizza 2`, then `pizza 1`, then
`checkout`. The number after an item sets its quantity. The discount applies once per
order to the second family pizza. Use `exit` to close the demo.
The last command runs the order tests with temporary databases.

### Deals, delivery and order history

[Quick start](START-HERE.md) · [Menu and offers](docs/menu.html)

Run `python3 main.py` and enter `deals` for delivery minimums and current offers.
Use `pickup` or `delivery local`, `delivery city`, `delivery outer` with an optional
one-time address after the zone. The CLI takes a simulated zone without geocoding.
The default is free local delivery to Dana's saved address. Options and coupon reset
after checkout or exit. Unsubmitted items and toppings persist locally.

Each personal pizza paired with a cola, zero or orange can saves ₪5.
`coupon BELLA10` saves ₪10 once from ₪100 after automatic deals. Use
`coupon off` to clear it. City delivery costs ₪12 with a ₪50 minimum.
Outer delivery costs ₪20 with an ₪80 minimum. Minimums use the discounted
subtotal. Delivery is free from ₪150 after automatic deals, before the coupon.

Try `pizza 2`, `cola 1`, `coupon BELLA10`, `delivery city`, `checkout` in an
empty cart. The final price is ₪102. Type `history`, then `receipt 1` using
the order number shown. Old receipts use saved amounts. The local CLI uses
Dana's fixed customer ID. An authenticated API is still pending.

### Explore Pizza Bella

Open [the English menu](docs/menu.html) locally or run `python3 main.py`.
In the checkout, type `menu`, `info bianca` or `toppings` to browse.
Starting with an empty cart, try the following commands.

```text
pizza 2
top pizza olives left
top pizza mozzarella right
cart
pizza 1
checkout
exit
```

Two family pizzas cost ₪90 before extras. Each pizza has ₪4 of olives
and ₪5 of extra mozzarella, so the cart goes from ₪108 to ₪69 when
one pizza remains. Only the second plain family pizza base gets the
50% discount, once per order. Toppings are charged per pizza, with half
price for a half. All pizzas with the same code share toppings. Choose
`full`, `left`, `right` or `off`. For example, `top pizza olives off` removes olives.

[data/menu.json](data/menu.json) seeds the shared catalog. Each teammate
uses their own SQLite file. The first run adds the menu fields and the
three topping tables to the old schema. Keep a private backup before
upgrading because older code cannot open the upgraded database.
Prices are integer agorot. New codes receive the seed price. Existing
local prices and custom names remain unchanged. Descriptions, portions,
category and topping eligibility refresh when the app starts.

## Submission demo

The team still needs to add a public slide or recording link showing the
baseline, the control, the measured change and the remaining risk.
See [SUBMIT.md](SUBMIT.md) for the submission repository and tag.
