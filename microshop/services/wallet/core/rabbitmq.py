import pika
import json
import django
import os
import sys
from django.db import transaction
from core.models import Wallet, Transaction

# Configure Django settings for standalone execution (without runserver this can be run)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "wallet_project.settings")
django.setup()


def publish_event(routing_key, payload):
    """
    Publishes an event to the RabbitMQ topic exchange.

    Args:
        routing_key (str): The routing key for the event.
        payload (dict): The message body to publish.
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
    Handles incoming saga messages and processes wallet logic
    for payment authorization and idempotent handling.
    """
    print(f"[Wallet] Event Received: {method.routing_key}")
    data = json.loads(body)

    if method.routing_key == "saga.InventoryReserved":
        order_id = data["order_id"]
        user_id = data.get("user_id") or 123  # Later retrieved from Auth service
        total_amount = data.get("total_amount")

        try:
            with transaction.atomic():
                wallet = Wallet.objects.select_for_update().get(user_id=user_id)

                # Not enough funds
                if wallet.balance < total_amount:
                    publish_event(
                        "saga.PaymentFailed",
                        {
                            "order_id": order_id,
                            "reason": "insufficient_balance",
                            "available": float(wallet.balance),
                        },
                    )
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                    return

                # Idempotency check — payment already processed
                if Transaction.objects.filter(order_id=order_id, type="DEBIT").exists():
                    print(f"Idempotent: Payment for Order {order_id} already processed")
                    publish_event("saga.PaymentSucceeded", {"order_id": order_id})
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                    return

                # Perform payment
                wallet.balance -= total_amount
                wallet.version += 1
                wallet.save()

                Transaction.objects.create(
                    wallet=wallet,
                    order_id=order_id,
                    idempotency_key=f"debit_{order_id}",
                    amount=total_amount,
                    type="DEBIT",
                    status="SUCCESS",
                )

            publish_event("saga.PaymentSucceeded", {"order_id": order_id})
            print(f"Payment successful for Order {order_id}")

        except Wallet.DoesNotExist:
            publish_event(
                "saga.PaymentFailed",
                {"order_id": order_id, "reason": "wallet_not_found"},
            )

        except Exception as e:
            print(f"Payment error: {e}")
            publish_event(
                "saga.PaymentFailed", {"order_id": order_id, "reason": "internal_error"}
            )

    ch.basic_ack(delivery_tag=method.delivery_tag)


def start_wallet_saga_consumer():
    """
    Starts the wallet saga consumer to listen for payment events.
    Subscribes to 'saga.InventoryReserved' messages.
    """
    connection = pika.BlockingConnection(pika.ConnectionParameters("rabbitmq"))
    channel = connection.channel()

    channel.exchange_declare(
        exchange="shop_events", exchange_type="topic", durable=True
    )

    # Create an exclusive auto-delete queue
    result = channel.queue_declare(queue="", exclusive=True)
    queue_name = result.method.queue

    # Only listen to InventoryReserved events
    channel.queue_bind(
        exchange="shop_events", queue=queue_name, routing_key="saga.InventoryReserved"
    )

    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=queue_name, on_message_callback=callback)

    print("Wallet Saga Consumer started. Waiting for InventoryReserved ...")
    channel.start_consuming()


if __name__ == "__main__":
    start_wallet_saga_consumer()
