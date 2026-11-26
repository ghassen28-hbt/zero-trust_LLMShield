FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends iptables && rm -rf /var/lib/apt/lists/*
COPY firewall.py /firewall.py
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
HEALTHCHECK --interval=5s --timeout=2s --retries=3 CMD python -c "import os,time; assert time.time()-os.stat('/tmp/ready').st_mtime < 40"
CMD ["python", "/firewall.py"]
