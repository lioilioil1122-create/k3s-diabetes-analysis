#!/bin/bash
# 三方性能对比：同一份 analysis.py、同一份数据，三种运行环境各跑 3 次，取中位数。
# 用法：bash /root/diabetes/perf_test.sh
#
# 口径说明：
#   计算耗时 = analysis.py 自己在日志里打印的“用时”，不含解释器/容器/调度启动
#   端到端   = 从发起命令到结果返回的墙钟时间
#   两者之差 = 启动与编排开销（这正是三种环境的本质差别）

set -u
cd /root/diabetes || exit 1
[ -f /root/.pvenv ] && . /root/.pvenv
[ -z "${PVPATH:-}" ] && { echo "PVPATH 未设置，先执行 source /root/.pvenv"; exit 1; }

RUNS=${RUNS:-3}
IMG=diabetes-analysis:v3

# 从日志里抠“用时：x.xx 秒”的数字
pick() { sed -n 's/.*用时：\([0-9][0-9.]*\).*/\1/p' | tail -1; }
# 取中位数
median() { printf "%s\n" "$@" | sort -n | awk '{a[NR]=$1} END{ if(NR%2) print a[(NR+1)/2]; else printf "%.2f", (a[NR/2]+a[NR/2+1])/2 }'; }

echo "================================================================"
echo " 三方性能对比  每组 $RUNS 次  数据量 253680 条"
echo "================================================================"

hc=(); he=(); dc=(); de=(); kc=(); ke=()

for i in $(seq 1 "$RUNS"); do
  # ---------- ① 宿主机直跑 ----------
  s=$(date +%s%N)
  out=$(DATA_DIR="$PVPATH" python3.11 analysis.py 2>&1)
  e=$(date +%s%N)
  c=$(printf '%s\n' "$out" | pick); ms=$(( (e-s)/1000000 ))
  hc+=("$c"); he+=("$ms")
  echo "① 宿主机直跑  第${i}次  计算 ${c}s  端到端 ${ms}ms"

  # ---------- ② docker run ----------
  s=$(date +%s%N)
  out=$(docker run --rm -v "$PVPATH":/data -e DATA_DIR=/data "$IMG" python analysis.py 2>&1)
  e=$(date +%s%N)
  c=$(printf '%s\n' "$out" | pick); ms=$(( (e-s)/1000000 ))
  dc+=("$c"); de+=("$ms")
  echo "② docker run  第${i}次  计算 ${c}s  端到端 ${ms}ms"

  # ---------- ③ K8s Job ----------
  s=$(date +%s%N)
  k3s kubectl -n diabetes delete job analysis --ignore-not-found >/dev/null 2>&1
  k3s kubectl apply -f k8s/10-job.yaml >/dev/null 2>&1
  k3s kubectl -n diabetes wait --for=condition=complete job/analysis --timeout=600s >/dev/null 2>&1
  out=$(k3s kubectl -n diabetes logs job/analysis 2>&1)
  e=$(date +%s%N)
  c=$(printf '%s\n' "$out" | pick); ms=$(( (e-s)/1000000 ))
  kc+=("$c"); ke+=("$ms")
  echo "③ K8s Job     第${i}次  计算 ${c}s  端到端 ${ms}ms"
  echo "----------------------------------------------------------------"
done

hcm=$(median "${hc[@]}"); hem=$(median "${he[@]}")
dcm=$(median "${dc[@]}"); dem=$(median "${de[@]}")
kcm=$(median "${kc[@]}"); kem=$(median "${ke[@]}")

gap() { awk -v e="$1" -v c="$2" 'BEGIN{printf "%d", e - c*1000}'; }

echo ""
echo "================ 中位数汇总（填进报告 5.7 节） ================"
printf "%-16s %-12s %-12s %-12s\n" "环境" "端到端(ms)" "脚本内部计算(s)" "差额(ms)"
printf "%-16s %-12s %-12s %-12s\n" "宿主机直跑"  "$hem" "$hcm" "$(gap "$hem" "$hcm")"
printf "%-16s %-12s %-12s %-12s\n" "docker run"  "$dem" "$dcm" "$(gap "$dem" "$dcm")"
printf "%-16s %-12s %-12s %-12s\n" "K8s Job"     "$kem" "$kcm" "$(gap "$kem" "$kcm")"
echo "================================================================"
echo "结论口径：三者计算列基本一致，差额列才是环境差异；"
echo "          端到端之差主要来自容器启动与调度开销，不来自计算本身。"
