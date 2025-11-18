from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db import transaction

from .tasks import publish_inventory_reserved
from .models import Inventory
from .serializers import ReserveInventorySerializer
import uuid


class ReserveInventoryView(APIView):
    def post(self, request):
        serializer = ReserveInventorySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        product_id = serializer.validated_data["product_id"]
        qty = serializer.validated_data["quantity"]
        reservation_id = str(uuid.uuid4())  # Unique id for SAGA

        try:
            with transaction.atomic():
                # Pessimistic Locking: Preventing race condition
                inventory = Inventory.objects.select_for_update().get(
                    product_id=product_id
                )

                if inventory.quantity < qty:
                    return Response(
                        {
                            "error": "Insufficient stock",
                            "available": inventory.quantity,
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                inventory.quantity -= qty
                inventory.version += 1
                inventory.save()

            publish_inventory_reserved.delay(product_id, qty, reservation_id)

            return Response(
                {
                    "message": "Inventory reserved",
                    "product_id": product_id,
                    "remaining": inventory.quantity,
                },
                status=status.HTTP_200_OK,
            )

        except Inventory.DoesNotExist:
            return Response(
                {"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND
            )


class ReleaseInventoryView(APIView):
    def post(self, request):
        serializer = ReserveInventorySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        product_id = serializer.validated_data["product_id"]
        qty = serializer.validated_data["quantity"]

        try:
            with transaction.atomic():
                inventory = Inventory.objects.select_for_update().get(
                    product_id=product_id
                )
                inventory.quantity += qty
                inventory.version += 1
                inventory.save()

            return Response(
                {
                    "message": "Inventory released",
                    "product_id": product_id,
                    "new_quantity": inventory.quantity,
                }
            )

        except Inventory.DoesNotExist:
            return Response(
                {"error": "Product not found"}, status=status.HTTP_404_NOT_FOUND
            )
