FROM python:3.11-slim

WORKDIR /app

# 国内源加速依赖安装；pandas 用于计算，flask 用于看板
RUN pip install --no-cache-dir pandas==2.2.2 flask==3.0.3 \
    -i https://pypi.tuna.tsinghua.edu.cn/simple

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    LANG=C.UTF-8 \
    DATA_DIR=/data

# 镜像内只放代码，数据由 PVC 外挂
COPY common.py analysis.py ingest.py app.py ./

EXPOSE 8000

CMD ["python", "analysis.py"]
