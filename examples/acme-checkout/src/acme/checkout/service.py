from acme.checkout.pricing import total
from acme.checkout.repository import OrderRepository


class CheckoutService:
    def __init__(self):
        self.repository = OrderRepository()

    def submit(self, cart):
        amount = total(cart["subtotal"])
        return self.repository.save({"amount": amount})
