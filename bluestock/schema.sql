CREATE TABLE IF NOT EXISTS funds (
  fund_id INTEGER PRIMARY KEY AUTOINCREMENT,
  scheme_code TEXT NOT NULL UNIQUE,
  scheme_name TEXT NOT NULL,
  amc TEXT, category TEXT, plan TEXT, launch_date DATE,
  expense_ratio REAL, aum_cr REAL, benchmark TEXT,
  closure_date DATE, is_active INTEGER DEFAULT 1,
  exit_load_pct REAL DEFAULT 0.0, min_sip_amount REAL DEFAULT 500.0,
  hold_out INTEGER DEFAULT 0, data_source TEXT DEFAULT 'amfi'
);
CREATE TABLE IF NOT EXISTS nav_history (
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  nav_date DATE NOT NULL,
  nav REAL NOT NULL CHECK (nav > 0),
  PRIMARY KEY (fund_id, nav_date)
);
CREATE INDEX IF NOT EXISTS ix_nav_date ON nav_history(nav_date);
CREATE TABLE IF NOT EXISTS benchmarks (
  benchmark_name TEXT NOT NULL,
  nav_date DATE NOT NULL,
  close_value REAL NOT NULL CHECK (close_value > 0),
  source TEXT DEFAULT 'market',
  PRIMARY KEY (benchmark_name, nav_date)
);
CREATE INDEX IF NOT EXISTS ix_benchmark_date ON benchmarks(nav_date);
CREATE TABLE IF NOT EXISTS corporate_actions (
  scheme_code TEXT NOT NULL,
  action_date DATE NOT NULL,
  action_type TEXT NOT NULL,
  ratio REAL DEFAULT 1.0,
  PRIMARY KEY (scheme_code, action_date, action_type)
);
CREATE TABLE IF NOT EXISTS sip_records (
  sip_id INTEGER PRIMARY KEY AUTOINCREMENT,
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  sip_date DATE NOT NULL, amount REAL NOT NULL CHECK (amount > 0),
  nav_at_buy REAL NOT NULL, units REAL NOT NULL,
  is_synthetic INTEGER DEFAULT 0,
  flagged INTEGER DEFAULT 0,
  flag_reason TEXT,
  UNIQUE (fund_id, sip_date, amount)
);
CREATE TABLE IF NOT EXISTS features (
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  asof_date DATE NOT NULL,
  ret_1m REAL, ret_3m REAL, ret_6m REAL, ret_12m REAL, ret_36m REAL,
  vol_12m REAL, mdd_12m REAL, sharpe_12m REAL, sortino_12m REAL,
  rank_12m_cat REAL, expense_ratio REAL, aum_log REAL, fund_age_years REAL,
  beta_12m REAL, alpha_12m REAL, consistency_36m REAL, sip_xirr_3y REAL,
  PRIMARY KEY (fund_id, asof_date)
);
CREATE TABLE IF NOT EXISTS labels (
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  asof_date DATE NOT NULL, horizon_m INTEGER NOT NULL,
  fwd_excess REAL, label INTEGER NOT NULL,
  PRIMARY KEY (fund_id, asof_date, horizon_m)
);
CREATE TABLE IF NOT EXISTS predictions (
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  asof_date DATE NOT NULL, horizon_m INTEGER NOT NULL,
  model_version TEXT NOT NULL, prob_outperform REAL NOT NULL, rank INTEGER,
  prob_std REAL, prob_low REAL, prob_high REAL, confidence_label TEXT,
  PRIMARY KEY (fund_id, asof_date, horizon_m, model_version)
);
CREATE TABLE IF NOT EXISTS portfolios (
  portfolio_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, params_json TEXT
);
CREATE TABLE IF NOT EXISTS portfolio_weights (
  portfolio_id INTEGER NOT NULL REFERENCES portfolios(portfolio_id),
  fund_id INTEGER NOT NULL REFERENCES funds(fund_id),
  weight REAL NOT NULL CHECK (weight >= 0 AND weight <= 1),
  PRIMARY KEY (portfolio_id, fund_id)
);
CREATE TABLE IF NOT EXISTS ingestion_runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL, started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  rows_read INTEGER, rows_added INTEGER, rows_rejected INTEGER, status TEXT,
  duration_s REAL DEFAULT 0.0, warnings_count INTEGER DEFAULT 0, checks_json TEXT
);
CREATE TABLE IF NOT EXISTS rejects (
  scheme_code TEXT, nav_date DATE, nav REAL, rule TEXT,
  run_id INTEGER REFERENCES ingestion_runs(run_id)
);
CREATE TABLE IF NOT EXISTS quality_flags (
  flag_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER REFERENCES ingestion_runs(run_id),
  scheme_code TEXT,
  ref_date DATE,
  rule TEXT NOT NULL,
  severity TEXT NOT NULL,
  action_taken TEXT,
  detail TEXT
);
CREATE TABLE IF NOT EXISTS macro_sip_inflows (
  month TEXT PRIMARY KEY,
  sip_inflow_crore REAL,
  active_sip_accounts_crore REAL,
  new_sip_accounts_lakh REAL,
  sip_aum_lakh_crore REAL,
  yoy_growth_pct REAL
);
