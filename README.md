# lumos_fastumi_manager

## Getting started

### install dependencies

```
pip install -r requirements.txt
```

### install and start mongodb

### install and start emqx

### start app
```
cp .env.example .env
# change JWT_SECRET use shell 'openssl rand -hex 32'
./start_dev.sh
```


## docker

### 开发
```
cp .env.example .env
# change JWT_SECRET use shell 'openssl rand -hex 32' 
# 修改其他相关信息
docker compose -f compose.dev.yaml up -d
```

### 生产
- 1.部署程序
```
cp .env.example .env
# change JWT_SECRET use shell 'openssl rand -hex 32'
# 修改其他相关信息
docker compose up -d
```

- 2.nginx配置
```
cp lumos_fastumi_manager.conf  /etc/nginx/sites-available/
sudo ln -s /etc/nginx/sites-available/lumos_fastumi_manager.conf /etc/nginx/sites-enabled/
cp emqx_stream.conf /etc/nginx/stream.d/
cp emqx_dashboard.conf /etc/nginx/conf.d/
```

- 3.域名配置
```
apt install certbot python3-certbot-nginx
certbot --nginx -d robot.lumosbot.tech
certbot --nginx -d mqtt.lumosbot.tech
```

- 4.重启nginx
```
nginx -t
systemctl reload nginx
```

- 5.升级
```
git pull
docker compose build web
docker compose up -d --force-recreate web
```

## 接口文档

- 开发模式启动后 访问 http://localhost:8000/docs