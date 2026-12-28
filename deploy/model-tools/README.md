# 数模对话的 MCP 计算服务

服务使用官方 Python MCP 客户端，通过 stdio 分别连接 [Math MCP 0.3.0](https://pypi.org/project/math-mcp-ay/0.3.0/) 和 [Rigor MCP 0.5.0](https://pypi.org/project/rigor-mcp/0.5.0/)。两个第三方包均采用 MIT 许可。当前仅开放描述统计、矩阵乘法、线性方程组求解、Pearson 与 Spearman 相关、一元线性回归及两独立样本 Welch t 检验。

## 使用与限制

- 在师生端「插件中心」切换服务，设置按账号保存在当前浏览器。已配置服务默认开启。四个浏览器内手动插件不受影响。
- 只在 AI 对话中自动选择。关闭 AI 或仅限基础知识的竞赛不开放 MCP。模型每轮最多选择三个工具，后续解读请求不再提供工具。每次模型请求分别计入平台配额。
- 计算仅接收有范围限制的 JSON 数值数组。矩阵最多 12 行 12 列，每个统计样本最多 200 项。相关与回归至少需要三对数值。适用于教学和小型数据。小样本、病态矩阵和近似检验需要人工复核。
- 模型服务仍按原流程接收问题、历史、检索片段，并在选择工具时接收计算结果。MCP 容器无外网、无模型密钥、无数据库、无上传文件卷。网页端通过只读挂载的私有 Unix 套接字提交数值运算。对话保留成功或失败标记和已校验参数，成功时还保留结果。用户可以编辑自己的对话，服务端审计只记名称、状态和运行编号。

## 部署与检查

在 Linux x86_64 的 Python 3.12 环境，从仓库根目录执行以下命令构建离线镜像。临时构建目录无需纳入版本库。

```sh
stage=$(mktemp -d)
cp deploy/model-tools/{Dockerfile,bridge.py,requirements.lock} backend/platform_app/model_tools.py "$stage/"
python -m pip download --only-binary=:all: --require-hashes -r "$stage/requirements.lock" -d "$stage/wheels"
export MCP_VERSION="$(git rev-parse --short HEAD)"
docker build --network=none -t "mathmodel-tools:$MCP_VERSION" "$stage"
```

在现有生产 Compose 文件列表最后追加 `-f deploy/model-tools/compose.yaml` 并固定 MCP_VERSION。先单独启动 model-tools，让容器建立套接字卷和权限。用相同的 Compose 参数执行 `exec -T model-tools python - < deploy/model-tools/smoke.py` 验证七项计算。确认通过后再切换包含新版后端和网页的 web 镜像。只重建这两个服务，无数据库迁移。回退时恢复此前的 web 镜像和 Compose 参数，再停止独立计算容器。未配置 MM_MCP_SOCKET 时网页沿用普通聊天。
