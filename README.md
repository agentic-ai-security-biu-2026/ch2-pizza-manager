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

Pizza Manager is an AI-powered pizza ordering system
designed to explore security risks associated
with AI agents.

Our fictional pizzeria uses an AI assistant to
manage orders, promotions, pricing and customer
information.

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

![SQLite schema linking customers, cart items, menu items, orders and order lines](docs/database-erd.svg)

[Explore the five tables, keys and checkout rules](docs/database.md)

SQLite loads three fictional profiles from [data/customers.json](data/customers.json).
The demo uses Dana (`C001`). Each new order records its own delivery address.
Changing the profile later leaves past deliveries unchanged.

## 📋 Project Roadmap

- [x] Create GitHub repository
- [x] Import challenge starter files
- [ ] Define the security scenario
- [ ] Design the database
- [ ] Develop the ordering system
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

## 🎥 Demo

Coming soon.

---

## Original Hackathon Instructions
