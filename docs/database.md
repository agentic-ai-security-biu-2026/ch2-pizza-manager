# Pizza Manager database

Schema version 4 has eight tables. The diagram below includes toppings.
The [original overview](database-erd.svg) shows the five tables in version 1.

## Current SQLite schema

In this Mermaid diagram, **PK** means primary key and **FK** means foreign key. A solid line means that the parent's key is part of the child's primary key. For example, an order has its own ID, so its link to a customer is dashed even though SQLite enforces it.

```mermaid
erDiagram
    customers ||--o{ cart_items : owns
    customers ||..o{ orders : places
    menu ||--o{ cart_items : "appears in"
    orders ||--o{ order_items : contains
    menu |o..o{ order_items : "same code without FK"

    cart_items ||--o{ cart_toppings : includes
    toppings ||--o{ cart_toppings : prices
    order_items ||--o{ order_toppings : records

    toppings {
        TEXT code PK
        TEXT name
        INTEGER price_agorot "full pizza"
    }
    cart_toppings {
        TEXT customer_id PK, FK
        TEXT code PK, FK
        TEXT topping PK, FK
        TEXT side "full, left or right"
    }
    order_toppings {
        INTEGER order_id PK, FK
        TEXT code PK, FK
        TEXT topping PK
        TEXT name
        TEXT side
        INTEGER unit_price_agorot "per pizza after side adjustment"
    }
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
        TEXT category
        TEXT portion
        TEXT description
        INTEGER can_customize "0 or 1"
        INTEGER position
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
        TEXT delivery_address "null for pickup or unknown address"
        TEXT zone
        INTEGER delivery_fee
        INTEGER combo_discount
        TEXT coupon
        INTEGER coupon_discount
    }
    order_items {
        INTEGER order_id PK, FK
        TEXT code PK
        INTEGER quantity
        INTEGER unit_price_agorot
        INTEGER discount_agorot
        TEXT name "nullable on old orders"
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
| `cart_items (customer_id, code)` | `cart_toppings (customer_id, code)` | Removing a line also removes its toppings. |
| `toppings.code` | `cart_toppings.topping` | The menu provides current topping prices. |
| `order_items (order_id, code)` | `order_toppings (order_id, code)` | Each snapshot belongs to its saved order line. |

Multiple **PK** labels in a table mark one composite primary key.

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


## Toppings and upgrades

Version 2 adds menu metadata and three tables in the same transaction as
the seed update. Custom names and prices are kept. The three original
default item names are updated to the current catalog labels. Past orders have no
topping rows. Deleting a cart line removes its toppings via a composite key.

For each order line multiply the quantity by the sum of the base unit price
and the applicable topping unit prices, then subtract the line discount once.
The order saves each topping name, placement and per-pizza charge at checkout.
The promotion applies to the base price only. Each pizza code has one shared
configuration per customer. To cover both halves with the same topping select
`full`. The catalog supports whole pizzas only for extra toppings.

## Receipts in version 3

Each new order records its zone, delivery fee, combo savings, applied coupon
and coupon savings in addition to the existing total. All amounts are agorot.
Subtract the two order discounts from the sum of discounted lines with extras,
then add delivery. Pickup stores no address. Orders from earlier versions
keep their original totals and addresses with zone `legacy` and zero new charges.
Existing items without a saved name display their product code.

`order_history(db, customer_id)` lists newest orders first without addresses.
`get_receipt(db, customer_id, order_id)` checks the owner before loading details.
The CLI uses Dana. A future API must derive the customer ID from an authenticated
session. There is no network authentication or address-to-zone lookup in this demo.

## English labels in version 4

On first open, databases from versions 2 and 3 use `data/legacy_names.json`
to match the previous default labels by code and name. The migration updates
matching menu, topping and receipt labels in one transaction. Prices, discounts,
quantities, order IDs, addresses and custom names stay intact. Individual
user-entered text retains its original language. New databases use the English
catalog directly. Older app versions cannot open this version of the database.
