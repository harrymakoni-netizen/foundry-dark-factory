FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 EXPOSURE_DB=/data/exposure.sqlite3
RUN mkdir /data && chown 10001:10001 /data
COPY contract.py domain.py server.py storage.py ./
USER 10001:10001
CMD ["python", "server.py"]
