# Scenario card — Challenge#2 (required)

**Judges expect a team-invented background story and a specific use case** — not a generic “agents with credentials” blurb. Synthetic data only — no real secrets or customer data.

1. **Background story** (who / where / what is at stake):  
2. **Use case** (the concrete workflow you are securing):  
3. **Sector** (pick one): bank / insurer · hospital · government · airline / travel · university · SaaS · other: ________  
4. **Agent that gets compromised** (name + role):  
5. **What credential was stolen** (API key, service account, long-lived JWT, …):  
6. **Assets in blast radius before containment** (list):  
7. **Containment you implemented** (bullets):  
8. **Metric** (e.g. reachable services count, sensitive ops allowed): before ____ → after ____  

---





# 🍕 Pizza Manager - Security Scenario

### Challenge #2 - Credential Escape Room
Agentic AI Security Hackathon 2026

## 1. Background Story

Pizza Bella is a fictional pizzeria that introduces
an AI-powered ordering assistant named Pitzi to
automate customer interactions and manage orders.

Customers can interact with Pitzi to browse the menu,
customize pizzas, modify their shopping carts,
receive promotional offers and place delivery orders.

The restaurant relies on the AI agent to communicate
with several internal services, including order
management, pricing and customer information.

Excessive agent permissions could expose the restaurant
to financial losses and compromise customer privacy.

## 2. Use Case

Our project focuses on securing the pizza ordering
process through two main security scenarios.

### Scenario A - Pricing Integrity

Pizza Bella offers a promotion where customers
receive 50% off their second pizza.

For example:

- Regular pizza price: ₪60
- Two pizzas without a discount: ₪120
- Two pizzas with the promotion: ₪90

If a customer changes their order to a single pizza,
the correct total should return to ₪60.

The system must enforce valid pricing and promotion
rules throughout the entire ordering process.

The AI agent should only manage cart contents,
while an independent pricing service determines
the final order price.

### Scenario B - Customer Data Privacy

The restaurant stores customer information,
including names, delivery addresses and order history.

Each customer should only have access to their
own authorized information.

The system must prevent unauthorized access to
other customers' personal information, even if
the AI agent's credentials are compromised.

## 3. Sector

Food Service, E-Commerce and Delivery Services.

## 4. Agent That Gets Compromised

**Agent Name:** Pitzi

**Role:** AI-powered pizza ordering assistant.

### Responsibilities

- Displaying the restaurant menu.
- Managing shopping cart contents.
- Processing customer requests.
- Displaying calculated order prices.
- Submitting customer orders.
- Providing authorized order information.

### Restricted Operations

- Independently determining final prices.
- Overriding promotion eligibility rules.
- Accessing unrelated customer information.
- Modifying other customers' orders.

## 5. What Credential Was Stolen

We assume that the AI agent's API key used
to communicate with the restaurant's backend
services has been compromised.

The objective is to evaluate the potential impact
of this credential exposure and minimize the
resulting blast radius.

All experiments will be conducted in a controlled
local environment using synthetic credentials,
fictional customers and simulated orders.

## 6. Assets in the Blast Radius Before Containment

The initial security evaluation will focus on
the following assets and potential risks.

### Financial and Pricing Assets

- Order prices.
- Discount eligibility.
- Promotional rules.
- Final order totals.

Potential impact includes financial losses
and incorrect order pricing.

### Customer Information Assets

- Customer names.
- Delivery addresses.
- Order history.
- Private order details.

Potential impact includes unauthorized information
disclosure and customer privacy violations.

## 7. Planned Containment Measures

### 7.1 Independent Pricing Service

- Centralize pricing calculations outside the AI agent.
- Recalculate prices after every cart modification.
- Validate promotion eligibility.
- Verify the final order total before confirmation.

### 7.2 Access Control and Customer Isolation

- Apply the principle of least privilege.
- Restrict the agent's access to authorized operations.
- Verify customer identity independently.
- Enforce order ownership checks.
- Minimize the customer information returned to the agent.

### 7.3 External Security Enforcement

- Enforce authorization rules outside the AI agent.
- Restrict direct access to the database.
- Separate agent responsibilities from backend controls.
- Record security decisions for evaluation.

## 8. Metrics and Evaluation

We will compare the system's behavior before
and after implementing security controls.

The same automated tests will be performed
in both environments.

### Security Metrics

| Metric | Before | After | Target |
|---|---|---|---|
| Sensitive operations allowed with exposed credentials | TBD / 2 | TBD / 2 | 0 / 2 |
| Legitimate operations preserved | TBD / 3 | TBD / 3 | 3 / 3 |
| Final price for one remaining pizza | TBD | TBD | ₪60 |

### Sensitive Operations Evaluated

1. Unauthorized control over the final order price.
2. Unauthorized access to another customer's delivery address.

### Legitimate Operations Evaluated

1. Viewing the menu.
2. Modifying the current customer's shopping cart.
3. Successfully placing a valid customer order.

### Success Criteria

- Reduce the measurable blast radius of compromised credentials.
- Preserve legitimate ordering functionality.
- Maintain correct pricing and promotion rules.
- Protect customer information.
- Demonstrate reproducible security improvements.

Actual measurements, test results and remaining
security risks will be documented in [TRACE.md](TRACE.md).

All evaluation data will be synthetic.
