"""Synthetic fixture: a clean module with good comments."""


def scale(values, factor):
    """Scale every value.

    Args:
        values: numbers to scale
        factor: multiplier
    """
    # Floats lose precision past 2**53, so callers pass integers here.
    return [v * factor for v in values]
