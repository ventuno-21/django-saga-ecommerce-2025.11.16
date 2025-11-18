from celery import shared_task
import json
from django.conf import settings
import pika


@shared_task
def publish_inventory_reserved(product_id, quantity, reservation_id):
    event = {
        "event": "InventoryReserved",
        "product_id": product_id,
        "quantity": quantity,
        "reservation_id": reservation_id,
        "timestamp": __import__("time").time(),
    }

    # connect to RabbitMQ
    connection = pika.BlockingConnection(pika.ConnectionParameters(host="rabbitmq"))
    channel = connection.channel()
    channel.queue_declare(queue="inventory_events", durable=True)

    channel.basic_publish(
        exchange="",
        routing_key="inventory_events",
        body=json.dumps(event).encode(),
        properties=pika.BasicProperties(
            delivery_mode=2,  # persistent
        ),
    )
    connection.close()

    print(f"inventory service ========= > Published: {event}")
