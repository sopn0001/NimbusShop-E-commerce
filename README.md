# NimbusShop — Cloud Architecture Group Project

Algonquin College · Cloud Development and Operations · Cloud Architecture

---

## Architecture Overview

NimbusShop is a cloud-native e-commerce application for AirPods products, built on a microservices architecture deployed to **Azure Kubernetes Service (AKS)**.

```
User Browser
     │
     ▼
┌─────────────────────────────────────────┐
│  AKS Cluster (Canada Central)           │
│                                         │
│  ┌──────────────────┐                   │
│  │  Frontend        │  LoadBalancer     │◄── 20.175.130.113
│  │  React + Nginx   │  :80              │
│  └────────┬─────────┘                   │
│           │ /products, /categories      │
│           │ /orders (reverse proxy)     │
│  ┌────────▼─────────┐  ┌─────────────┐ │
│  │  Products Service│  │ Order Service│ │
│  │  FastAPI + Python│  │ FastAPI+Pyth│ │
│  │  ClusterIP :8000 │  │ ClusterIP   │ │
│  └────────┬─────────┘  └──────┬──────┘ │
└───────────┼────────────────────┼────────┘
            │                    │
            ▼                    ▼
   Azure SQL Database     Azure Service Bus
   (airpods-store-db)     (orders queue)
   Azure Blob Storage           │
   (product-images)             ▼
                        Azure Function
                        (order_processor)
                               │
                    ┌──────────┴──────────┐
                    ▼                     ▼
             payments queue        shipping queue
                    +
             ACS Confirmation Email → Customer
```

---

## Services

### 1. `airpords-store-front-end` — React Frontend
- **Technology**: React.js, served by Nginx
- **Docker image**: `idrissop/airpords-store-front-end:latest`
- **Features**:
  - Product catalog with category filtering
  - Shopping cart (add, update quantity, remove items)
  - Checkout form (name + email)
  - Microsoft Entra ID (MSAL) sign-in/sign-out (optional — not required for checkout)
  - Nginx reverse proxy routes `/products`, `/categories` → Products Service; `/orders` → Order Service

### 2. `airpords-store-products-service` — Products & Categories API
- **Technology**: FastAPI, Python 3.13, SQLAlchemy, pyodbc
- **Docker image**: `idrissop/airpords-store-products-service:latest`
- **Endpoints**:
  - `GET /products` — list all products (with optional `category_id` filter)
  - `POST /products` — create a product
  - `POST /products/{id}/image` — upload product image to Azure Blob Storage
  - `GET /categories` — list all categories
  - `GET /health` — health check
- **Database**: Azure SQL Server (ODBC Driver 18)
- **Storage**: Azure Blob Storage (lazy-initialized — service starts without blob credentials)

### 3. `airpords-order-service` — Order Management API
- **Technology**: FastAPI, Python 3.13, SQLAlchemy, pyodbc, azure-servicebus
- **Docker image**: `idrissop/airpords-order-service:latest`
- **Endpoints**:
  - `POST /orders` — create an order, persist to Azure SQL, publish `order.created` event to Service Bus
  - `GET /orders/{id}` — retrieve an order with its items
  - `GET /health` — health check
- **Database**: Azure SQL Server (Orders + OrderItems tables)
- **Messaging**: Azure Service Bus `orders` queue

### 4. `airpords-order-function` — Azure Function (Event Processor)
- **Technology**: Python Azure Functions v2, azure-servicebus, azure-communication-email
- **Trigger**: Azure Service Bus `orders` queue
- **Workflow** (on every new order):
  1. Parse `order.created` event from Service Bus message
  2. Send HTML order confirmation email to customer via Azure Communication Services
  3. Forward `payment.requested` event to `payments` queue
  4. Forward `shipping.requested` event to `shipping` queue
- **Deployed via**: GitHub Actions (`.github/workflows/main_airpods-order-function.yml`)

---

## Azure Resources

| Resource | Type | Purpose |
|----------|------|---------|
| `algonquinpetstorecluster` | AKS Cluster | Container orchestration |
| `airpods-store-server` | Azure SQL Server | Relational database |
| `airpods-store-db` | Azure SQL Database | Products, Orders, OrderItems |
| `airpodsstorageaccount` | Storage Account | Blob storage for product images |
| Service Bus namespace | Azure Service Bus | `orders`, `payments`, `shipping` queues |
| `airpods-order-function` | Function App (Flex Consumption) | Serverless order processing |
| ACS resource | Azure Communication Services | Transactional email |
| Entra ID App Registration | Microsoft Entra ID | Frontend authentication |

---

## Kubernetes Namespace: `airpods-store`

| Workload | Replicas | Type | External IP |
|----------|----------|------|-------------|
| `frontend` | 2 | LoadBalancer | `20.175.130.113:80` |
| `backend` | 2 | ClusterIP | internal only |
| `order-service` | 2 | ClusterIP | internal only |

All secrets (SQL credentials, Service Bus connection string, Blob keys, Entra ID config) are stored in the `airpods-store-secrets` Kubernetes Secret using `stringData`.

Rolling update strategy: `maxSurge: 0 / maxUnavailable: 1` on all deployments to stay within AKS CPU limits.

---

## Order Flow (End to End)

```
1. User adds products to cart (React frontend)
2. User fills name + email and clicks "Checkout"
3. Frontend POST /orders → Nginx → Order Service
4. Order Service:
   a. Saves order + items to Azure SQL Database
   b. Publishes order.created message to Service Bus [orders queue]
   c. Returns order confirmation to frontend
5. Frontend shows "Order Confirmed" screen
6. Azure Function (order_processor) triggers on [orders queue]:
   a. Sends HTML confirmation email to customer (ACS)
   b. Publishes payment.requested to [payments queue]
   c. Publishes shipping.requested to [shipping queue]
```

---

## CI/CD

| Workflow | Trigger | Target |
|----------|---------|--------|
| `.github/workflows/main_airpods-order-function.yml` | Push to `main` | Azure Function App |

Docker images for AKS services are built and pushed manually:
```bash
docker buildx build --platform linux/amd64 -t idrissop/<image>:latest --push .
kubectl rollout restart deployment/<name> -n airpods-store
```

---

## Local Development

### Prerequisites
- Docker Desktop
- Node.js 20+
- Python 3.11+

### Run all services locally
```bash
docker compose up --build
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Products API | http://localhost:8000/docs |
| Order API | http://localhost:8001/docs |

### Environment variables
Copy `.env` files in each service directory and fill in your Azure credentials:
- `airpords-store-products-service/.env`
- `airpords-order-service/.env`
- `airpords-order-function/local.settings.json`

---

## Project Status

| Component | Status |
|-----------|--------|
| React frontend (product catalog) | ✅ Live |
| Shopping cart + checkout | ✅ Live |
| Products & Categories API (AKS) | ✅ Live |
| Order Service (AKS) | ✅ Live |
| Azure SQL Database | ✅ Connected |
| Azure Blob Storage | ✅ Configured (lazy-init) |
| Azure Service Bus (orders queue) | ✅ Publishing on checkout |
| Azure Function (order_processor) | ✅ Deployed |
| Email confirmation (ACS) | ✅ Configured |
| payments + shipping queues | ✅ Receiving messages |
| Microsoft Entra ID (sign-in) | ⚙️ Integrated (optional — auth not enforced on checkout) |
| Docker image CI/CD (AKS) | ⚙️ Manual rebuild + rollout |
| GitHub Actions (Azure Function) | ✅ Auto-deploy on push to main |
