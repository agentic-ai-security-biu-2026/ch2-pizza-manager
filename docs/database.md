# Pizza Manager database

The [schema overview](database-erd.svg) and the diagram below describe the five tables that `open_database()` in `orders.py` creates. Green lines in the overview mark the four foreign keys that SQLite enforces.

## Current SQLite schema

In this Mermaid diagram, **PK** means primary key and **FK** means foreign key. A solid line means that the parent's key is part of the child's primary key. For example, an order has its own ID, so its link to a customer is dashed even though SQLite enforces it.

```mermaid
erDiagram
    customers ||--o{ cart_items : owns
    customers ||..o{ orders : places
    menu ||--o{ cart_items : "appears in"
    orders ||--o{ order_items : contains
    menu |o..o{ order_items : "same code without FK"

    customers {
        TEXT customer_id PK
        TEXT full_name
        TEXT phone
        TEXT email
        TEXT default_address
    }
    menu {
        TEXT code PK
        TEXT name
        INTEGER price_agorot "positive"
    }
    cart_items {
        TEXT customer_id PK, FK
        TEXT code PK, FK
        INTEGER quantity "positive"
    }
    orders {
        INTEGER id PK
        TEXT customer_id FK
        INTEGER total_agorot
        TEXT placed_at "defaults to CURRENT_TIMESTAMP"
        TEXT delivery_address "unknown for legacy orders"
    }
    order_items {
        INTEGER order_id PK, FK
        TEXT code PK
        INTEGER quantity
        INTEGER unit_price_agorot
        INTEGER discount_agorot
    }
```

### Reading the relationships

| Parent key | Related column | Meaning |
| --- | --- | --- |
| `customers.customer_id` | `cart_items.customer_id` | A customer can have zero or more cart lines. Each line belongs to one customer. |
| `customers.customer_id` | `orders.customer_id` | A customer can place zero or more orders. Each order belongs to one customer. |
| `menu.code` | `cart_items.code` | Each cart line must match one menu item. A product can appear in many carts. |
| `orders.id` | `order_items.order_id` | Each order line belongs to one order. SQLite allows zero or more lines per order. Checkout requires at least one. |
| `menu.code` | `order_items.code` | An order line stores the product code at checkout. It can match zero or one current menu item. SQLite does not enforce this link. |

Two **PK** labels in one table mark a single composite primary key.

- `cart_items (customer_id, code)` keeps one line per product in a customer's cart. Together these columns link many customers to many menu items.
- `order_items (order_id, code)` keeps one line per product in an order. The same product can appear in many orders.

## Customers and delivery addresses

The demo loads three fictional profiles from [customers.json](../data/customers.json). Phone numbers are text so the leading zero and punctuation survive. Opening the database again adds any missing profiles and preserves edits to existing ones.

| Customer ID | Name | Default address |
| --- | --- | --- |
| C001 | Dana Cohen | 10 Pizza Street |
| C002 | Noa Levi | 20 Pasta Street |
| C003 | Maya Green | 30 Cheese Street |

The command-line demo uses Dana. When she checks out, `checkout()` copies her current `default_address` to `orders.delivery_address`. The Python function also accepts a one-time address, for example `checkout(db, "C001", delivery_address="5 Basil Street")`. Changing Dana's profile later leaves both kinds of delivery history intact.

The first upgrade maps the old `dana`, `noa` and `maya` IDs to `C001`, `C002` and `C003`. Earlier orders keep their IDs, timestamps, prices and items. Their delivery address stays `NULL` because the previous schema did not record it. The upgrade runs in one transaction and rolls back if a customer ID cannot be matched.

A foreign key verifies that a customer exists. The service still needs a separate authorization check before it can share a customer's address.

## How prices work

Amounts are integers in agorot (100 agorot = ₪1). The cart reads current prices from `menu`. Checkout saves the unit price and total discount for each line in `order_items`, records the final total in `orders`, and clears that customer's cart in one transaction.

For example, two ₪60 pizzas cost ₪90 with the second pizza at half price. Removing one before checkout brings the total to ₪60. If the menu later changes to ₪70, the saved order still shows ₪60.
