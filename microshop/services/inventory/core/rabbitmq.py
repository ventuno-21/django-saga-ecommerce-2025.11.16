import pika
import json
import django
import os
import sys

# To run independently from Django
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "inventory_project.settings")
django.setup()

from core.models import Inventory
from django.db import transaction


def callback(ch, method, properties, body):
    """
    Callback function for handling messages from RabbitMQ.

    Handles 'ReleaseInventoryRequested' events to compensate inventory when an order fails.
    Rolls back transaction automatically if any exception occurs.
    """
    print(f" inventory/core/rabbitMQ ======> Received raw message: {body}")
    try:
        data = json.loads(body)
        event_type = data.get("event")

        if event_type == "ReleaseInventoryRequested":
            # Event comes from Order when payment fails
            product_id = data["product_id"]
            quantity = data["quantity"]

            # Start a transaction to ensure atomicity
            with transaction.atomic():
                inventory = Inventory.objects.select_for_update().get(
                    product_id=product_id
                )
                inventory.quantity += quantity
                inventory.version += 1
                inventory.save()

            print(f"Compensated: Released {quantity} of product {product_id}")
            ch.basic_ack(delivery_tag=method.delivery_tag)

        else:
            print(f"Ignored unknown event: {event_type}")
            ch.basic_ack(delivery_tag=method.delivery_tag)

    except Exception as e:
        print(f"Error processing message: {e}")
        # On error → NACK the message and send it to DLQ (configured later)
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def start_inventory_consumer():
    """
    Initializes the RabbitMQ connection, declares queues and exchanges,
    and starts consuming messages for inventory events.
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    # Main queue with Dead Letter configuration
    channel.exchange_declare(exchange="inventory_exchange", exchange_type="direct")

    channel.queue_declare(
        queue="inventory_events",
        durable=True,
        arguments={"x-dead-letter-exchange": "dlx_exchange"},
    )

    # Dead Letter Queue (DLQ)
    channel.exchange_declare(exchange="dlx_exchange", exchange_type="direct")
    channel.queue_declare(queue="inventory_dlq", durable=True)
    channel.queue_bind(
        queue="inventory_dlq", exchange="dlx_exchange", routing_key="dlq"
    )

    # Bind main queue to exchange
    channel.queue_bind(
        queue="inventory_events", exchange="inventory_exchange", routing_key="events"
    )

    # Consume one message at a time
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue="inventory_events", on_message_callback=callback)

    print("Inventory Consumer started. Waiting for ReleaseInventoryRequested events...")
    channel.start_consuming()


if __name__ == "__main__":
    start_inventory_consumer()
