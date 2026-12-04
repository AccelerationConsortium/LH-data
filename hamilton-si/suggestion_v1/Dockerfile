FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY suggestion_v1/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY plate_layouts.py /app/plate_layouts.py
COPY labware_8trough.py /app/labware_8trough.py
COPY suggestion_v1 /app/suggestion_v1

ENV PYTHONPATH=/app

EXPOSE 8010

CMD ["python", "-m", "suggestion_v1.run_api"]
