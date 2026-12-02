def normalize_slug(value: str) -> str:
    cleaned = value.strip().lower()
    return "-".join(part for part in cleaned.split() if part)
