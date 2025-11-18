from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=255)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return self.name


class Inventory(models.Model):
    product = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="inventory"
    )
    quantity = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(
        default=0
    )  # for optimistic locking (optional)

    def __str__(self):
        return f"{self.product.name}: {self.quantity}"
