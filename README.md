# 基于 K3s 的体检数据云端采集与分析系统

《云计算与大数据》课程大作业提交包
组长：邹元锐（20241003214，计科2402）　成员：林子烁（20241003195，计科2403）

本包与课程报告一一对应：报告附录 A 的复现步骤、第三章的运行截图、第四章的测试数据，
均可在本包内找到对应文件。

## 一、目录结构

```
大作业提交包_K3s体检数据分析/
├── README.md                    本文件：环境依赖、安装、配置、启动、验证、常见问题
├── 01_课程报告/                 最终报告（Word），含架构图、数据流图与 13 张运行截图
├── 02_源码/
│   ├── Dockerfile               镜像构建文件
│   ├── common.py                路径约定、建表、Wilson 置信区间、卡方检验
│   ├── split_shards.py          按 10000 行切分原始 CSV
│   ├── ingest.py                分片摄取：一次写一片、推进游标
│   ├── analysis.py              全量统计并写入 stats 表
│   ├── app.py                   Flask 看板（/api/stats、/api/healthz）
│   ├── fig_local.py             本机出图脚本（不在容器内运行）
│   ├── perf_test.sh             三环境性能对比脚本
│   └── k8s/                     10 个部署清单，按文件名编号顺序执行
├── 03_截图/                     22 张运行证据截图，按“编号_内容”命名
├── 04_图表/                     报告用图：架构图、数据流图、三张统计图
├── 05_运行日志/                 全量分析日志、三环境性能对比原始输出
└── 06_数据说明.md               数据来源、字段、规模与校验方法
```

## 二、环境要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Alibaba Cloud Linux 3 / Ubuntu 20.04 及以上（本项目实测 Alibaba Cloud Linux 3） |
| 规格 | 2 vCPU / 3.5 GiB 内存 / 40 GB 系统盘（最低 2 vCPU / 3 GiB） |
| 容器编排 | K3s v1.37.3（自带 containerd、kubectl、metrics-server） |
| 构建工具 | docker（仅用于构建镜像，集群运行时是 containerd） |
| 网络 | 需能访问镜像站下载数据集；无法直连 Docker Hub，故全部镜像本地构建后导入 |

## 三、部署步骤

以下命令在服务器上以 root 身份逐行执行。

### 1. 安装 K3s 并确认节点就绪

```bash
curl -sfL https://rancher-mirror.rancher.cn/k3s/k3s-install.sh | INSTALL_K3S_MIRROR=cn sh -
k3s kubectl get nodes -o wide
k3s kubectl get pods -A
```

### 2. 安装 docker（只用来构建镜像）

```bash
dnf install -y docker && systemctl enable --now docker
```

### 3. 准备代码与数据

```bash
mkdir -p /root/diabetes && cd /root/diabetes
# 把本包的 02_源码/* 与 02_源码/k8s/ 上传到 /root/diabetes
wget https://hf-mirror.com/datasets/jason1966/alexteboul_diabetes-health-indicators-dataset/resolve/main/diabetes_binary_health_indicators_BRFSS2015.csv
wc -l diabetes_binary_health_indicators_BRFSS2015.csv    # 期望 253681（含表头）
```

### 4. 创建命名空间、配额、持久卷、配置与密钥

```bash
k3s kubectl apply -f k8s/00-namespace.yaml
k3s kubectl apply -f k8s/01-resourcequota.yaml
k3s kubectl apply -f k8s/02-pvc.yaml
k3s kubectl apply -f k8s/10-configmap.yaml
# 先把 k8s/03-secret.yaml 里的 API_TOKEN 改成自己的值，再执行下一行
k3s kubectl apply -f k8s/03-secret.yaml
```

### 5. 触发持久卷绑定

local-path 的绑定模式是 WaitForFirstConsumer，没有 Pod 挂载时会一直 Pending：

```bash
k3s kubectl apply -f k8s/01b-pvc-warmer.yaml
k3s kubectl -n diabetes get pvc          # 期望 STATUS 为 Bound
k3s kubectl -n diabetes delete pod pvc-warmer
```

