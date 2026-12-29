PRAGMA foreign_keys = ON;
CREATE TABLE orders(id INTEGER PRIMARY KEY, ordered TEXT, channel TEXT, kind TEXT, won INTEGER);
INSERT INTO orders VALUES
 (1,'2026-11-01','검색','C',100000),
 (2,'2026-11-03','검색','C',40000),
 (3,'2026-11-05','직접','C',50000),
 (4,'2026-11-12','직접','C',30000),
 (5,'2026-11-30','검색','C',20000),
 (6,'2026-11-30','직접','T',10000);
CREATE TABLE items(order_id INTEGER REFERENCES orders, product TEXT, PRIMARY KEY(order_id,product));
INSERT INTO items VALUES (1,'신발'),(1,'가방'),(1,'양말'),(2,'모자'),(2,'장갑'),
 (3,'가방'),(4,'신발'),(5,'모자'),(6,'장갑');
CREATE TABLE refunds(id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders, refunded TEXT, won INTEGER);
INSERT INTO refunds VALUES
 (1,1,'2026-11-05',30000),(2,1,'2026-11-15',60000),(3,5,'2026-12-02',20000);
