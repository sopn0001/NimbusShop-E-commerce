import os
import json
import logging
from azure.servicebus import ServiceBusClient, ServiceBusMessage

logger = logging.getLogger(__name__)

SERVICEBUS_CONN_STR  = os.getenv("SERVICEBUS_CONN_STR")
SERVICEBUS_QUEUE_NAME = os.getenv("SERVICEBUS_QUEUE_NAME", "orders")


def publish_order_created(order: dict) -> None:
    """
    Publish an order.created event to the Azure Service Bus queue.

    The message payload follows a standard event envelope so downstream
    services (Payment, Shipping) can consume it without knowing the
    internal Order Service schema.

    If SERVICEBUS_CONN_STR is not configured the call is a no-op, which
    allows the service to run locally without a live Service Bus namespace.
    """
    if not SERVICEBUS_CONN_STR:
        logger.warning(
            "SERVICEBUS_CONN_STR is not set — skipping Service Bus publish. "
            "Set it in .env or as a Kubernetes secret to enable event publishing."
        )
        return

    payload = {
        "event_type": "order.created",
        "order_id":       order["order_id"],
        "customer_name":  order["customer_name"],
        "customer_email": order["customer_email"],
        "total_amount":   float(order["total_amount"]),
        "status":         order["status"],
        "created_at":     str(order["created_at"]),
        "items": [
            {
                "product_id":   item["product_id"],
                "product_name": item["product_name"],
                "quantity":     item["quantity"],
                "unit_price":   float(item["unit_price"]),
                "subtotal":     round(float(item["unit_price"]) * item["quantity"], 2),
            }
            for item in order["items"]
        ],
    }

    try:
        with ServiceBusClient.from_connection_string(SERVICEBUS_CONN_STR) as client:
            with client.get_queue_sender(SERVICEBUS_QUEUE_NAME) as sender:
                message = ServiceBusMessage(
                    body=json.dumps(payload),
                    content_type="application/json",
                    subject="order.created",
                    # message_id makes it idempotent — reprocessing the same
                    # order_id twice is safe for downstream consumers
                    message_id=str(payload["order_id"]),
                )
                sender.send_messages(message)
                logger.info(
                    "Published order.created event for order_id=%s to queue '%s'",
                    payload["order_id"],
                    SERVICEBUS_QUEUE_NAME,
                )
    except Exception:
        # Log the failure but do NOT re-raise. The order is already persisted
        # in the database; a Service Bus outage must not roll back the order
        # or return a 500 to the customer.
        logger.exception(
            "Failed to publish order.created event for order_id=%s. "
            "The order was saved but the event was not delivered.",
            payload["order_id"],
        )