### 6. 构建镜像并导入 containerd

```bash
docker build -t diabetes-analysis:v3 .
docker save diabetes-analysis:v3 -o diabetes-analysis-v3.tar
k3s ctr images import diabetes-analysis-v3.tar
k3s ctr images ls | grep diabetes-analysis
```

### 7. 切分数据分片（在镜像内执行，容器已装 pandas）

```bash
PVPATH=$(k3s kubectl get pv $(k3s kubectl -n diabetes get pvc diabetes-data -o jsonpath="{.spec.volumeName}") -o jsonpath="{.spec.local.path}{.spec.hostPath.path}")
echo "$PVPATH"
docker run --rm -v /root/diabetes:/src:ro -v "$PVPATH":/data --entrypoint python diabetes-analysis:v3 /src/split_shards.py
```

期望输出：`完成：共 26 片，总行数 253680`。

### 8. 部署定时采集与看板

```bash
k3s kubectl apply -f k8s/11-cronjob.yaml
k3s kubectl apply -f k8s/20-web.yaml
k3s kubectl apply -f k8s/21-hpa.yaml
```

### 9. 首次摄取验收，然后放开定时器

```bash
k3s kubectl -n diabetes create job once-ingest-00 --from=cronjob/ingest
k3s kubectl -n diabetes logs -f job/once-ingest-00
k3s kubectl -n diabetes patch cronjob ingest --type merge -p '{"spec":{"suspend":false}}'
```

### 10. 全量分析

```bash
k3s kubectl apply -f k8s/12-job-analysis.yaml
k3s kubectl -n diabetes logs -f job/analysis
```

### 11. 访问看板

安全组放行 30081 端口后，浏览器打开 `http://<ECS公网IP>:30081`。

## 四、验证清单（6 条全过即可判项目可用）

```bash
k3s kubectl -n diabetes get pvc
k3s kubectl -n diabetes get pods
k3s kubectl -n diabetes get hpa
curl -s http://127.0.0.1:30081/api/healthz
curl -s http://127.0.0.1:30081/api/stats
```

1. `get pvc`：`diabetes-data` 为 **Bound**；
2. `get pods`：看板 Pod 为 **1/1 Running**，分析 Job 为 **Completed**；
3. `get hpa`：TARGETS 低于 60%，REPLICAS 为 1；
4. `/api/healthz` 返回 **200**；
5. `/api/stats` 返回 `total_rows=253680`、`prevalence=13.93`、`chi2=17563.98`、`shards_ingested=26`；
6. 看板页面显示“已入库 253,680 条 / 26 片”，并呈现患病率、两组对比、BMI 分层与交叉结果。

## 五、常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| PVC 一直 Pending | local-path 为 WaitForFirstConsumer | 执行第 5 步的临时挂载 Pod，绑定后删除 |
| 取 `$PVPATH` 为空 | 新版 local-path 字段是 `spec.local.path` 而非 `spec.hostPath.path` | 用 `{.spec.local.path}{.spec.hostPath.path}` 拼接兼容 |
| 镜像拉取失败 HTTP 000 | 无法直连 Docker Hub | 本地 build 后 `ctr images import`，清单内 `imagePullPolicy: Never` |
| 明细行数变成 263680 | 定时任务与手工任务并发，同一分片入库两遍 | 首次验收阶段保持 `suspend: true`，验收后再 patch 放开 |
| 看板时间早 8 小时 | 容器默认 UTC | ConfigMap 已设 `TZ=Asia/Shanghai`，改后重启负载 |
| 柱子文字被挤出卡片 | 柱宽 100% 等于整行宽度 | 已用轨道容器 + `overflow: hidden` 修复（见 app.py） |
| 三个副本后内存紧张 | limits 之和接近节点容量 | 压测与分析任务串行执行 |

## 六、说明

- 源码清单中的 `03-secret.yaml` 使用占位令牌，**提交/公开前必须替换**；
- 数据集为公开数据，不随包提供，按第 3 步命令下载即可（22 MB，253680 行）；
- 报告中的运行截图均来自本包清单在同一台云服务器上的实际执行结果。
