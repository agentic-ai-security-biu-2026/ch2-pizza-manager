"""Prices are integer agorot. A cart contains one line per menu item."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Topping:
    code: str
    name: str
    side: str
    price: int  # Per pizza, already adjusted for side.
    unit: int = 1


@dataclass(frozen=True)
class CartLine:
    code: str
    name: str
    unit_price: int
    quantity: int
    toppings: tuple[Topping, ...] = ()

    @property
    def discount(self) -> int:
        # Only the second family pizza is half price, once per order.
        if self.code == "pizza" and self.quantity >= 2:
            return self.unit_price // 2
        return 0

    def unit_total(self, unit: int) -> int:
        if not 1 <= unit <= self.quantity:
            raise ValueError("Unknown unit")
        extras = sum(t.price for t in self.toppings if t.unit == unit)
        return self.unit_price + extras - (self.discount if unit == 2 else 0)

    @property
    def total(self) -> int:
        extras = sum(t.price for t in self.toppings)
        return self.quantity * self.unit_price + extras - self.discount


@dataclass(frozen=True)
class Delivery:
    minimum: int
    fee: int


ZONES = {
    "pickup": Delivery(0, 0),
    "local": Delivery(0, 0),
    "city": Delivery(5000, 1200),
    "outer": Delivery(8000, 2000),
}
COUPON = "BELLA10"
COUPON_MINIMUM = 10000
FREE_DELIVERY = 15000


@dataclass(frozen=True)
class Quote:
    food: int  # Includes the family deal and extras, before combo and coupon.
    combo: int
    coupon_discount: int
    delivery_fee: int
    minimum: int

    @property
    def subtotal(self) -> int:
        return self.food - self.combo - self.coupon_discount

    @property
    def total(self) -> int:
        return self.subtotal + self.delivery_fee


def quote(lines: list[CartLine], zone: str = "local", coupon: str | None = None) -> Quote:
    """All amounts come from the cart and shared rules. Recalculate on every change."""
    if zone not in ZONES:
        raise ValueError("Choose pickup, local, city or outer.")
    if coupon is not None and coupon.upper() != COUPON:
        raise ValueError("Unknown coupon.")
    food = sum(line.total for line in lines)
    personal = sum(line.quantity for line in lines if line.code == "personal")
    combo = 0
    for line in lines:
        if line.code in ("cola", "zero", "orange"):
            pairs = min(personal, line.quantity)
            combo += pairs * min(500, line.unit_price)
            personal -= pairs
    discount = 1000 if coupon and food - combo >= COUPON_MINIMUM else 0
    option = ZONES[zone]
    fee = 0 if not lines or food - combo >= FREE_DELIVERY else option.fee
    return Quote(food, combo, discount, fee, option.minimum)


def cart_total(lines: list[CartLine]) -> int:
    return quote(lines).total
