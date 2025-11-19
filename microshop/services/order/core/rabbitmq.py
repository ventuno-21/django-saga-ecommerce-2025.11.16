# services/order/core/rabbitmq.py
import pika
import json
import django
import os
import sys
from django.db import transaction
from core.models import Order, OrderItem

# Django setup for standalone execution (outside manage.py)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "order_project.settings")
django.setup()


def publish_event(routing_key, payload):
    """
    Publish an event to RabbitMQ using the 'shop_events' topic exchange.

    Args:
        routing_key (str): The routing key for the event (e.g., 'saga.OrderCancelled').
        payload (dict): The JSON-serializable body to send in the event.

    Behavior:
        - Connects to RabbitMQ.
        - Declares a durable topic exchange named 'shop_events'.
        - Publishes the JSON-encoded payload.
        - Closes the connection after publishing.
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    # Declare topic exchange for saga-related events
    channel.exchange_declare(
        exchange="shop_events", exchange_type="topic", durable=True
    )

    # Publish message with persistence
    channel.basic_publish(
        exchange="shop_events",
        routing_key=routing_key,
        body=json.dumps(payload).encode(),
        properties=pika.BasicProperties(delivery_mode=2),
    )

    connection.close()


def callback(ch, method, properties, body):
    """
    Handle incoming Saga events for Order service.

    The Order service listens for final outcome events:
        - saga.PaymentSucceeded
        - saga.PaymentFailed
        - saga.InventoryReservationFailed

    Based on the event:
        - Mark the order as COMPLETED.
        - Mark the order as CANCELLED and trigger compensating actions
          (such as releasing inventory).

    Args:
        ch: RabbitMQ channel
        method: Contains routing_key for the message
        properties: Message metadata
        body: Raw bytes payload (JSON)

    Workflow:
        - Parse JSON body.
        - Lock the order row using select_for_update().
        - Update order status.
        - If cancellation is needed, publish compensating event saga.OrderCancelled.
        - Acknowledge (ACK) or negative-acknowledge (NACK) message.
    """
    print(f"[Order] Event received: {method.routing_key}")
    data = json.loads(body)
    order_id = data["order_id"]

    try:
        with transaction.atomic():
            # Lock order row to avoid race conditions
            order = Order.objects.select_for_update().get(id=order_id)

            # Handle successful payment → complete order
            if method.routing_key == "saga.PaymentSucceeded":
                order.status = "COMPLETED"
                order.save()
                print(f"Order {order_id} completed successfully.")

            # Handle payment or inventory failures → cancel order
            elif method.routing_key in [
                "saga.PaymentFailed",
                "saga.InventoryReservationFailed",
            ]:
                order.status = "CANCELLED"
                order.save()
                print(f"Order {order_id} cancelled — starting compensation steps...")

                # Prepare items to release back to inventory
                items = [
                    {"product_id": item.product_id, "quantity": item.quantity}
                    for item in order.items.all()
                ]

                # Publish compensating event
                publish_event(
                    "saga.OrderCancelled",
                    {
                        "order_id": str(order_id),
                        "items": items,
                        "reason": data.get("reason", "unknown"),
                    },
                )

            # Message successfully processed
            ch.basic_ack(delivery_tag=method.delivery_tag)

    except Order.DoesNotExist:
        print(f"Order {order_id} not found — possibly already processed.")
        ch.basic_ack(delivery_tag=method.delivery_tag)

    except Exception as e:
        print(f"Error in Order Consumer: {e}")
        # Don't requeue → prevents infinite loop
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def start_order_saga_consumer():
    """
    Start the RabbitMQ consumer for listening to final Saga events.

    This consumer listens for:
        - saga.PaymentSucceeded
        - saga.PaymentFailed
        - saga.InventoryReservationFailed

    Workflow:
        - Connect to RabbitMQ.
        - Declare 'shop_events' topic exchange.
        - Create a temporary exclusive queue.
        - Bind queue to saga outcome events.
        - Start consuming messages via callback().
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    # Ensure the topic exchange exists
    channel.exchange_declare(
        exchange="shop_events", exchange_type="topic", durable=True
    )

    # Create a temporary, auto-deleted queue
    result = channel.queue_declare(queue="", exclusive=True)
    queue_name = result.method.queue

    # Bind Saga outcome routing keys
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.PaymentSucceeded"
    )
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.PaymentFailed"
    )
    channel.queue_bind(
        exchange="shop_events",
        queue=queue_name,
        routing_key="saga.InventoryReservationFailed",
    )

    # Avoid parallel processing (important for Sagas)
    channel.basic_qos(prefetch_count=1)

    # Begin consuming
    channel.basic_consume(queue=queue_name, on_message_callback=callback)
    print("Order Saga Final Consumer started — waiting for payment results...")

    channel.start_consuming()


if __name__ == "__main__":
    start_order_saga_consumer()
