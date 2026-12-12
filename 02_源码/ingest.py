# -*- coding: utf-8 -*-
"""分片摄取：按游标读取下一片 CSV 写入 detail 表。

由 CronJob 每分钟触发一次；也可手动触发（kubectl create job --from=cronjob/ingest）。
同一分片重复执行会跳过，保证幂等。
"""

import os
import sys
from datetime import datetime

import pandas as pd

import common


def shards():
    if not os.path.isdir(common.SHARD_DIR):
        return []
    names = [n for n in os.listdir(common.SHARD_DIR) if n.startswith("part_") and n.endswith(".csv")]
    return sorted(names)


def main():
    conn = common.connect()
    common.ensure_schema(conn)

    files = shards()
    total_shards = len(files)
    if total_shards == 0:
        print(f"[ingest] 未找到分片，检查目录 {common.SHARD_DIR}")
        return 1

    cursor = int(common.get_meta(conn, "next_shard", "0"))
    total = int(common.get_meta(conn, "total_ingested", "0"))

    if cursor >= total_shards:
        print(f"[ingest] 游标 {cursor} 已达末尾（共 {total_shards} 片），本次无新数据")
        print(f"[ingest] 库内累计 {total} 条")
        return 0

    name = files[cursor]
    path = os.path.join(common.SHARD_DIR, name)

    already = conn.execute(
        "SELECT COUNT(*) FROM detail WHERE source_shard = ?", (cursor,)
    ).fetchone()[0]
    if already:
        print(f"[ingest] 分片 {cursor:02d}（{name}）已入库 {already} 条，跳过")
        common.set_meta(conn, "next_shard", cursor + 1)
        return 0

    df = pd.read_csv(path)
    df.insert(0, "source_shard", cursor)
    df.to_sql("detail", conn, if_exists="append", index=False)

    rows = len(df)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO detail_meta(shard, rows, ingested_at) VALUES(?, ?, ?)",
        (cursor, rows, now),
    )
    total += rows
    common.set_meta(conn, "next_shard", cursor + 1)
    common.set_meta(conn, "total_ingested", total)
    common.set_meta(conn, "last_ingest_at", now)
    conn.commit()

    print(f"[ingest] 分片 {cursor:02d}（{name}）入库 {rows} 条")
    print(f"[ingest] 游标推进至 {cursor + 1}/{total_shards}，库内累计 {total} 条")
    print(f"[ingest] 时间 {now}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
