def process_order(order: dict[str, object]) -> dict[str, object]:
    total = 0
    items = []
    for item in order.get("items", []):
        quantity = int(item.get("quantity", 0))
        price = float(item.get("price", 0))
        subtotal = quantity * price
        total += subtotal
        items.append({"sku": item.get("sku"), "quantity": quantity, "subtotal": subtotal})
    discount = total * 0.1 if total > 1000 else 0
    return {"items": items, "total": total, "discount": discount}


def format_receipt(result: dict[str, object]) -> str:
    lines = ["RECIBO"]
    for item in result.get("items", []):
        lines.append(f"{item['sku']} x{item['quantity']} = {item['subtotal']:.2f}")
    lines.append(f"TOTAL: {result['total']:.2f}")
    lines.append(f"DESCONTO: {result['discount']:.2f}")
    return "\n".join(lines)
