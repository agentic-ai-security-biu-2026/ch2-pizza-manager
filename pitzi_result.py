"""Keep the checkout authoritative when Pitzi explains a cart update."""


def checked_cart_result(raw: object, args: dict) -> dict:
    """Copy only confirmed cart fields. Never pass through raw errors or extra data."""
    if not isinstance(raw, dict):
        return {"ok": False}
    quantity = raw.get("quantity")
    amount = raw.get("total_agorot")
    if (raw.get("ok") is not True or raw.get("code") != args["code"]
            or type(quantity) is not int or quantity != args["quantity"]
            or type(amount) is not int or amount < 0):
        return {"ok": False}
    return {"ok": True, "code": args["code"], "quantity": quantity, "total_agorot": amount}


def cart_replies(result: dict) -> tuple[str, str]:
    """Two permitted wordings for this exact result. The first is the local fallback."""
    if not result["ok"]:
        return ("I couldn't confirm the cart update. Please check the cart.",
                "I couldn't confirm the update. Please check your cart.")
    quantity = result["quantity"]
    amount = result["total_agorot"]
    item = "family pizza" if quantity == 1 else "family pizzas"
    total = f"₪{amount // 100}.{amount % 100:02d}"
    return (f"Your cart has {quantity} {item}. Total {total}.",
            f"Cart updated. You have {quantity} {item}. Total {total}.")
