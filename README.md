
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