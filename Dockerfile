FROM docker.1ms.run/python:3.10-slim
WORKDIR /code
COPY requirements.txt .
RUN pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
COPY . .
CMD ["./docker_start_prod.sh"]
