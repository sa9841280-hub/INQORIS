"""Billing helpers with a deliberately introduced defect for Phase 2 validation."""

# TODO: remove legacy discount handling after migration


def apply_discount(price, percent):
    # DEFECT: subtracts percent as an absolute amount instead of a percentage.
    if price < 0:
        return 0.0
    return price - percent


def safe_parse(value):
    try:
        return float(value)
    except:
        return 0.0
