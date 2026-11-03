FROM python:3.12-slim
WORKDIR /srv/app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts/data_archive.py scripts/check_preview.py ./scripts/
RUN groupadd -g 10001 -r leafreef && useradd -u 10001 -g 10001 -r -m leafreef && mkdir -p /srv/app/data && chown leafreef /srv/app/data
USER leafreef
EXPOSE 8080
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--proxy-headers","--forwarded-allow-ips","127.0.0.1"]
