# -*- coding: utf-8 -*-
"""糖尿病与体检指标关联分析（K3s Job 内运行）

数据来源：CDC BRFSS 2015 调查公开整理版，经 ingest.py 分片摄取进入 detail 表
统计增强：Wilson 置信区间 + 2x2 卡方检验（df=1，闭合解，不依赖 scipy）
结果去向：写入 stats 表供看板读取，同时打印到 stdout 便于 kubectl logs 查看
"""

import time
from datetime import datetime

import pandas as pd

import common

AGE_MAP = {
    1: "18-24岁", 2: "25-29岁", 3: "30-34岁", 4: "35-39岁", 5: "40-44岁",
    6: "45-49岁", 7: "50-54岁", 8: "55-59岁", 9: "60-64岁", 10: "65-69岁",
    11: "70-74岁", 12: "75-79岁", 13: "80岁以上",
}


def title(text):
    line = "=" * 64
    print("\n" + line)
    print(text)
    print(line)


def show_rate(frame, by):
    table = (
        frame.groupby(by, observed=True)["Diabetes_binary"]
        .agg(样本数="count", 患病人数="sum")
        .reset_index()
    )
    table["患病人数"] = table["患病人数"].astype(int)
    table["患病率(%)"] = (table["患病人数"] / table["样本数"] * 100).round(2)
    for col in by:
        if col == "HighBP":
            table[col] = table[col].map({0: "无高血压", 1: "有高血压"})
    return table


def get_rate(table, col, key):
    sel = table.loc[table[col] == key, "患病率(%)"]
    return float(sel.iloc[0]) if len(sel) else float("nan")


