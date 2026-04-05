import json
import logging
import os
from datetime import datetime

import azure.functions as func
from azure.servicebus import ServiceBusClient, ServiceBusMessage
from azure.communication.email import EmailClient

# ── Configuration (injected via App Settings / local.settings.json) ───────────
SERVICEBUS_CONN_STR   = os.environ.get("SERVICEBUS_CONN_STR", "")
ACS_CONN_STR          = os.environ.get("ACS_CONN_STR", "")
ACS_SENDER_ADDRESS    = os.environ.get("ACS_SENDER_ADDRESS", "DoNotReply@yourdomain.azurecomm.net")
PAYMENTS_QUEUE_NAME   = os.environ.get("PAYMENTS_QUEUE_NAME", "payments")
SHIPPING_QUEUE_NAME   = os.environ.get("SHIPPING_QUEUE_NAME", "shipping")

app = func.FunctionApp()

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# TRIGGER — fires whenever a new message lands on the "orders" Service Bus queue
# ══════════════════════════════════════════════════════════════════════════════
@app.service_bus_queue_trigger(
    arg_name="msg",
    queue_name="orders",
    connection="SERVICEBUS_CONN_STR",
)
def order_processor(msg: func.ServiceBusMessage) -> None:
    """
    Orchestrates the post-order workflow:
      1. Parse the order.created event from the Service Bus message
      2. Send a confirmation email to the customer (Azure Communication Services)
      3. Forward the event to the "payments" queue (Payment Service)
      4. Forward the event to the "shipping" queue (Shipping Service)
    """
    raw_body = msg.get_body().decode("utf-8")
    logger.info("order_processor triggered — raw message: %s", raw_body)

    try:
        order = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        logger.error("Failed to parse message body as JSON: %s", exc)
        raise  # Let Functions retry / dead-letter the message

    order_id      = order.get("order_id")
    customer_name  = order.get("customer_name", "Customer")
    customer_email = order.get("customer_email")
    total_amount   = order.get("total_amount", 0.0)
    items          = order.get("items", [])

    logger.info(
        "Processing order_id=%s for %s (%s)",
        order_id, customer_name, customer_email,
    )

    # ── Step 1: Send confirmation email ──────────────────────────────────────
    _send_confirmation_email(
        order_id=order_id,
        customer_name=customer_name,
        customer_email=customer_email,
        total_amount=total_amount,
        items=items,
        created_at=order.get("created_at", str(datetime.utcnow())),
    )

    # ── Step 2: Forward to Payment Service queue ──────────────────────────────
    payment_payload = {
        "event_type":     "payment.requested",
        "order_id":       order_id,
        "customer_name":  customer_name,
        "customer_email": customer_email,
        "amount":         total_amount,
        "currency":       "CAD",
    }
    _publish_to_queue(PAYMENTS_QUEUE_NAME, payment_payload, subject="payment.requested")

    # ── Step 3: Forward to Shipping Service queue ─────────────────────────────
    shipping_payload = {
        "event_type":     "shipping.requested",
        "order_id":       order_id,
        "customer_name":  customer_name,
        "customer_email": customer_email,
        "items":          items,
    }
    _publish_to_queue(SHIPPING_QUEUE_NAME, shipping_payload, subject="shipping.requested")

    logger.info("order_processor completed successfully for order_id=%s", order_id)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _send_confirmation_email(
    order_id: int,
    customer_name: str,
    customer_email: str,
    total_amount: float,
    items: list,
    created_at: str,
) -> None:
    """Send an order confirmation email via Azure Communication Services."""
    if not customer_email:
        logger.warning("No customer email for order_id=%s — skipping email", order_id)
        return

    html_body = _build_email_html(
        order_id=order_id,
        customer_name=customer_name,
        total_amount=total_amount,
        items=items,
        created_at=created_at,
    )

    try:
        email_client = EmailClient.from_connection_string(ACS_CONN_STR)
        message = {
            "senderAddress": ACS_SENDER_ADDRESS,
            "recipients": {
                "to": [{"address": customer_email, "displayName": customer_name}]
            },
            "content": {
                "subject": f"Order #{order_id} Confirmed — NimbusShop",
                "html":    html_body,
                "plainText": (
                    f"Hi {customer_name},\n\n"
                    f"Your order #{order_id} has been confirmed.\n"
                    f"Total: ${total_amount:.2f} CAD\n\n"
                    f"Thank you for shopping at NimbusShop!"
                ),
            },
        }
        poller = email_client.begin_send(message)
        result = poller.result()
        logger.info(
            "Confirmation email sent to %s for order_id=%s (messageId=%s)",
            customer_email, order_id, result.get("id"),
        )
    except Exception:
        # Email failure must not stop the rest of the workflow
        logger.exception(
            "Failed to send confirmation email for order_id=%s to %s",
            order_id, customer_email,
        )


