from django.db import models
import uuid


class Wallet(models.Model):
    user_id = models.PositiveIntegerField(unique=True)
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    version = models.PositiveIntegerField(default=0)  # for optimistic locking

    def __str__(self):
        return f"Wallet {self.user_id}: {self.balance}"


class Transaction(models.Model):
    TRANSACTION_TYPES = [
        ("DEBIT", "Debit"),
        ("CREDIT", "Credit"),
    ]

    wallet = models.ForeignKey(
        Wallet, on_delete=models.CASCADE, related_name="transactions"
    )
    order_id = models.UUIDField(null=True, blank=True)  # for idempotency
    idempotency_key = models.CharField(
        max_length=100, unique=True, null=True, blank=True
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    type = models.CharField(max_length=10, choices=TRANSACTION_TYPES)
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, default="PENDING"
    )  # PENDING, SUCCESS, FAILED

    class Meta:
        unique_together = ("order_id", "type")  # Eache order order registerd once
