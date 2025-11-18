import json
import uuid

import pika
import requests
from django.db import transaction
from django.shortcuts import render
from rest_framework.response import Response

# Create your views here.
from rest_framework.views import APIView

from .models import Order, OrderItem


class CreateOrderView(APIView):
    def post(self, request):
        # Assumption: request comes from Cart Service or frontend
        data = request.data
        user_id = data["user_id"]
        items = data["items"]  # [{"product_id": 1, "quantity": 2}, ...]

        order_id = str(uuid.uuid4())

        # 1. Create local order (local transaction)
        with transaction.atomic():
            total = sum(item["price"] * item["quantity"] for item in items)

            order = Order.objects.create(
                id=order_id, user_id=user_id, total_amount=total, status="PENDING"
            )

            for item in items:
                OrderItem.objects.create(
                    order=order,
                    product_id=item["product_id"],
                    quantity=item["quantity"],
                    price=item["price"],
                )

        # 2. Start Saga: publish OrderCreated event
        self.publish_event(
            "OrderCreated",
            {
                "order_id": order_id,
                "user_id": user_id,
                "total_amount": float(total),
                "items": items,
            },
        )

        return Response(
            {
                "order_id": order_id,
                "status": "PENDING",
                "message": "Order created, processing payment and inventory...",
            },
            status=201,
        )

    def publish_event(self, event_name, payload):
        # Publish events to RabbitMQ exchange
        connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
        channel = connection.channel()

        channel.exchange_declare(
            exchange="shop_events", exchange_type="topic", durable=True
        )

        routing_key = f"saga.{event_name}"

        channel.basic_publish(
            exchange="shop_events",
            routing_key=routing_key,
            body=json.dumps(payload).encode(),
            properties=pika.BasicProperties(delivery_mode=2),  # persistent event
        )

        connection.close()
