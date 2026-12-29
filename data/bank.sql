-- 학습용 합성 데이터. 식별자는 테이블 연결용 임의 값이다.
PRAGMA foreign_keys = ON;
CREATE TABLE branches(code TEXT PRIMARY KEY NOT NULL);
CREATE TABLE accounts(
  id TEXT PRIMARY KEY NOT NULL,
  customer_id TEXT NOT NULL,
  branch_code TEXT NOT NULL REFERENCES branches(code)
);
CREATE TABLE transfers(
  id INTEGER PRIMARY KEY,
  account_id TEXT NOT NULL REFERENCES accounts(id),
  requested_on TEXT NOT NULL,
  completed_on TEXT,
  status TEXT NOT NULL CHECK(status IN ('C','F','P')),
  channel TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK(amount > 0),
  CHECK((status = 'C') = (completed_on IS NOT NULL))
);
INSERT INTO branches VALUES ('B001'),('B002');
INSERT INTO accounts VALUES
 ('A01','C01','B001'),('A02','C01','B001'),('A03','C02','B001'),
 ('A04','C01','B002'),('A05','C03','B002');
INSERT INTO transfers VALUES
 (1,'A01','2026-11-02','2026-11-02','C','M',100000),
 (2,'A02','2026-11-08','2026-11-08','C','W',50000),
 (3,'A03','2026-10-31','2026-11-01','C','M',200000),
 (4,'A04','2026-11-15','2026-11-15','C','M',80000),
 (5,'A05','2026-11-19','2026-11-19','C','W',120000),
 (6,'A05','2026-11-20',NULL,'F','M',70000),
 (7,'A03','2026-11-30','2026-12-01','C','M',90000),
 (8,'A02','2026-11-30',NULL,'P','W',30000),
 (9,'A01','2025-11-01','2025-11-01','C','M',250000),
 (10,'A05','2025-11-10','2025-11-10','C','M',100000);
