import importlib


class OrderRepository:
    def save(self, order):
        adapter = importlib.import_module("acme.checkout.storage_adapter")
        return adapter.persist(order)
