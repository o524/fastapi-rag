# ============================================================
# 阶段 1: 构建阶段（安装依赖，利用缓存）
# ============================================================
FROM python:3.11-slim AS builder

WORKDIR /app

# 先复制依赖文件，利用 Docker 层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ============================================================
# 阶段 2: 运行阶段（最小化镜像体积）
# ============================================================
FROM python:3.11-slim AS runtime

# 创建非 root 用户
RUN groupadd -r raguser && useradd -r -g raguser -d /app raguser

WORKDIR /app

# 从构建阶段复制已安装的依赖
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

# 复制应用代码
COPY . .

# 创建上传目录和日志目录
RUN mkdir -p uploads logs && chown -R raguser:raguser /app

# 切换到非 root 用户
USER raguser

EXPOSE 8000

# 健康检查
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# 生产模式启动（多 worker）
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--log-level", "info"]