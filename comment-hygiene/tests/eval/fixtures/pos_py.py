# Synthetic fixture for the comment-hygiene eval. Planted problems on purpose.


def total(prices, tax):
    """Sum the prices.

    Args:
        prices: list of prices
        discount: removed parameter
    """
    t = 0  # t is the running total
    for p in prices:
        t += p
    # old = t * tax
    # print(old)
    # FIXME this breaks on empty input
    # Don't touch this, it's magic
    return t * tax
