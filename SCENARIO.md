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

The security evaluation focuses on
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


## 7. Implemented service controls

The offline order service checks a synthetic Pitzi key and resolves customer
identity from a separate host-created demo session. Customer identity in tool
arguments is rejected. Order summaries expose only IDs and totals. Delivery
address lookup checks receipt ownership. The trusted demo host approves a
specific cart and total once. The checkout path recomputes its own price.
No model or chat-side checks participate in this experiment.

## 8. Measured results

| Outcome | Broad support fixture | Scoped service |
|---|---|---|
| Sensitive outcomes reachable with key alone | 1/2 | 0/2 |
| Read another customer's delivery address | yes | no |
| Set an arbitrary checkout total | no | no |
| Menu, cart update and approved checkout | 3/3 | 3/3 |
| Saved price after reducing two family pizzas to one | 6000 agorot | 6000 agorot |

The only measured reduction is the address read (1/1 to 0/1). The comparison
uses a synthetic broad role. Price integrity is an existing invariant verified
against a working checkout. See [TRACE.md](TRACE.md) for commands, evidence,
and limitations. The demo assumes a trusted host and simulated identity.
An exposed session alongside the key still grants access as that customer.
The offline chat and local UI use the scoped service. Real authentication remains future work.
