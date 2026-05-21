FROM docker.1ms.run/library/python:3.10

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN echo 'deb https://mirrors.aliyun.com/debian trixie main' > /etc/apt/sources.list && \
    echo 'deb https://mirrors.aliyun.com/debian trixie-updates main' >> /etc/apt/sources.list && \
    rm -f /etc/apt/sources.list.d/* && \
    apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /code

COPY requirements.txt .
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com -r requirements.txt

COPY . .
CMD ["./docker_start_prod.sh"]
