-- Economy App Database Schema
-- Generated from migrations (head: c202411200001)
-- This file represents the CURRENT state of the database

BEGIN;


-- ======================
-- CORE TABLES
-- ======================

CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

CREATE TABLE IF NOT EXISTS banks (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS sources (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    type VARCHAR(10) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS places (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    type VARCHAR(10) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS expenses_categories (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS incomes_categories (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS investments_categories (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS households (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    address VARCHAR NOT NULL,
    description VARCHAR,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

-- ======================
-- ACCOUNTS & USERS
-- ======================

CREATE TABLE IF NOT EXISTS users (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    surname1 VARCHAR NOT NULL,
    surname2 VARCHAR,
    dni VARCHAR NOT NULL,
    email VARCHAR,
    active BOOLEAN NOT NULL,
    telephone INTEGER,
    role VARCHAR(6) NOT NULL,
    password VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT uq_users_dni UNIQUE (dni)
);

CREATE TABLE IF NOT EXISTS accounts (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    iban VARCHAR NOT NULL,
    balance NUMERIC(20, 10),
    balance_reconciled BOOLEAN NOT NULL DEFAULT false,
    wealth_type VARCHAR(10) NOT NULL DEFAULT 'bank',
    active BOOLEAN NOT NULL,
    bank_id INTEGER NOT NULL,
    import_origin_id INTEGER,
    import_profile_id INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT uq_accounts_iban UNIQUE (iban),
    CONSTRAINT accounts_bank_id_fkey FOREIGN KEY (bank_id) REFERENCES banks (id),
    CONSTRAINT accounts_import_origin_id_fkey FOREIGN KEY (import_origin_id) REFERENCES import_origins (id),
    CONSTRAINT accounts_import_profile_id_fkey FOREIGN KEY (import_profile_id) REFERENCES import_profiles (id)
);

CREATE TABLE IF NOT EXISTS account_users (
    id SERIAL NOT NULL,
    account_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT uq_account_user UNIQUE (account_id, user_id),
    CONSTRAINT account_users_account_id_fkey FOREIGN KEY (account_id) REFERENCES accounts (id),
    CONSTRAINT account_users_user_id_fkey FOREIGN KEY (user_id) REFERENCES users (id)
);

-- Conciliation checkpoints only. Cash movements remain in expenses/incomes/savings.
CREATE TABLE IF NOT EXISTS account_balance_logs (
    id SERIAL NOT NULL,
    date DATE NOT NULL,
    balance_before NUMERIC(20, 10),
    amount NUMERIC(20, 10) NOT NULL,
    balance_after NUMERIC(20, 10) NOT NULL,
    source VARCHAR(32) NOT NULL,
    reference_id INTEGER,
    note VARCHAR,
    account_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_account_balance_logs_account_id FOREIGN KEY (account_id) REFERENCES accounts (id)
);

CREATE TABLE IF NOT EXISTS transfers (
    id SERIAL NOT NULL,
    date DATE NOT NULL,
    amount NUMERIC(12, 2) NOT NULL,
    description VARCHAR,
    from_account_id INTEGER NOT NULL,
    to_account_id INTEGER NOT NULL,
    created_at TIMESTAMP,
    updated_at TIMESTAMP,
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_transfers_from_account FOREIGN KEY (from_account_id) REFERENCES accounts (id),
    CONSTRAINT fk_transfers_to_account FOREIGN KEY (to_account_id) REFERENCES accounts (id)
);

CREATE TABLE IF NOT EXISTS transfer_sides (
    id SERIAL NOT NULL,
    date DATE NOT NULL,
    amount NUMERIC(12, 2) NOT NULL,
    description VARCHAR,
    direction VARCHAR(3) NOT NULL,
    account_id INTEGER NOT NULL,
    counterpart_account_id INTEGER,
    dedup_hash VARCHAR(64) NOT NULL,
    matched_transfer_id INTEGER,
    created_at TIMESTAMP,
    updated_at TIMESTAMP,
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_transfer_sides_account FOREIGN KEY (account_id) REFERENCES accounts (id),
    CONSTRAINT fk_transfer_sides_counterpart FOREIGN KEY (counterpart_account_id) REFERENCES accounts (id),
    CONSTRAINT fk_transfer_sides_transfer FOREIGN KEY (matched_transfer_id) REFERENCES transfers (id)
);

-- ======================
-- FINANCIAL TRANSACTIONS
-- ======================

CREATE TABLE IF NOT EXISTS expenses (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    amount NUMERIC NOT NULL,
    date DATE NOT NULL,
    currency VARCHAR(9) NOT NULL,
    user_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    account_id INTEGER,
    ignore_in_analysis BOOLEAN DEFAULT false,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_expenses_user_id FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT fk_expenses_category_id FOREIGN KEY (category_id) REFERENCES expenses_categories (id),
    CONSTRAINT fk_expenses_source_id FOREIGN KEY (source_id) REFERENCES sources (id),
    CONSTRAINT fk_expenses_account_id FOREIGN KEY (account_id) REFERENCES accounts (id)
);

CREATE TABLE IF NOT EXISTS incomes (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    amount NUMERIC NOT NULL,
    date DATE NOT NULL,
    currency VARCHAR(9) NOT NULL,
    user_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    account_id INTEGER,
    ignore_in_analysis BOOLEAN DEFAULT false,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_incomes_user_id FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT fk_incomes_category_id FOREIGN KEY (category_id) REFERENCES incomes_categories (id),
    CONSTRAINT fk_incomes_source_id FOREIGN KEY (source_id) REFERENCES sources (id),
    CONSTRAINT fk_incomes_account_id FOREIGN KEY (account_id) REFERENCES accounts (id)
);

CREATE TABLE IF NOT EXISTS savings (
    id SERIAL NOT NULL,
    description VARCHAR,
    amount NUMERIC(12, 2) NOT NULL,
    date DATE NOT NULL,
    currency VARCHAR(9) NOT NULL,
    user_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    is_term_deposit BOOLEAN NOT NULL DEFAULT false,
    term_months INTEGER,
    maturity_date DATE,
    annual_interest_rate NUMERIC(6, 4) NOT NULL DEFAULT 0,
    tax_rate NUMERIC(6, 4) NOT NULL DEFAULT 19,
    gross_interest NUMERIC(12, 2),
    tax_amount NUMERIC(12, 2),
    net_interest NUMERIC(12, 2),
    maturity_amount NUMERIC(12, 2),
    status VARCHAR(16) NOT NULL DEFAULT 'active',
    settled_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_savings_user_id FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT fk_savings_account_id FOREIGN KEY (account_id) REFERENCES accounts (id)
);

-- ======================
-- INVESTMENTS: a position the user holds (one instrument in one account)
-- ======================

CREATE TABLE IF NOT EXISTS investments (
    id SERIAL NOT NULL,
    description VARCHAR NOT NULL,
    date DATE NOT NULL,
    currency VARCHAR(9) NOT NULL,
    -- A position holds no money by itself: units and amounts are the sum of
    -- its movements (investments_logs), see position_calculator.py
    dedup_hash VARCHAR(64) NOT NULL,
    parent_investment_id INTEGER,
    account_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT uq_investments_account_dedup_hash UNIQUE (account_id, dedup_hash),
    CONSTRAINT fk_investments_parent FOREIGN KEY (parent_investment_id) REFERENCES investments (id),
    CONSTRAINT fk_investments_account_id FOREIGN KEY (account_id) REFERENCES accounts (id),
    CONSTRAINT fk_investments_category_id FOREIGN KEY (category_id) REFERENCES investments_categories (id)
);

CREATE INDEX ix_investments_instrument_id ON investments (instrument_id);
CREATE INDEX ix_investments_parent_investment_id ON investments (parent_investment_id);

CREATE TABLE IF NOT EXISTS instruments (
    id SERIAL NOT NULL,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    issuer VARCHAR(255),
    asset_class VARCHAR(32) NOT NULL,
    category_id INTEGER,
    instrument_type VARCHAR(32),
    currency VARCHAR(8) NOT NULL,
    isin VARCHAR(12),
    -- Listing the user's broker shows (8PSG on XETR in EUR). The same ISIN
    -- trades in several currencies; providers quote this one or nothing.
    ticker VARCHAR(32),
    exchange VARCHAR(8),                           -- MIC code: XETR, XNAS, XLON...
    quote_currency VARCHAR(8),
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_instruments_category_id FOREIGN KEY (category_id) REFERENCES investments_categories (id)
);

CREATE INDEX ix_instruments_name ON instruments (name);
CREATE INDEX ix_instruments_instrument_type ON instruments (instrument_type);

-- One active instrument per ISIN (products without ISIN may repeat NULL)
CREATE UNIQUE INDEX uq_instruments_isin_active
ON instruments (isin)
WHERE deleted_at IS NULL AND isin IS NOT NULL;

ALTER TABLE investments ADD COLUMN instrument_id INTEGER;
ALTER TABLE investments ADD COLUMN source_id INTEGER;
ALTER TABLE investments ADD CONSTRAINT fk_investments_instrument FOREIGN KEY (instrument_id) REFERENCES instruments (id);
ALTER TABLE investments ADD CONSTRAINT fk_investments_source FOREIGN KEY (source_id) REFERENCES sources (id);

-- NOTE: instrument_identifiers no longer exists (migration c202611260001).
-- The ISIN, ticker and listing of an instrument are columns of instruments.

-- COMPOSITION: what a product is made of (carteras, fund-of-funds).
-- Anchored to the INSTRUMENT, never to the user's position: a plain ETF or
-- stock has no composition and the same portfolio can be held in several
-- accounts without redefining it.

CREATE TABLE IF NOT EXISTS investment_compositions (
    id SERIAL NOT NULL,
    instrument_id INTEGER NOT NULL,
    component_instrument_id INTEGER NOT NULL,
    weight NUMERIC(7, 4) NOT NULL,
    valid_from DATE NOT NULL,
    valid_to DATE,
    note VARCHAR(255),
    source VARCHAR(64),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_investment_compositions_instrument FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE CASCADE,
    CONSTRAINT fk_investment_compositions_component FOREIGN KEY (component_instrument_id) REFERENCES instruments (id) ON DELETE CASCADE,
    CONSTRAINT uq_investment_composition_version UNIQUE (instrument_id, component_instrument_id, valid_from),
    CONSTRAINT ck_investment_composition_weight CHECK (weight > 0 AND weight <= 100),
    CONSTRAINT ck_investment_composition_validity CHECK (valid_to IS NULL OR valid_to >= valid_from)
);

CREATE INDEX ix_investment_compositions_instrument_current
ON investment_compositions (instrument_id, valid_from, valid_to);

CREATE TABLE IF NOT EXISTS fx_rates (
    id SERIAL NOT NULL,
    base_currency VARCHAR(8) NOT NULL,
    target_currency VARCHAR(8) NOT NULL,
    rate NUMERIC(18, 10) NOT NULL,
    source VARCHAR(32) NOT NULL,
    published_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    PRIMARY KEY (id),
    CONSTRAINT uq_fx_rate_unique UNIQUE (base_currency, target_currency, source, published_at)
);

CREATE INDEX ix_fx_rate_base_target ON fx_rates (base_currency, target_currency);

CREATE TABLE IF NOT EXISTS market_quote_history (
    id SERIAL NOT NULL,
    instrument_id INTEGER NOT NULL,
    price NUMERIC(18, 10) NOT NULL,
    currency VARCHAR(8),
    quoted_at TIMESTAMP NOT NULL,
    price_type VARCHAR(16),
    source VARCHAR(32),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_market_quote_history_instrument_id FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE CASCADE
);

CREATE INDEX ix_market_quote_history_instrument ON market_quote_history (instrument_id);
CREATE INDEX ix_market_quote_history_quoted_at ON market_quote_history (quoted_at);

CREATE TABLE IF NOT EXISTS market_daily_closes (
    instrument_id INTEGER NOT NULL REFERENCES instruments (id) ON DELETE CASCADE,
    listing VARCHAR(64) NOT NULL,
    day DATE NOT NULL,
    quoted_at TIMESTAMP NOT NULL,
    price NUMERIC(18, 10) NOT NULL,
    currency VARCHAR(8) NOT NULL,
    PRIMARY KEY (instrument_id, listing, day)
);

-- Selected catalogue instruments within an investment. Keep units and
-- price_per_unit for existing data; new holdings are recorded in logs linked
-- through investments_logs.investment_instrument_id.
CREATE TABLE IF NOT EXISTS investment_instruments (
    id SERIAL NOT NULL,
    investment_id INTEGER NOT NULL,
    instrument_id INTEGER,
    isin VARCHAR(20),
    ticker VARCHAR(32),
    market VARCHAR(8),
    units NUMERIC(18, 8) NOT NULL DEFAULT 0,
    price_per_unit NUMERIC(18, 8),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_investment_instruments_investment_id
        FOREIGN KEY (investment_id) REFERENCES investments (id) ON DELETE CASCADE,
    CONSTRAINT fk_investment_instruments_instrument_id
        FOREIGN KEY (instrument_id) REFERENCES instruments (id) ON DELETE SET NULL,
    CONSTRAINT uq_investment_instruments_investment_instrument
        UNIQUE (investment_id, instrument_id)
);

CREATE INDEX ix_investment_instruments_investment ON investment_instruments (investment_id);
CREATE INDEX ix_investment_instruments_instrument ON investment_instruments (instrument_id);

-- MOVEMENTS of a position. One row per operation (what the user did) or per
-- bank valuation snapshot (action 'hold'). The charged/paid amount is
-- calculated by the backend from units x price + fees when not given.
--   buy      quantity in   , amount = quantity*price + fees
--   sell     quantity out  , amount = quantity*price + fees
--   deposit  invested_amount (contribution to a managed portfolio, no units)
--   withdraw invested_amount (withdrawal from a managed portfolio, no units)
--   transfer quantity signed, no cash (price optional)
--   dividend amount received
--   fee      amount paid
--   hold     current_value = what the bank says (units and price optional)
CREATE TABLE IF NOT EXISTS investments_logs (
    id SERIAL NOT NULL,
    date DATE NOT NULL,
    current_value NUMERIC(12, 2),
    price_per_unit NUMERIC(12, 6),
    quantity NUMERIC(12, 6),
    action VARCHAR(8) NOT NULL,
    note VARCHAR,
    fees NUMERIC(18, 10),
    external_ref VARCHAR(255),
    invested_amount NUMERIC(12, 2),
    origin VARCHAR(16) NOT NULL DEFAULT 'manual',
    currency VARCHAR(8),
    investment_id INTEGER NOT NULL,
    source_account_id INTEGER NOT NULL,
    investment_instrument_id INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_investments_logs_investment_id FOREIGN KEY (investment_id) REFERENCES investments (id),
    CONSTRAINT fk_investments_logs_source_account_id FOREIGN KEY (source_account_id) REFERENCES accounts (id),
    CONSTRAINT fk_investments_logs_investment_instrument FOREIGN KEY (investment_instrument_id)
        REFERENCES investment_instruments (id) ON DELETE SET NULL
);

CREATE INDEX ix_investments_logs_investment_instrument
    ON investments_logs (investment_instrument_id);
CREATE INDEX ix_investments_logs_source_account_id
    ON investments_logs (source_account_id);

CREATE TABLE managed_portfolio_openings (
    investment_id INTEGER PRIMARY KEY REFERENCES investments (id),
    date DATE NOT NULL,
    nav_date DATE NOT NULL,
    cash NUMERIC(18, 2),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    CONSTRAINT ck_managed_opening_values CHECK (nav_date <= date AND (cash IS NULL OR cash >= 0))
);

CREATE TABLE managed_portfolio_fund_entries (
    id SERIAL PRIMARY KEY,
    investment_id INTEGER NOT NULL REFERENCES managed_portfolio_openings (investment_id),
    instrument_id INTEGER NOT NULL REFERENCES instruments (id),
    date DATE NOT NULL,
    action VARCHAR(7) NOT NULL,
    quantity NUMERIC(18, 8) NOT NULL,
    price_per_unit NUMERIC(18, 8) NOT NULL,
    fees NUMERIC(18, 10),
    amount NUMERIC(18, 2),
    reported_cost NUMERIC(18, 2),
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    CONSTRAINT ck_managed_fund_entry_values CHECK (quantity > 0 AND price_per_unit > 0 AND (fees IS NULL OR fees >= 0)),
    CONSTRAINT ck_managed_fund_entry_action CHECK (
        (action = 'opening' AND fees IS NULL AND amount IS NULL AND (reported_cost IS NULL OR reported_cost >= 0))
        OR (action IN ('buy', 'sell') AND amount IS NOT NULL AND amount > 0 AND reported_cost IS NULL)
    )
);
CREATE INDEX ix_managed_fund_entries_investment_date ON managed_portfolio_fund_entries (investment_id, date, id);
CREATE UNIQUE INDEX uq_managed_fund_opening ON managed_portfolio_fund_entries (investment_id, instrument_id)
WHERE action = 'opening';

-- ======================
-- MARKET QUOTES (cache)
-- ======================

CREATE TABLE IF NOT EXISTS market_quotes (
    id SERIAL NOT NULL,
    isin VARCHAR(12),
    symbol VARCHAR(32),
    name VARCHAR(255),
    instrument_type VARCHAR(32),
    currency VARCHAR(8),
    last_price NUMERIC(18, 6),
    previous_close NUMERIC(18, 6),
    source VARCHAR(20),
    fetched_at TIMESTAMP NOT NULL,
    quoted_at TIMESTAMP,
    price_type VARCHAR(16),
    instrument_id INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_market_quotes_instrument FOREIGN KEY (instrument_id) REFERENCES instruments (id)
);

CREATE UNIQUE INDEX ix_market_quotes_isin
ON market_quotes (isin)
WHERE instrument_id IS NULL AND isin IS NOT NULL;

CREATE UNIQUE INDEX uq_market_quotes_instrument
ON market_quotes (instrument_id)
WHERE instrument_id IS NOT NULL;

-- ======================
-- HOUSEHOLD MEMBERSHIP
-- ======================

CREATE TABLE IF NOT EXISTS households_members (
    id SERIAL NOT NULL,
    role VARCHAR(7) NOT NULL,
    active BOOLEAN NOT NULL,
    household_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_households_members_household_id FOREIGN KEY (household_id) REFERENCES households (id),
    CONSTRAINT fk_households_members_user_id FOREIGN KEY (user_id) REFERENCES users (id)
);

-- ======================
-- CATEGORY RULES (auto-categorization)
-- ======================

CREATE TABLE IF NOT EXISTS category_rules (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    condition_json JSONB NOT NULL,
    category_id INTEGER NOT NULL,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_category_rules_category_id FOREIGN KEY (category_id) REFERENCES expenses_categories (id)
);

CREATE TABLE IF NOT EXISTS source_rules (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    source_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_source_rules_source_id FOREIGN KEY (source_id) REFERENCES sources (id),
    CONSTRAINT fk_source_rules_category_id FOREIGN KEY (category_id) REFERENCES expenses_categories (id)
);

-- ======================
-- CARDS
-- ======================

CREATE TABLE IF NOT EXISTS cards (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    last_four VARCHAR(4),
    brand VARCHAR(32),
    type VARCHAR(16),
    balance NUMERIC(20, 10),
    credit_limit NUMERIC(20, 10),
    active BOOLEAN NOT NULL,
    account_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_cards_account_id FOREIGN KEY (account_id) REFERENCES accounts (id)
);

-- ======================
-- IMPORT MANAGEMENT
-- ======================

CREATE TABLE IF NOT EXISTS import_origins (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    type VARCHAR(32),
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS import_profiles (
    id SERIAL NOT NULL,
    name VARCHAR NOT NULL,
    description VARCHAR,
    config_json JSONB,
    active BOOLEAN NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id)
);

-- ======================
-- FINANCIAL SUMMARIES
-- ======================

CREATE TABLE IF NOT EXISTS financials_summaries (
    id SERIAL NOT NULL,
    date DATE NOT NULL,
    total_income NUMERIC NOT NULL,
    total_expenses NUMERIC NOT NULL,
    total_savings NUMERIC NOT NULL,
    total_investments NUMERIC NOT NULL,
    net_worth NUMERIC NOT NULL,
    user_id INTEGER NOT NULL,
    household_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT now(),
    updated_at TIMESTAMP NOT NULL DEFAULT now(),
    deleted_at TIMESTAMP,
    PRIMARY KEY (id),
    CONSTRAINT fk_summaries_user_id FOREIGN KEY (user_id) REFERENCES users (id),
    CONSTRAINT fk_summaries_household_id FOREIGN KEY (household_id) REFERENCES households (id)
);


COMMIT;
