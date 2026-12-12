# -*- coding: utf-8 -*-
"""共享模块：路径约定、建表、统计函数。

被 analysis.py / ingest.py / app.py 共同引用。
所有路径默认落在 PVC 挂载点 /data 下，容器内外一致。
"""

import math
import os
import sqlite3

DATA_DIR = os.environ.get("DATA_DIR", "/data")
SHARD_DIR = os.environ.get("SHARD_DIR", os.path.join(DATA_DIR, "shards"))
DB_PATH = os.environ.get("DB_PATH", os.path.join(DATA_DIR, "db", "analysis.db"))

# BRFSS 2015 全部 22 个字段原样入库，便于随时补算其它维度
SCHEMA = """
CREATE TABLE IF NOT EXISTS detail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_shard INTEGER NOT NULL,
    Diabetes_binary REAL, HighBP REAL, HighChol REAL, CholCheck REAL,
    BMI REAL, Smoker REAL, Stroke REAL, HeartDiseaseorAttack REAL,
    PhysActivity REAL, Fruits REAL, Veggies REAL, HvyAlcoholConsump REAL,
    AnyHealthcare REAL, NoDocbcCost REAL, GenHlth REAL, MentHlth REAL,
    PhysHlth REAL, DiffWalk REAL, Sex REAL, Age REAL, Education REAL, Income REAL
);

CREATE INDEX IF NOT EXISTS idx_detail_shard ON detail(source_shard);

CREATE TABLE IF NOT EXISTS detail_meta (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shard INTEGER NOT NULL,
    rows INTEGER NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stats (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    total_rows INTEGER,
    prevalence REAL,
    prev_lo REAL, prev_hi REAL,
    ht_rate REAL, ht_lo REAL, ht_hi REAL,
    noht_rate REAL, noht_lo REAL, noht_hi REAL,
    bmi_thin REAL, bmi_normal REAL, bmi_over REAL, bmi_obese REAL,
    cross_max REAL, cross_min REAL,
    chi2 REAL, p_value REAL,
    duration_sec REAL
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect():
    """打开数据库连接，开启 WAL 以便摄取与计算可以并发。"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def ensure_schema(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )
    conn.commit()


def wilson(k, n, z=1.96):
    """比例的 Wilson 95% 置信区间，返回百分数，不依赖 scipy。"""
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    lo = max(0.0, center - half) * 100
    hi = min(1.0, center + half) * 100
    return (round(lo, 2), round(hi, 2))


def chi2_2x2(a, b, c, d):
    """2x2 列联表卡方检验。df=1，p 值有闭合解 p = erfc(sqrt(chi2/2))。"""
    n = a + b + c + d
    den = (a + b) * (c + d) * (a + c) * (b + d)
    if n == 0 or den == 0:
        return (float("nan"), float("nan"))
    chi2 = n * (a * d - b * c) ** 2 / den
    p = math.erfc(math.sqrt(chi2 / 2.0))
    return (round(chi2, 2), p)


def env_float(name, default):
    value = os.environ.get(name)
    try:
        return float(value) if value not in (None, "") else float(default)
    except ValueError:
        return float(default)
