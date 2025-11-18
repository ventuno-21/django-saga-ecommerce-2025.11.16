from rest_framework import serializers
from .models import Inventory


class ReserveInventorySerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1)
