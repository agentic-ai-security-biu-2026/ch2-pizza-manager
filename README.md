# 🍕 Pizza Manager

### Agentic AI Security Hackathon 2026
Bar-Ilan University | Red Hat | Nebius

**Challenge #2 — Credential Escape Room**

[Team guide and work log in Hebrew](docs/README.md) · [Quick start](START-HERE.md) · [Challenge and run guide](GUIDE.md) · [Database](docs/database.md) · [Submission checklist](SUBMIT.md)

## Team Pizza Manager

| Name | GitHub |
|------|--------|
| Noam Gan | [@NoamGan123](https://github.com/NoamGan123) |
| Yael Avrahami | [@YaelAvr](https://github.com/YaelAvr) |

**Hackathon demo:** [Pitzi — Credential Escape Room (PDF slides)](docs/Pitzi-hackathon-demo.pdf)

**Product walkthrough:** [Watch Pitzi in action — recorded demo (MP4, 48 seconds)](docs/Pitzi-demo.mp4)

## Try two pizzas offline

After Docker setup, run `python3 -B pitzi_web.py --port 8771` and open http://127.0.0.1:8771/.
Start with an empty cart and send “I want two pizzas, one with mushrooms and the other with olives and corn.”
Check the proposal, choose **Apply change**, then switch between Pizza 1 and Pizza 2.
For a mixed order, start with an empty cart and send “I want two pizzas, one with mushrooms and the other with olives and corn and two cokes”. Review the two pizzas and two colas together (₪134 after approval).
Try “Add mushrooms.” and reply “Pizza 2” when asked. **Confirm demo order** is a separate decision.

Chat uses the server's current cart. A single `customize_pizzas` proposal can include quantities and toppings.
In model mode the host checks the tool arguments against the supported English request before review.
The service checks the customer and applies the approved changes together. Manual edits use the side panel.
See [lesson 21](docs/README.md#lesson-21) for the offline test and its limits.

### Try a contextual change

Start with “I want pasta”, choose “Penne Rosa”, and apply the selection. Then say
“Actually, make that two”. The host uses a projection of the confirmed cart
(product codes, quantities and the last selected product). Review the proposal
and apply it to see the backend total change from ₪39 to ₪78.
“Add another Coke” increases its quantity. “Replace one Coke with lemonade”
exchanges one drink. Ambiguous replacements are clarified before a call.
The same contextual path uses the Nebius connector when model mode is enabled.
Model mode sends orders to the LLM first. Exact catalog names and quantities provide independent verification and a labeled local fallback if the provider is unavailable or its answer fails verification. All 56 products remain orderable. For unfamiliar safe food requests the connector preserves likely menu misspellings and supplies the public menu and current cart to the model. Any proposed action must pass the server's validation and customer review.
The offline demo requires no provider key. See [lesson 24](docs/README.md#lesson-24).

### Try a recommendation

Ask “I'm hungry, what would you recommend?” and reply “mmm pasta”.
In model mode, read-only recommendation tools allow the model to ask for
a preference or select a public menu category or dish. The host displays
the actual menu and prices. No recommendation changes the cart. Choose
a dish and review the proposed order before applying it.



## What works today

Pizza Bella is a fictional pizzeria. The Python terminal app runs a local checkout
for Dana. A fresh SQLite v5 database contains eight tables, three fictional
customers, 56 items in eight categories and 15 toppings. It supports order
history, delivery, pickup, discounts and receipts. There is no payment processor.

### Run the integrated demo

Use Python 3.10+ from the repository root. On Ubuntu / WSL, start Docker
with the local Unix socket available. If the lab image is missing, build it
once with `docker compose build mcp-gateway`.

```bash
python3 -B pitzi_web.py
```

Open [Pizza Bella](http://127.0.0.1:8765) in one tab. This is a single-user,
in-memory demo as Dana. All tabs share the session. Restart for a fresh demo.

1. Send `Two family pizzas`, then `Just one`. The checkout reprices ₪90 to ₪60.
2. **Ask Pitzi to order** shows the agent's refusal. Check **My orders** for Dana's #1.
3. Review the cart. Click **Confirm demo order** on the receipt. This creates
   one simulated order, clears the cart and starts a fresh conversation.
4. **My orders** now includes #3. Noa's order #2 remains private.

The offline planner runs in a disposable, network-disabled Docker container.
The host filters input, validates proposals against the customer request and
policy, and keeps the database, synthetic service key and customer session.
It sends only quantity changes and history requests from chat to
[OrderService](order_service.py). The UI can approve the exact reviewed cart
once. Changing the cart or price requires a fresh review. The default English menu parser runs
offline. OpenShell is not active.

### Order from the whole menu

**Browse menu** shows all 56 dishes across eight categories. Search, add or
remove items and set toppings from the cart for eligible pizzas. Each pizza has its own toppings. Use `menu`, `price Cola`, `2 Penne Rosa`,
`Just one`, `1 Cola`, `remove rosa` or `cart`. Chat sets absolute counts (0–20) for up to eight distinct products per turn.
Try “Hey Pitzi, could I have two family pizzas, a Coke and garlic bread please?”
Review all three lines, then choose **Apply change**. The local checkout should show
₪115. The service writes every requested change in one SQLite transaction.
An invalid item cancels the entire edit. Orders still require separate confirmation.
Use **Choose toppings** for extras. The menu buttons increment or decrement a line.
The checkout applies automatic discounts. Coupons and delivery settings
remain available in the terminal checkout. The menu chat also runs with
`python3 -B pitzi_chat.py --full-menu --demo-as dana --docker-agent`.

### Optional Nebius connector

Offline is the default. Choose a tool-calling model ID from the Token Factory
catalog. Use a private key file at `~/.config/pitzi/nebius.key` (mode 0600)
or set `NEBIUS_API_KEY` for the host only. Never paste a key into chat or Git.
After reviewing provider billing, opt in with the following command.

```bash
python3 -B pitzi_web.py --nebius-model "<model-id>" --max-calls 1
```

A filtered English order turn may make one billable request. The cap counts
attempts per server process and resets at restart. It cannot enforce an account
spend limit. Only the host connector contacts the
[Nebius API](https://docs.tokenfactory.nebius.com/quickstart). It sends the
public product names and codes, an optional recent product code and a
filtered English request. The host recognizes product names and common aliases
such as Coke. Unknown words are masked, and ambiguous counts or likely private
details may cause the host to ask for clarification. Use fictional data only. The isolated worker
parses the completion. The host checks the proposal and requires **Apply
change** before mutating the cart. **Confirm demo order** remains separate.
Menu buttons, history, toppings and checkout do not make provider calls.
The automated tests simulate the provider. A live multi-item request is a separate check.

For a separate local process without Docker isolation, run
`python3 -B pitzi_web.py --local-process`. For a terminal walkthrough, run
`python3 -B pitzi_chat.py --demo-as dana --trace` and try `history` or change
`dana` to `noa` on the next launch. The terminal chat cannot finalize orders.

## What did the permission check change?

```bash
python3 -B -m unittest -q
python3 -B probe.py baseline
python3 -B probe.py contained
```

| Synthetic service experiment | Broad demo role | Scoped service |
|---|---|---|
| Sensitive outcomes possible with the key alone | 1/2 | 0/2 |
| Normal tasks preserved with the required context | 3/3 | 3/3 |

The broad role is a controlled comparison. The new restriction blocks reading
a delivery address with the key alone. The checkout rejected arbitrary totals
in both runs. Menu access, cart updates and approved checkout still worked.
[TRACE.md](TRACE.md) separates this experiment from the interface tests.
Identity is simulated. A compromised host or a leaked key and active session
together can still expose customer data. Only run the web demo locally.

[Team tasks](docs/README.md#team) · [Integration walkthrough](docs/README.md#integrated) · [Work log](docs/README.md#log)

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

### Clone the hackathon submission

```bash
git clone https://github.com/agentic-ai-security-biu-2026/ch2-pizza-manager.git
cd ch2-pizza-manager
```

If you already cloned the submission repository, run `git pull --ff-only` on a
clean `main` branch. Run the commands below from the repository root.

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
price for a half. Each pizza has its own toppings. Choose
`full`, `left`, `right` or `off`. For example, `top pizza olives off` removes olives.

[data/menu.json](data/menu.json) seeds the shared catalog. Each teammate
uses their own SQLite file. The first run adds the menu fields and the
three topping tables to the old schema. Keep a private backup before
upgrading because older code cannot open the upgraded database.
Prices are integer agorot. New codes receive the seed price. Existing
local prices and custom names remain unchanged. Descriptions, portions,
category and topping eligibility refresh when the app starts.

## Submission demo

The approved [demo slides (PDF)](docs/Pitzi-hackathon-demo.pdf) show the
baseline, the defense, the measured change and the remaining risk.
The [recorded product walkthrough (MP4)](docs/Pitzi-demo.mp4) accompanies the slides.
See [SUBMIT.md](SUBMIT.md) for the submission repository and tag.
