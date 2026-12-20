# 🍕 Pizza Manager

### Agentic AI Security Hackathon 2026
Bar-Ilan University | Red Hat | Nebius

**Challenge #2 — Credential Escape Room**

## 👩‍💻 Our Team

| Name | GitHub |
|------|--------|
| Noam Gan | @NoamGan123 |
| Yael Avrahami | @YaelAvr |
| Eden | TBD |

## 📖 About the Project

Pizza Bella is a fictional pizzeria with a local SQLite checkout and an English
[menu](docs/menu.html). We plan to connect Pitzi, an ordering assistant,
to study what its credentials can access.

## 🎯 Project Goal

Our goal is to investigate the potential impact
of compromised AI agent credentials and minimize
the resulting blast radius while maintaining
normal business operations.

## 🍕 Planned Features

- AI-powered ordering assistant
- Interactive pizza menu
- Shopping cart management
- Automatic price calculation
- Discounts and special offers
- Customer and delivery management
- Simulated payment processing

## 🛡️ Security Objectives

- Protect sensitive customer information
- Prevent unauthorized price modifications
- Enforce discount and promotion rules
- Restrict access to sensitive operations
- Apply the principle of least privilege
- Reduce the impact of compromised credentials

## 🛠️ Planned Technologies

| Technology | Purpose |
|------------|---------|
| Python | Backend development |
| SQLite | Database management |
| Docker / Podman | Local environment |
| GitHub | Version control and collaboration |
| Nebius Token Factory | Optional AI integration |

## 🗄️ Database Design

[Explore the eight tables, keys and checkout rules](docs/database.md)

SQLite loads three fictional profiles from [data/customers.json](data/customers.json).
The demo uses Dana (`C001`). Each new order records its own delivery address.
Changing the profile later leaves past deliveries unchanged.

## 📋 Project Roadmap

- [x] Create GitHub repository
- [x] Import challenge starter files
- [x] Define the security scenario
- [x] Design the database
- [x] Develop the local ordering system
- [ ] Implement the AI agent
- [ ] Measure baseline permissions
- [ ] Implement security controls
- [ ] Evaluate security improvements
- [ ] Prepare the final demo

## 📊 Security Evaluation

We will compare permitted operations before
and after implementing security controls.

Our evaluation will focus on:

- Reduction of unauthorized permissions
- Protection of customer privacy
- Pricing integrity
- Preservation of legitimate operations
- Remaining security risks

All experiments will use synthetic data
in a controlled local environment.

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

This checks configuration only. The ordering demo runs independently of
Docker. Keep local `.env` files and `pizzeria.db` out of Git.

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

## 🎥 Demo

Coming soon.

---

## Original Hackathon Instructions
