-- Run this once against your Azure SQL database to create the orders tables.

CREATE TABLE Orders (
    order_id       INT IDENTITY(1,1) PRIMARY KEY,
    customer_name  NVARCHAR(200)  NOT NULL,
    customer_email NVARCHAR(200)  NOT NULL,
    total_amount   DECIMAL(10,2)  NOT NULL,
    status         NVARCHAR(50)   NOT NULL DEFAULT 'pending',
    created_at     DATETIME2      NOT NULL DEFAULT GETUTCDATE()
);

CREATE TABLE OrderItems (
    order_item_id INT IDENTITY(1,1) PRIMARY KEY,
    order_id      INT            NOT NULL REFERENCES Orders(order_id) ON DELETE CASCADE,
    product_id    INT            NOT NULL,
    product_name  NVARCHAR(200)  NOT NULL,
    quantity      INT            NOT NULL,
    unit_price    DECIMAL(10,2)  NOT NULL
);
