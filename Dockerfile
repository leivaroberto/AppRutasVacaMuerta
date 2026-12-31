FROM python:3.13-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app app
COPY route_sources.example.json .
COPY traffic_segments.example.json .

ENV ROUTE_SOURCES_FILE=route_sources.example.json

CMD ["python", "-m", "app.cli", "--run"]
