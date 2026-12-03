# artware render API: Python + ffmpeg + the art98 client. build.sh copies src/ in first.
FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
COPY src/art98 /opt/art98/core/art98
COPY src/helpers /opt/art98/recipes/helpers
COPY src/guest-build /opt/art98/guest/build
COPY server.py /opt/api/server.py
ENV PYTHONPATH=/opt/art98/core:/opt/art98/recipes \
    ART98_GUEST_BUILD=/opt/art98/guest/build \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
EXPOSE 8000
CMD ["python3", "/opt/api/server.py"]
