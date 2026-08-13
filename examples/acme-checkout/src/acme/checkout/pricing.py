from acme.checkout.tax import tax_for


def total(subtotal):
    return subtotal + tax_for(subtotal)
