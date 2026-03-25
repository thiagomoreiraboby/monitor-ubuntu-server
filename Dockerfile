FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client lm-sensors pciutils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY app /app/app

EXPOSE 8080

CMD ["python", "/app/app/server.py"]
