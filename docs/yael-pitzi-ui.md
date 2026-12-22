# Pizza Bella | Yael's pizza studio

Branch `yael/pitzi-ui` based on Noam's `c6f71e9`. All styles, SVG artwork and
behavior are embedded in `pitzi.html`. No external assets or model credentials.

## Run the demo

From the repository root, run `python -B pitzi_web.py --local-process --port 8770`.
Open http://127.0.0.1:8770/ in one tab. Use python3 if appropriate. The server
reads the HTML at startup. Restart it after edits. Each launch has a fresh
in-memory cart. On a configured Linux Docker host omit --local-process.

1. Type `I want a family pizza`, then send these messages one at a time:
   `Add olives on the left`, `Add mushrooms on the right`, `Add corn everywhere`.
   The preview follows the server cart. Try `Move olives to the right` and
   `Remove the olives`. Open **Choose toppings** below the preview to edit extras
   on that pizza. Both input methods share the server's /topping route.
   Only chat adds or removes dishes and changes quantities.
2. Type `Make it two pizzas`. Switch between Pizza 1 and Pizza 2.
   Each has independent toppings. Try `Add mushrooms to the right of pizza 2`.
   When asked which pizza, reply `Pizza 1` or `2`.
3. Send `1 Greek Pizza`. Tabs select which existing pizza to view and customize. With multiple pizza
   types name the target, e.g. `Add olives on the left for Greek Pizza`.
   Try `1 Cola` and `1 Penne Rosa` for a mixed cart.
4. New chat keeps the cart. Confirm demo order is a separate human action.
   Apply change only applies a pending suggestion.

## How it works

The composer recognizes a limited set of English topping commands locally
and sends the pizza code, topping code, side and one-based unit to the existing /topping route.
Other messages use /chat. No LLM parses the topping commands. The service
validates the change. The preview never edits the cart.
After each server response receiptLines calls preview. cart.menu controls
eligibility and cart.lines supplies quantities and extras. Each ingredient
uses a reproducible seed and three rings of positions. Circular and half-disc
SVG clips enforce the crust and left/right boundaries. Off removes the extra
layer. Specialty recipes are illustrative mappings from menu descriptions.
Included ingredients stay on the base even when an extra is removed.
The client formats amounts in agorot from the server and never sets a price.
Reduced motion disables the entry and topping effects.

## Verification on Windows

Edge headless with the real loopback handler, local planner and temporary SQLite.
Checked the three-way chat combination
(7600 agorot), stable placement, switching sides, removal,
quantity, two pizza types, pasta and cola, chat reset, receipt matching
the reviewed amount, empty cart and removing the pizza. Inspected desktop and
390 px viewport screenshots. No Docker isolation or live Nebius calls tested.
Run the project suite using `python -B -m unittest -q`.

## Individual pizzas and SQLite v5

The displayed pizza numbers span the current cart. The service checks the
unit within the requested product and session. Each extra belongs to one
unit. The second family pizza receives the base discount once; extras stay
full price. Two family pizzas with half olives on #1 and full corn on #2
cost 6400 + 3800 = 10200 agorot. The server supplies unit_totals.
Reducing a quantity drops the last units and their extras. New units start
plain. Changes invalidate approval. The CLI accepts `top pizza olives left 2`.
Omitting the unit in the CLI applies the change to all current pizzas of that type.

The web demo uses memory only. Back up an existing local pizzeria.db before
opening it with main.py. The v5 migration copies legacy shared toppings to
each existing unit in carts and receipts, retaining historical charges.
Older code cannot open a v5 database. No model code changed.