def _publish_to_queue(queue_name: str, payload: dict, subject: str) -> None:
    """Publish a JSON message to a Service Bus queue."""
    try:
        with ServiceBusClient.from_connection_string(SERVICEBUS_CONN_STR) as client:
            with client.get_queue_sender(queue_name) as sender:
                message = ServiceBusMessage(
                    body=json.dumps(payload),
                    content_type="application/json",
                    subject=subject,
                    message_id=f"{payload.get('order_id')}-{subject}",
                )
                sender.send_messages(message)
                logger.info(
                    "Published '%s' event for order_id=%s to queue '%s'",
                    subject, payload.get("order_id"), queue_name,
                )
    except Exception:
        logger.exception(
            "Failed to publish '%s' to queue '%s' for order_id=%s",
            subject, queue_name, payload.get("order_id"),
        )
        raise  # Re-raise so the trigger message is retried / dead-lettered


def _build_email_html(
    order_id: int,
    customer_name: str,
    total_amount: float,
    items: list,
    created_at: str,
) -> str:
    """Build the HTML body for the order confirmation email."""
    items_rows = "".join(
        f"""
        <tr>
          <td style="padding:10px 16px;border-bottom:1px solid #f0f0f0">{item.get('product_name','')}</td>
          <td style="padding:10px 16px;border-bottom:1px solid #f0f0f0;text-align:center">{item.get('quantity','')}</td>
          <td style="padding:10px 16px;border-bottom:1px solid #f0f0f0;text-align:right">${float(item.get('unit_price',0)):.2f}</td>
          <td style="padding:10px 16px;border-bottom:1px solid #f0f0f0;text-align:right">${float(item.get('subtotal',0)):.2f}</td>
        </tr>
        """
        for item in items
    )

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
    <body style="margin:0;padding:0;background:#f5f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif">
      <table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f5f7;padding:40px 0">
        <tr><td align="center">
          <table width="600" cellpadding="0" cellspacing="0" style="background:#ffffff;border-radius:20px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,0.08)">

            <!-- Header -->
            <tr>
              <td style="background:#1d1d1f;padding:36px 40px;text-align:center">
                <h1 style="color:#ffffff;margin:0;font-size:24px;font-weight:600;letter-spacing:-0.02em">NimbusShop</h1>
                <p style="color:#86868b;margin:8px 0 0;font-size:14px">Order Confirmation</p>
              </td>
            </tr>

            <!-- Greeting -->
            <tr>
              <td style="padding:36px 40px 24px">
                <div style="text-align:center;margin-bottom:28px">
                  <div style="width:56px;height:56px;background:#34c759;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-size:26px;line-height:56px">✓</div>
                </div>
                <h2 style="margin:0 0 8px;font-size:22px;font-weight:600;color:#1d1d1f">Thanks, {customer_name}!</h2>
                <p style="margin:0;color:#86868b;font-size:15px">
                  Your order <strong style="color:#1d1d1f">#{order_id}</strong> has been confirmed and is being processed.
                </p>
                <p style="margin:6px 0 0;color:#86868b;font-size:13px">Placed on {created_at[:19].replace('T', ' ')} UTC</p>
              </td>
            </tr>

            <!-- Order items table -->
            <tr>
              <td style="padding:0 40px 24px">
                <table width="100%" cellpadding="0" cellspacing="0" style="border:1px solid #f0f0f0;border-radius:12px;overflow:hidden">
                  <thead>
                    <tr style="background:#f5f5f7">
                      <th style="padding:10px 16px;text-align:left;font-size:12px;color:#86868b;font-weight:600;text-transform:uppercase">Product</th>
                      <th style="padding:10px 16px;text-align:center;font-size:12px;color:#86868b;font-weight:600;text-transform:uppercase">Qty</th>
                      <th style="padding:10px 16px;text-align:right;font-size:12px;color:#86868b;font-weight:600;text-transform:uppercase">Price</th>
                      <th style="padding:10px 16px;text-align:right;font-size:12px;color:#86868b;font-weight:600;text-transform:uppercase">Subtotal</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items_rows}
                    <tr style="background:#f5f5f7">
                      <td colspan="3" style="padding:12px 16px;font-weight:600;color:#1d1d1f">Total</td>
                      <td style="padding:12px 16px;text-align:right;font-weight:700;font-size:16px;color:#1d1d1f">${total_amount:.2f} CAD</td>
                    </tr>
                  </tbody>
                </table>
              </td>
            </tr>

            <!-- Next steps -->
            <tr>
              <td style="padding:0 40px 32px">
                <p style="color:#86868b;font-size:14px;line-height:1.6;margin:0">
                  You'll receive another email once your order ships. If you have any questions, reply to this email.
                </p>
              </td>
            </tr>

            <!-- Footer -->
            <tr>
              <td style="background:#f5f5f7;padding:20px 40px;text-align:center;border-top:1px solid #e8e8e8">
                <p style="margin:0;color:#86868b;font-size:12px">© 2026 NimbusShop · Algonquin College Cloud Architecture Project</p>
              </td>
            </tr>

          </table>
        </td></tr>
      </table>
    </body>
    </html>
    """
