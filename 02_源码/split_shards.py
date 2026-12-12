# -*- coding: utf-8 -*-
"""把完整 CSV 切成分片，用于模拟持续采集。

在 ECS 上运行（宿主机 Python 3.12 已带 pandas）：
  /opt/python3.12/bin/python3 split_shards.py <源CSV> <输出目录> [每片行数]
"""

import os
import sys

import pandas as pd


def main():
    if len(sys.argv) < 3:
        print("用法：python split_shards.py <源CSV> <输出目录> [每片行数]")
        return 1

    src = sys.argv[1]
    out_dir = sys.argv[2]
    size = int(sys.argv[3]) if len(sys.argv) > 3 else 10000

    df = pd.read_csv(src)
    os.makedirs(out_dir, exist_ok=True)

    # 清掉旧分片，避免上次残留导致行数翻倍
    for name in os.listdir(out_dir):
        if name.startswith("part_") and name.endswith(".csv"):
            os.remove(os.path.join(out_dir, name))

    index = 0
    for start in range(0, len(df), size):
        part = df.iloc[start:start + size]
        path = os.path.join(out_dir, "part_%02d.csv" % index)
        part.to_csv(path, index=False)
        print("写出 %s  行数 %d" % (path, len(part)))
        index += 1

    print("完成：共 %d 片，总行数 %d" % (index, len(df)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