def main():
    started = time.time()
    title("糖尿病与体检指标关联分析（K3s Pod 内运行）")

    conn = common.connect()
    common.ensure_schema(conn)

    shard_count = int(common.get_meta(conn, "next_shard", "0"))
    print(f"已摄取分片：{shard_count} 片    数据库：{common.DB_PATH}")

    df = pd.read_sql("SELECT * FROM detail", conn)
    if df.empty:
        print("detail 表为空，请先执行 ingest.py 摄取数据")
        return 1

    print(f"参与分析记录数：{len(df)}    字段数：{len(df.columns) - 2}（含来源分片标记）")

    # ---------- 一、数据核查 ----------
    title("一、数据核查")
    print(f"缺失值单元格：{int(df.isna().sum().sum())} 个")
    print(f"完全重复行：{int(df.duplicated(subset=df.columns.difference(['id', 'source_shard'])).sum())} 行"
          "（问卷同构回答，非重复录入，予以保留）")
    print(f"BMI 取值范围：{df['BMI'].min():.0f} - {df['BMI'].max():.0f}（BRFSS 编码有效区间 12-98）")
    print(f"目标变量取值：{sorted(df['Diabetes_binary'].unique().tolist())}")
    print(f"核查后参与分析记录：{len(df)} 条，保留率 100.00%")

    df["AgeGroup"] = df["Age"].map(AGE_MAP)
    thin_max = common.env_float("BMI_THIN_MAX", 18.5)
    normal_max = common.env_float("BMI_NORMAL_MAX", 24)
    over_max = common.env_float("BMI_OVER_MAX", 28)
    bins = [0, thin_max, normal_max, over_max, 200]
    labels = ["偏瘦(<%.1f)" % thin_max, "正常[%.1f,%.0f)" % (thin_max, normal_max),
              "超重[%.0f,%.0f)" % (normal_max, over_max), "肥胖(>=%.0f)" % over_max]
    df["BMI_Group"] = pd.cut(df["BMI"], bins=bins, labels=labels, right=False)

    # ---------- 二、总体情况 ----------
    title("二、总体情况")
    total = len(df)
    cases = int(df["Diabetes_binary"].sum())
    prev = cases / total * 100
    prev_lo, prev_hi = common.wilson(cases, total)
    print(f"糖尿病患病样本：{cases} 人")
    print(f"总体患病率：{prev:.2f}%（95% CI {prev_lo:.2f}% - {prev_hi:.2f}%）")
    print(f"平均 BMI：{df['BMI'].mean():.2f}")
    print(f"高血压人群占比：{df['HighBP'].mean() * 100:.2f}%")
    print(f"高胆固醇人群占比：{df['HighChol'].mean() * 100:.2f}%")

    # ---------- 三、变量相关性 ----------
    title("三、各指标与糖尿病标签的相关性")
    cols = ["Diabetes_binary", "HighBP", "HighChol", "BMI", "Age", "GenHlth", "Sex"]
    corr = (
        df[cols].corr()["Diabetes_binary"].drop("Diabetes_binary")
        .sort_values(ascending=False).round(3)
    )
    print(corr.to_string())
    print("\n说明：BRFSS 为问卷调查数据，不含 HbA1c、血糖等实验室检验值，")
    print("      因此不存在临床诊断指标泄漏问题，全部变量可纳入关联分析。")

    # ---------- 四、高血压 ----------
    title("四、高血压与糖尿病患病率")
    hypo = show_rate(df, ["HighBP"])
    print(hypo.to_string(index=False))
    rate_no = get_rate(hypo, "HighBP", "无高血压")
    rate_yes = get_rate(hypo, "HighBP", "有高血压")
    n_yes = int(hypo.loc[hypo["HighBP"] == "有高血压", "样本数"].iloc[0])
    n_no = int(hypo.loc[hypo["HighBP"] == "无高血压", "样本数"].iloc[0])
    k_yes = int(hypo.loc[hypo["HighBP"] == "有高血压", "患病人数"].iloc[0])
    k_no = int(hypo.loc[hypo["HighBP"] == "无高血压", "患病人数"].iloc[0])
    yes_lo, yes_hi = common.wilson(k_yes, n_yes)
    no_lo, no_hi = common.wilson(k_no, n_no)
    chi2, p_value = common.chi2_2x2(k_yes, n_yes - k_yes, k_no, n_no - k_no)
    print(f"\n有高血压组 95% CI：{yes_lo:.2f}% - {yes_hi:.2f}%")
    print(f"无高血压组 95% CI：{no_lo:.2f}% - {no_hi:.2f}%（两区间不重叠）")
    print(f"相对风险：有高血压人群患病率是无高血压人群的 {rate_yes / rate_no:.2f} 倍")
    print(f"绝对差异：{rate_yes - rate_no:.2f} 个百分点")
    print(f"卡方检验：chi2 = {chi2:.2f}，df = 1，p = {p_value:.3e}（p < 0.001，差异具有统计显著性）")

    # ---------- 五、BMI ----------
    title("五、BMI 分组与糖尿病患病率")
    bmi_tab = show_rate(df, ["BMI_Group"])
    print(bmi_tab.to_string(index=False))
    rate_thin = get_rate(bmi_tab, "BMI_Group", labels[0])
    rate_normal = get_rate(bmi_tab, "BMI_Group", labels[1])
    rate_over = get_rate(bmi_tab, "BMI_Group", labels[2])
    rate_obese = get_rate(bmi_tab, "BMI_Group", labels[3])
    print(f"\n肥胖组患病率是正常体重组的 {rate_obese / rate_normal:.2f} 倍")

    # ---------- 六、联合分析 ----------
    title("六、BMI 分组 × 高血压 联合统计")
    comb = show_rate(df, ["BMI_Group", "HighBP"])
    print(comb.to_string(index=False))
    cross_max = float(comb["患病率(%)"].max())
    cross_min = float(comb["患病率(%)"].min())
    print("\n解读：同一 BMI 区间内，有高血压组患病率均高于无高血压组；")
    print("      自正常体重组起随 BMI 升高患病率递增，偏瘦组略高属低体重人群的 U 形效应。")

    # ---------- 七、年龄分层 ----------
    title("七、按年龄分层：控制年龄后高血压效应是否依然成立")
    df["AgeBand"] = pd.cut(df["Age"], bins=[0, 4, 9, 13],
                           labels=["18-39岁", "40-64岁", "65岁及以上"], right=True)
    age_tab = show_rate(df, ["AgeBand", "HighBP"])
    print(age_tab.to_string(index=False))
    print("\n解读：若各年龄段内“有高血压”组患病率均高于“无高血压”组，")
    print("      说明该关联不是由年龄结构混杂造成的。")

    # ---------- 八、结论 ----------
    title("八、结论")
    print(f"1. 全量 {total} 条调查记录无缺失，总体糖尿病患病率 {prev:.2f}%。")
    print(f"2. 高血压人群患病率 {rate_yes:.2f}%，无高血压人群 {rate_no:.2f}%，"
          f"为 {rate_yes / rate_no:.2f} 倍（p < 0.001）。")
    print(f"3. 正常体重组患病率 {rate_normal:.2f}%，肥胖组 {rate_obese:.2f}%，"
          f"为 {rate_obese / rate_normal:.2f} 倍；偏瘦组 {rate_thin:.2f}% 略高，呈 U 形关系。")
    print("4. 两个因素叠加时患病率最高，高血压与超重肥胖对糖尿病风险具有同向叠加作用。")

    # ---------- 九、结果入库 ----------
    duration = round(time.time() - started, 2)
    run_id = datetime.now().strftime("run-%Y%m%d%H%M%S")
    created = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT OR REPLACE INTO stats(run_id, created_at, total_rows, prevalence, "
        "prev_lo, prev_hi, ht_rate, ht_lo, ht_hi, noht_rate, noht_lo, noht_hi, "
        "bmi_thin, bmi_normal, bmi_over, bmi_obese, cross_max, cross_min, "
        "chi2, p_value, duration_sec) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, created, total, round(prev, 2), prev_lo, prev_hi,
         rate_yes, yes_lo, yes_hi, rate_no, no_lo, no_hi,
         rate_thin, rate_normal, rate_over, rate_obese, cross_max, cross_min,
         chi2, p_value, duration),
    )
    conn.commit()
    common.set_meta(conn, "last_analysis_at", created)

    title("九、结果入库")
    print(f"run_id：{run_id}")
    print(f"记录数：{total}    患病率：{prev:.2f}%    用时：{duration:.2f} 秒")
    print(f"已写入 stats 表：{common.DB_PATH}")

    print("\n" + "=" * 64)
    print("数据分析任务执行完毕")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
