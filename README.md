
```

                             +-----------------+
             +-------------> |   API Gateway   | <-------------+
             |               +-----------------+               |
             |                       |                         |
             |                       | REST                    |
             |                       v                         |
+--------+   |               +-----------------+   +---------+ |
| Client |---+-------------->| Auth Service    |   |  Admin  | |
+--------+   HTTP (JWT)      +-----------------+   +---------+ |
                             |  publishes events|               |
                             |  UserCreated, ...|               |
                             v                   \              |
                 +--------------------+           \             |
                 | Product Service    |<---+        \            |
                 +--------------------+    |         \           |
                 | Inventory (DB)     |    |          \          |
                 +--------------------+    |           v         |
                      ^   ^  ^  ^          |       +----------------+
                      |   |  |  |          +------>| Order Service  |
                      |   |  |  |  events          +----------------+
                      |   |  |  +----------------->| Wallet Service |
                      |   |  |                    +----------------+
                      |   |  +---------------------> Inventory Service
                      |   |                       (can be same as Product)
                      |   +-----------------------> Notification Service
                      |
     +----------------+----------------+
     |                 RabbitMQ         |
     |  Exchanges / Queues (durable)    |
     +----------------------------------+
```


```
microshop/
├── services/
│   ├── auth/
│   ├── cart/
│   ├── inventory/
│   ├── order/
│   └── wallet/
├── gateway/
├── infra/
│   ├── docker-compose.yml
│   └── rabbitmq/
├── docs/
└── .github/workflows/

```
```
mkdir -p microshop/{services/{auth,cart,inventory,order,wallet},gateway,infra/rabbitmq,docs,.github/workflows}
cd microshop
```

```
cd infra
docker-compose up -d
docker-compose ps
```
in powrshell
```
 curl.exe -X POST http://localhost:8000/api/inventory/reserve/ `
>>   -H "Content-Type: application/json" `
>>   -d '{"product_id": 1, "quantity": 1}'
{"message":"Inventory reserved","product_id":1,"remaining":6}

```

🧩 Sequence Diagram (Saga Orchestration via Events)
```
 Customer
    |
    | 1️⃣ Place Order (API)
    v
+-------------+
| ORDER SVC   |
+-------------+
    |  Save order in DB
    |  Set status = PENDING
    |
    | 2️⃣ Publish Event:
    |---------------------------->
       saga.OrderCreated
                              +----------------+
                              | INVENTORY SVC  |
                              +----------------+
                               | 3️⃣ Reserve stock
                               |  If enough stock:
                               |      update DB
                               |      version++
                               |
                               | 4️⃣ Publish:
                               |------------------------->
                                   saga.InventoryReserved
 OR (if insufficient stock)
                               |------------------------->
                                   saga.InventoryReservationFailed
                               |
                               | (Saga ends)

```
🔹 مسیر موفق:
```
ORDER SVC
    |
    | saga.InventoryReserved
    v
+----------------+
| WALLET SERVICE |
+----------------+
     |
     | 5️⃣ Check wallet balance
     |  lock row (select_for_update)
     |  if enough:
     |     subtract amount
     |     record Transaction
     |     status = SUCCESS
     |
     | 6️⃣ Publish:
     |-------------------------->
         saga.PaymentSucceeded
```
🔹 مسیر شکست پرداخت:
```
 WALLET SERVICE
     |
     | Not enough balance
     |
     |-------------------------->
         saga.PaymentFailed


```
🔹 ادامه مسیر موفق:
```
ORDER SERVICE
     |
     | saga.PaymentSucceeded
     |
     | 7️⃣ Mark Order as PAID
     v
   DONE
```
🔹 ادامه مسیر شکست پرداخت (Rollback):
```
ORDER SERVICE
     |
     | saga.PaymentFailed
     |
     | Set order status = CANCELLED
     |
     | 8️⃣ Publish:
     |--------------------------->
         saga.OrderCancelled
                               
                         INVENTORY SERVICE
                               |
                               | 9️⃣ Receive: saga.OrderCancelled
                               | rollback items:
                               |   inv.qty += qty
                               |   version += 1
                               |
                               v
                              DONE

```