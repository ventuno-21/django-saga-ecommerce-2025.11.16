# services/inventory/core/rabbitmq.py
import pika
import json
import django
import os
import sys
from django.db import transaction
from core.models import Inventory

# Django setup for standalone execution
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inventory_project.settings")
django.setup()


def publish_event(routing_key, payload):
    """
    Publishes an event to the RabbitMQ topic exchange.

    Args:
        routing_key (str): The event routing key.
        payload (dict): The message payload.
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    channel.exchange_declare(
        exchange="shop_events", exchange_type="topic", durable=True
    )

    channel.basic_publish(
        exchange="shop_events",
        routing_key=routing_key,
        body=json.dumps(payload).encode(),
        properties=pika.BasicProperties(delivery_mode=2),
    )

    connection.close()


def callback(ch, method, properties, body):
    """
    Handles incoming saga messages and executes inventory logic.

    Supported event types:
    - saga.OrderCreated
    - saga.PaymentFailed
    - saga.OrderCancelled

    Implements:
    - Stock reservation
    - Stock rollback (compensation)
    """
    print(f"[Inventory] Event received: {method.routing_key}")

    try:
        data = json.loads(body)
        event_type = method.routing_key

        if event_type == "saga.OrderCreated":
            order_id = data["order_id"]
            items = data["items"]
            all_reserved = True
            failed_items = []

            # Try to reserve inventory for all items
            for item in items:
                product_id = item["product_id"]
                qty = item["quantity"]

                try:
                    with transaction.atomic():
                        inv = Inventory.objects.select_for_update().get(
                            product_id=product_id
                        )

                        if inv.quantity < qty:
                            all_reserved = False
                            failed_items.append(
                                {"product_id": product_id, "available": inv.quantity}
                            )
                            continue

                        inv.quantity -= qty
                        inv.version += 1
                        inv.save()

                except Inventory.DoesNotExist:
                    all_reserved = False
                    failed_items.append(
                        {"product_id": product_id, "error": "not_found"}
                    )

            # Publish reservation result
            if all_reserved:
                publish_event(
                    "saga.InventoryReserved",
                    {"order_id": order_id, "status": "success"},
                )
                print(f"Inventory successfully reserved for order {order_id}")
            else:
                publish_event(
                    "saga.InventoryReservationFailed",
                    {
                        "order_id": order_id,
                        "reason": "insufficient_stock",
                        "details": failed_items,
                    },
                )
                print(f"Inventory reservation failed for order {order_id}")

        # Compensation: when payment fails or order is cancelled
        elif event_type == "saga.PaymentFailed" or event_type == "saga.OrderCancelled":
            order_id = data["order_id"]

            # Later this should come from Order Service
            # For now we assume `items` are included in the message
            items = data.get("items", [])

            for item in items:
                with transaction.atomic():
                    inv = Inventory.objects.select_for_update().get(
                        product_id=item["product_id"]
                    )
                    inv.quantity += item["quantity"]
                    inv.version += 1
                    inv.save()

            print(f"Compensation applied: stock restored for order {order_id}")

        ch.basic_ack(delivery_tag=method.delivery_tag)

    except Exception as e:
        print(f"Error processing message: {e}")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def start_inventory_saga_consumer():
    """
    Starts the inventory saga consumer and listens to saga-related events.

    Listens to:
    - saga.OrderCreated
    - saga.PaymentFailed
    - saga.OrderCancelled
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    channel.exchange_declare(
        exchange="shop_events", exchange_type="topic", durable=True
    )

    # Create exclusive auto-delete queue
    result = channel.queue_declare(queue="", exclusive=True)
    queue_name = result.method.queue

    # Subscribe to relevant saga events
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.OrderCreated"
    )
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.PaymentFailed"
    )
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.OrderCancelled"
    )

    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=queue_name, on_message_callback=callback)

    print("Inventory Saga Consumer is running. Waiting for OrderCreated...")
    channel.start_consuming()


if __name__ == "__main__":
    start_inventory_saga_consumer()
