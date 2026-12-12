# -*- coding: utf-8 -*-
"""极简看板：/api/stats 返回最新统计，/ 返回单页图表。

不引 matplotlib、不引前端框架，纯 CSS 画条，避免容器内中文字体问题。

【部署期修正 2026-12-12】
1) 柱子宽度改按 .track 轨道计算。原写法 width:100% 在 flex 行里等于整行宽度，
   会把左侧标签和右侧数字一起挤出卡片，导致任何 >=25% 的数值（如高血压组 26.40%）看不见。
2) “样本总量”改读 meta.total_ingested 实时值，并显示已入库分片数。
   原写法读 stats.total_rows，只有 analysis Job 跑完才更新，刷新页面不会增长，
   与页面底部“刷新即可看到最新结果”的说明矛盾。
"""

import os
import sqlite3

from flask import Flask, Response, jsonify

import common

app = Flask(__name__)

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>糖尿病体检数据分析看板</title>
<style>
 body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;padding:28px;
      background:#f6f7f9;color:#1f2328}
 h1{font-size:22px;margin:0 0 4px}
 .sub{color:#6b7280;font-size:13px;margin-bottom:22px}
 .sub2{color:#6b7280;font-size:12px;margin:2px 0 10px}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
 .card{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:18px}
 .card h2{font-size:14px;margin:0 0 14px;color:#374151;font-weight:600}
 .kpi{font-size:30px;font-weight:600;margin-bottom:2px}
 .kpi small{font-size:13px;color:#6b7280;font-weight:400;margin-left:6px}
 .row{display:flex;align-items:center;margin:8px 0;font-size:13px}
 .row span:first-child{width:110px;color:#4b5563;flex:none}
 .track{flex:1;height:16px;background:#eef1f4;border-radius:3px;overflow:hidden}
 .bar{height:16px;background:#3b82f6;border-radius:3px}
 .bar.alt{background:#ef4444}
 .val{margin-left:8px;color:#111827;font-variant-numeric:tabular-nums;flex:none}
 .note{font-size:12px;color:#9ca3af;margin-top:16px}
</style></head><body>
<h1>糖尿病体检数据分析看板</h1>
<div class="sub">数据来源：CDC BRFSS 2015 ｜ 统计结果更新于 {{ s.updated }} ｜ 分析用时 {{ s.duration }} 秒</div>
<div class="grid">
  <div class="card">
    <h2>样本总量</h2>
    <div class="kpi">{{ s.ingested }}<small>条（已采集入库）</small></div>
    <div class="sub2">已入库 {{ s.shards }} / {{ s.shard_total }} 片 ｜ 最近一次分析参与 {{ s.total }} 条</div>
    <div class="row"><span>总体患病率</span><div class="track"><div class="bar" style="width:{{ s.prev_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.prev) }}%</span></div>
    <div class="row"><span>95% 置信区间</span><span class="val">{{ "%.2f"|format(s.prev_lo) }}% - {{ "%.2f"|format(s.prev_hi) }}%</span></div>
  </div>
  <div class="card">
    <h2>高血压与糖尿病</h2>
    <div class="row"><span>有高血压</span><div class="track"><div class="bar alt" style="width:{{ s.ht_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.ht) }}%</span></div>
    <div class="row"><span>无高血压</span><div class="track"><div class="bar alt" style="width:{{ s.noht_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.noht) }}%</span></div>
    <div class="note">相对风险 {{ "%.2f"|format(s.rr) }} 倍 ｜ 卡方 p = {{ s.p_text }}</div>
  </div>
  <div class="card">
    <h2>BMI 分组患病率</h2>
    <div class="row"><span>偏瘦</span><div class="track"><div class="bar" style="width:{{ s.thin_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.thin) }}%</span></div>
    <div class="row"><span>正常</span><div class="track"><div class="bar" style="width:{{ s.normal_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.normal) }}%</span></div>
    <div class="row"><span>超重</span><div class="track"><div class="bar" style="width:{{ s.over_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.over) }}%</span></div>
    <div class="row"><span>肥胖</span><div class="track"><div class="bar" style="width:{{ s.obese_w }}%"></div></div><span class="val">{{ "%.2f"|format(s.obese) }}%</span></div>
  </div>
  <div class="card">
    <h2>双因素叠加</h2>
    <div class="kpi">{{ "%.2f"|format(s.cross_max) }}%<small>最高（肥胖 + 高血压）</small></div>
    <div class="kpi" style="font-size:22px;color:#6b7280">{{ "%.2f"|format(s.cross_min) }}%<small>最低（正常体重 + 无高血压）</small></div>
  </div>
</div>
<div class="note">样本总量与采集进度随定时摄取实时增长（每分钟一片）；患病率等统计指标取自最近一次分析任务（analysis Job）的运行结果。</div>
</body></html>"""


def shard_total():
    try:
        return len([n for n in os.listdir(common.SHARD_DIR)
                    if n.startswith("part_") and n.endswith(".csv")])
    except OSError:
        return 0


def latest_stats():
    conn = common.connect()
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM stats ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    total = row["total_rows"] or 0
    total_ingested = int(common.get_meta(conn, "total_ingested", "0") or 0)
    shard = int(common.get_meta(conn, "next_shard", "0") or 0)
    return {
        "total_rows": total,
        "ingested_rows": total_ingested,
        "shards_ingested": shard,
        "prevalence": row["prevalence"],
        "prevalence_ci": [row["prev_lo"], row["prev_hi"]],
        "ht": {"rate": row["ht_rate"], "ci": [row["ht_lo"], row["ht_hi"]]},
        "noht": {"rate": row["noht_rate"], "ci": [row["noht_lo"], row["noht_hi"]]},
        "bmi": {
            "thin": row["bmi_thin"], "normal": row["bmi_normal"],
            "over": row["bmi_over"], "obese": row["bmi_obese"],
        },
        "cross": {"max": row["cross_max"], "min": row["cross_min"]},
        "chi2": row["chi2"],
        "p_value": row["p_value"],
        "duration_sec": row["duration_sec"],
        "updated_at": row["created_at"],
    }


@app.route("/api/stats")
def api_stats():
    data = latest_stats()
    if data is None:
        return jsonify({"error": "暂无分析结果，请先运行 analysis.py"}), 404
    return jsonify(data)


@app.route("/api/healthz")
def healthz():
    return jsonify({"ok": True})


@app.route("/")
def index():
    data = latest_stats()
    if data is None:
        return Response("<h3>暂无分析结果，先运行一次 analysis.py</h3>",
                        mimetype="text/html; charset=utf-8")
    scale = 25.0
    ctx = {
        "s": {
            "total": f"{data['total_rows']:,}",
            "ingested": f"{data['ingested_rows']:,}",
            "shards": data["shards_ingested"],
            "shard_total": shard_total(),
            "prev": data["prevalence"], "prev_lo": data["prevalence_ci"][0],
            "prev_hi": data["prevalence_ci"][1],
            "prev_w": min(100, data["prevalence"] / scale * 100),
            "ht": data["ht"]["rate"], "noht": data["noht"]["rate"],
            "ht_w": min(100, data["ht"]["rate"] / scale * 100),
            "noht_w": min(100, data["noht"]["rate"] / scale * 100),
            "rr": data["ht"]["rate"] / data["noht"]["rate"] if data["noht"]["rate"] else 0,
            "p_text": f"{data['p_value']:.2e}" if data["p_value"] is not None else "-",
            "thin": data["bmi"]["thin"], "normal": data["bmi"]["normal"],
            "over": data["bmi"]["over"], "obese": data["bmi"]["obese"],
            "thin_w": min(100, data["bmi"]["thin"] / scale * 100),
            "normal_w": min(100, data["bmi"]["normal"] / scale * 100),
            "over_w": min(100, data["bmi"]["over"] / scale * 100),
            "obese_w": min(100, data["bmi"]["obese"] / scale * 100),
            "cross_max": data["cross"]["max"], "cross_min": data["cross"]["min"],
            "duration": data["duration_sec"], "updated": data["updated_at"],
        }
    }
    from jinja2 import Template
    html = Template(PAGE).render(**ctx)
    return Response(html, mimetype="text/html; charset=utf-8")


if __name__ == "__main__":
    common.ensure_schema(common.connect())
    app.run(host="0.0.0.0", port=8000)
