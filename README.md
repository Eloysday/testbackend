# lumos_fastumi_manager

## Getting started

## 团队协作

- Git 开发测试发布规范：`docs/git-workflow.md`


## docker

### 开发

- 1.启动服务
```
cp .env.example .env
# change JWT_SECRET use shell 'openssl rand -hex 32' 
# 修改其他相关信息， 开发模式建议debug=true
./start_dev_compose.sh
```

- 2.创建超级账户
```
docker compose -f compose.dev.yaml exec web python /code/create_superuser.py
docker compose -f compose.dev.yaml exec mongo mongosh lumos_fastumi_manager --eval 'db.user.updateOne({ "email": "lumos@lumosbot.tech" }, { $set: { "is_superuser": true } }); print("Update completed for user lumos@lumosbot.tech");'
```

- 3.初始化权限角色
```
docker compose -f compose.dev.yaml exec web python /code/init_role_permission.py
```

- 4.超级账户
```
lumos@lumosbot.tech lumos123
```

### 生产

- 1.部署程序
```
cp .env.example .env
# change JWT_SECRET use shell 'openssl rand -hex 32'
# 修改其他相关信息
./start_compose.sh
```

- 2.创建超级账户
```
docker compose exec web python /code/create_superuser.py
docker compose exec mongo mongosh lumos_fastumi_manager --eval 'db.user.updateOne({ "email": "lumos@lumosbot.tech" }, { $set: { "is_superuser": true } }); print("Update completed for user lumos@lumosbot.tech");'
```

- 3.初始化权限角色
```
docker compose exec web python /code/init_role_permission.py
```

- 4.超级账户
```
lumos@lumosbot.tech lumos123
```
初次登录后请修改密码

- 5.后期升级
```
git pull
docker compose up -d --build
```

## 接口文档

- 开发模式启动后 访问 http://localhost:8001/docs
