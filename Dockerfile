FROM python:3.12-slim
WORKDIR /app
COPY radar.py watchlist.json ./
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001
ENTRYPOINT ["python","/app/radar.py"]
CMD ["--days","14","--limit","5"]
