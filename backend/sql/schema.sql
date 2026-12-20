-- Transactions ledger.
-- NUMERIC (not FLOAT) for money: floats cannot represent most cents exactly.

CREATE TABLE IF NOT EXISTS transactions (
    id      INTEGER       PRIMARY KEY,
    vendor  TEXT          NOT NULL,
    amount  NUMERIC(12,2) NOT NULL,
    posted  DATE          NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_transactions_vendor ON transactions (vendor);
CREATE INDEX IF NOT EXISTS idx_transactions_posted ON transactions (posted);