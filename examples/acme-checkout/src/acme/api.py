from acme.checkout.service import CheckoutService


def create_app():
    return CheckoutService()


if __name__ == "__main__":
    create_app().submit({"subtotal": 125})
