# WhatsApp Utility Template for Shopkeeper Alerts (Outside 24-Hour Window)

In the free Meta WhatsApp sandbox demo, free-form text alerts only arrive if the shopkeeper sent a message (e.g. `"hi"`) to your test number within the last **24 hours**.

For production (or alerts outside the 24-hour customer-care window), register and approve a **Utility** template in Meta Business Manager named `new_cod_order_alert`:

- **Category:** `UTILITY`
- **Language:** `en`
- **Body:**
  ```text
  New COD order {{1}}. Items: {{2}}. Collect INR {{3}}. Delivery: {{4}}
  ```
- **Example API Payload:**
  ```json
  {
    "messaging_product": "whatsapp",
    "to": "{{owner_phone}}",
    "type": "template",
    "template": {
      "name": "new_cod_order_alert",
      "language": { "code": "en" },
      "components": [
        {
          "type": "body",
          "parameters": [
            { "type": "text", "text": "M-1797265444568-S001" },
            { "type": "text", "text": "Tata Salt x1, Heritage Milk x1, White Bread x1" },
            { "type": "text", "text": "137" },
            { "type": "text", "text": "https://maps.google.com/?q=17.4485,78.3915" }
          ]
        }
      ]
    }
  }
  ```
