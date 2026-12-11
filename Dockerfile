FROM python:3.12-slim

ENV TZ=Asia/Shanghai
ENV PYTHONUNBUFFERED=1
# 不加这个，容器里中文日志会乱码
ENV PYTHONUTF8=1

WORKDIR /app

# bs4 解析 HTML，certifi 提供 CA 证书
# （slim 镜像没有系统 CA，不带 certifi 抓 https 会全挂）
RUN pip install --no-cache-dir beautifulsoup4 certifi

COPY fetch.py extract.py state.py notify.py main.py probe.py ./
COPY watch.json ./

RUN mkdir -p /app/state
VOLUME ["/app/state"]

# 启动就查一次，之后每 30 分钟一次。
# 用 shell 循环而不是 cron：容器里 cron 要多装东西，
# 而且日志默认进 syslog 不进 docker logs，排查时全是麻烦。
CMD ["sh", "-c", "while true; do python main.py; echo '--- 下一轮 30 分钟后 ---'; sleep 1800; done"]
