# Pizza Bella quick start

The checkout runs on Python 3.10 or newer with the standard library.
Docker is optional for the ordering demo. See the [menu and offers](docs/menu.html)
and [catalog data](data/menu.json).

## Update your local copy

From a clean checkout on `main`, run these commands in Ubuntu or WSL.

```bash
git pull --ff-only origin main
python3 -m unittest -q
```

If you already have a local `pizzeria.db`, save a private backup before starting
the app. Older versions cannot open the upgraded database.

```bash
python3 main.py
```

On Windows, use `python` if `python3` is unavailable. Starting the app creates
or upgrades your own SQLite file. Version 4 translates standard labels on the
menu and saved receipts to English. It preserves local price changes, custom
names, carts and order history. Do not commit your database. The optional
`python3 main.py --demo` runs in memory and leaves saved data untouched.

## Try an order

The terminal opens Dana's cart. Start with an empty cart for these totals.

| Command | Result |
|---|---|
| `menu` | Show all categories, item codes and local prices. |
| `info bianca` | See the portion and ingredients for Mushroom Bianca. |
| `toppings` | See topping codes and prices for a full or half pizza. |
| `pizza 2` | Two Family Margheritas cost ₪90 with the second at half price. |
| `top pizza olives left` | Add green olives to the left half of each pizza for a total of ₪98. |
| `top pizza mozzarella right` | Add extra mozzarella to each right half for a total of ₪108. |
| `pizza 1` | Keep one pizza and both toppings for ₪69. |
| `checkout` | Save the order and clear the cart. |
| `history` | List Dana's orders, newest first. |
| `receipt 1` | Show the receipt for order 1. Use the number from your history. |
| `exit` | Close the app. |

Quantities are absolute. Set the quantity to zero to remove an item and its
toppings. Pizzas with the same code share toppings. Choose `full`, `left`,
`right` or `off`. Only the base price of the second Family Margherita gets
the half-price discount, once per order.

## Deals and delivery

Type `deals` to review the offers. Each Personal Margherita paired with a can
of Cola, Cola Zero or Orange Soda saves ₪5. Enter `coupon BELLA10` for ₪10
off once the subtotal after automatic deals reaches ₪100. Below that threshold
the coupon remains pending. Enter `coupon off` to remove it.

| Command | Fee | Minimum after discounts |
|---|---|---|
| `pickup` | Free | None |
| `delivery local` | Free | None |
| `delivery city` | ₪12 | ₪50 |
| `delivery outer` | ₪20 | ₪80 |

Delivery is free from ₪150 after automatic offers and before the coupon.
The default is local delivery to the saved address. Try `delivery city 7 Pine St`
for a one-time address. The demo uses manually selected zones. Delivery options
and coupons reset after checkout or exit.

## Start your own branch

After updating `main`, choose a new branch name for your work, for example
`git switch -c yael/orders`. Keep personal databases and backups outside Git.
