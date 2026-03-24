# 团队开发测试发布规范

## 目标
- 降低多人协作时直接改 `main` 带来的风险
- 让开发、测试、生产三个阶段边界清晰
- 让不熟悉 Git 的研发也能按固定步骤操作，减少误操作

## 分支职责
- `main`
  说明：生产分支，只保留已经验证通过、可发布到生产环境的代码。
- `develop`
  说明：测试分支，测试环境固定部署该分支。
- `feature/<功能名>`
  说明：新功能开发分支，从 `develop` 拉出，开发完成后合并回 `develop`。
- `fix/<问题名>`
  说明：普通缺陷修复分支，从 `develop` 拉出，修复完成后合并回 `develop`。
- `hotfix/<问题名>`
  说明：生产紧急修复分支，从 `main` 拉出，修复完成后先合并回 `main`，再同步回 `develop`。

## 分支命名规范
- 推荐：
  - `feature/tos-config-page`
  - `feature/public-query-export`
  - `fix/data-detail-dialog`
  - `hotfix/login-token-expired`
- 可以带人名辅助区分：
  - `feature/chen/tos-config-page`
- 不推荐：
  - `chen`
  - `dev`
  - `test`
  - `feature/common`
  - `fix/common`

规则：
- 一个分支只承载一个需求或一个问题。
- 不要长期复用同一个 `feature`、`fix`、`hotfix` 分支。
- 分支合并完成后应删除，下一次重新新建。

## 环境对应关系
- 本地开发环境：每位研发自己的本地环境
- 测试环境：固定部署 `develop`
- 生产环境：固定部署 `main`

## 基本原则
- 不允许直接在 `main` 上开发
- 不允许直接在 `develop` 上开发
- 不允许直接 push `main`
- 不允许直接 push `develop`
- 所有功能和修复都通过 GitHub PR 合并
- 合并前至少完成基础自测

## 日常开发流程

### 1. 开始新功能
先切到 `develop` 并拉取最新代码：

```bash
git checkout develop
git pull origin develop
```

基于 `develop` 创建自己的功能分支：

```bash
git checkout -b feature/tos-config-page
```

如果是修普通问题：

```bash
git checkout develop
git pull origin develop
git checkout -b fix/data-detail-dialog
```

### 2. 开发完成后提交代码
先查看当前改动：

```bash
git status
git diff
```

添加并提交：

```bash
git add .
git commit -m "feat: add tos config page"
```

修复问题时的提交示例：

```bash
git add .
git commit -m "fix: adjust data detail dialog fields"
```

### 3. 推送到远端

```bash
git push -u origin feature/tos-config-page
```

或：

```bash
git push -u origin fix/data-detail-dialog
```

### 4. 在 GitHub 发起 PR
- 功能分支目标分支选 `develop`
- 修复分支目标分支也选 `develop`
- 不要直接把功能分支合到 `main`

## 开发过程中同步最新代码
如果开发过程中 `develop` 已经有其他人合入的新代码，需要同步：

```bash
git checkout develop
git pull origin develop
git checkout feature/tos-config-page
git merge develop
```

如果出现冲突：
- 手工修改冲突文件
- 再执行：

```bash
git add .
git commit
```

说明：
- 团队统一推荐使用 `merge`
- 不熟悉 Git 的同事先不要用 `rebase`

## 测试环境发布流程
当若干功能已经合入 `develop` 后：
- 测试环境部署 `develop`
- 测试人员基于测试环境验证

如果测试环境是手工部署，部署前先确认当前分支：

```bash
git checkout develop
git pull origin develop
git branch
```

## 生产发布流程
测试通过后，再将 `develop` 合并到 `main`。

推荐方式：
- 在 GitHub 发起 `develop -> main` 的 PR
- Review 通过后合并
- 生产环境仅部署 `main`

如果需要命令行操作，示例如下：

```bash
git checkout main
git pull origin main
git merge origin/develop
git push origin main
```

发布完成后建议打 tag：

```bash
git checkout main
git pull origin main
git tag v2026.03.24.1
git push origin v2026.03.24.1
```

## 生产紧急修复流程
如果生产环境出现紧急问题，不要从 `develop` 拉修复分支，必须从 `main` 拉。

### 1. 创建 hotfix 分支

```bash
git checkout main
git pull origin main
git checkout -b hotfix/fix-login-bug
```

### 2. 修复并提交

```bash
git add .
git commit -m "fix: resolve login failure"
git push -u origin hotfix/fix-login-bug
```

### 3. 先合并到 `main`
- 在 GitHub 发起 `hotfix/fix-login-bug -> main` 的 PR
- 合并后发布生产

### 4. 再同步回 `develop`
生产热修复完成后，必须把 `main` 的修复同步回 `develop`，避免后续分支丢失修复。

```bash
git checkout develop
git pull origin develop
git merge origin/main
git push origin develop
```

## 常用操作示例

### 查看当前所在分支

```bash
git branch
```

### 查看工作区状态

```bash
git status
```

### 查看改动内容

```bash
git diff
```

### 查看提交历史

```bash
git log --oneline --graph --decorate -20
```

### 拉取远端最新代码

```bash
git pull origin develop
```

或：

```bash
git pull origin main
```

### 推送当前分支

```bash
git push
```

### 删除本地已合并分支

```bash
git branch -d feature/tos-config-page
```

### 删除远端已合并分支

```bash
git push origin --delete feature/tos-config-page
```

## GitHub PR 规范
- GitHub 上的 PR 是团队唯一正式合并入口
- PR 标题要说明这次改动的核心内容
- PR 描述建议至少包含：
  - 改了什么
  - 为什么改
  - 如何测试
  - 是否影响前端、后端、部署或数据库

推荐写法：
- `feat: add tos config page`
- `fix: avoid baseline0 empty string overwrite`
- `hotfix: disable auth register in production`

## 提交前自检建议

### 后端

```bash
python3 -m py_compile app
```

如果有更细粒度检查，也可以执行对应脚本或接口 smoke test。

### 前端

```bash
pnpm lint
pnpm build
```

## 严禁操作
- 不要直接在 `main` 上写代码
- 不要直接在 `develop` 上写代码
- 不要直接 push `main`
- 不要直接 push `develop`
- 不要随意执行 `git push --force`
- 不要用 `git reset --hard` 清理共享分支
- 不要把多个需求混在一个功能分支里

## 新人最推荐的标准操作模板

### 新功能

```bash
git checkout develop
git pull origin develop
git checkout -b feature/xxx
git add .
git commit -m "feat: xxx"
git push -u origin feature/xxx
```

然后去 GitHub 发起：
- `feature/xxx -> develop`

### 普通修复

```bash
git checkout develop
git pull origin develop
git checkout -b fix/xxx
git add .
git commit -m "fix: xxx"
git push -u origin fix/xxx
```

然后去 GitHub 发起：
- `fix/xxx -> develop`

### 生产热修复

```bash
git checkout main
git pull origin main
git checkout -b hotfix/xxx
git add .
git commit -m "fix: xxx"
git push -u origin hotfix/xxx
```

然后去 GitHub 发起：
- `hotfix/xxx -> main`

修复上线后再执行：

```bash
git checkout develop
git pull origin develop
git merge origin/main
git push origin develop
```

## 团队管理员建议
- 在 GitHub 上保护 `main`
- 在 GitHub 上保护 `develop`
- 关闭直接 push
- 要求通过 PR 合并
- 要求至少 1 人 Review
- 若条件允许，增加 CI 检查
