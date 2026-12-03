# artware render API: Python + ffmpeg + the art98 client.
# art98 and the recipes helpers come from the 98artware checkout that runs the VM (it decides the
# socket folder name). The guest programs come from the VM image. Both are build contexts set in compose.yaml.
FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*
COPY --from=art98 core/art98 /opt/art98/core/art98
COPY --from=vm /opt/art98/guest/build /opt/art98/guest/build
COPY --from=art98 recipes/helpers /opt/art98/recipes/helpers
COPY server.py /opt/api/server.py
ENV PYTHONPATH=/opt/art98/core:/opt/art98/recipes \
    ART98_GUEST_BUILD=/opt/art98/guest/build \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
EXPOSE 8000
CMD ["python3", "/opt/api/server.py"]
