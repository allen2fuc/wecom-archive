FROM uhub.service.ucloud.cn/allen2fuc/python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code + vendored Tencent C SDK (not secret, safe to bake into the image).
# keys/, static/media/, .env, and the sqlite db are intentionally NOT copied
# here - they're supplied at runtime via volumes/env vars, see
# docker-compose.yml. static/css (and any static/js) IS baked in here since
# it's code, not data - docker-compose only volume-mounts static/media on
# top of it, so this copy isn't shadowed at runtime.
COPY app ./app
COPY templates ./templates
COPY sdk ./sdk
COPY static ./static

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
