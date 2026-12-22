FROM python:3.12-slim
WORKDIR /app
COPY config.json ./
COPY vcbench ./vcbench
ENV PYTHONUNBUFFERED=1 VCBENCH_DATA=/data
# /data must be a permanent disk. Without one, everything is lost at each restart.
CMD ["python", "-m", "vcbench", "team"]
