"""Prices are integer agorot. A cart contains one line per menu item."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CartLine:
    code: str
    name: str
    unit_price: int
    quantity: int

    @property
    def discount(self) -> int:
        # Only the second family pizza is half price, once per order.
        if self.code == "pizza" and self.quantity >= 2:
            return self.unit_price // 2
        return 0

    @property
    def total(self) -> int:
        return self.quantity * self.unit_price - self.discount


def cart_total(lines: list[CartLine]) -> int:
    return sum(line.total for line in lines)
