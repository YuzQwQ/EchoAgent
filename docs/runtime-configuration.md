# 配置来源与保存范围

## 启动优先级

后端只读取 `config.py` 所在项目目录的 `.env`，不会向上搜索，也不会根据启动目录选择其他 `.env`。同名键以**进程环境变量 > 项目 `.env` > 代码默认值**为序。启动器显式传入的环境、CI/部署环境因此不会被 `.env` 覆盖；修改 `.env` 后应重启后端。

兼容别名的选择不变：优先 `PRIMARY_MODEL_API_KEY` / `PRIMARY_MODEL_BASE_URL` / `PRIMARY_MODEL`，再使用旧 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`。同名键的来源优先级与主键/别名选择是两层规则；例如 `.env` 的 PRIMARY_MODEL 仍优先于旧的 LLM_MODEL，迁移时应使用 PRIMARY_*。

工作区启动顺序为：

1. 有效 `ECHO_WORKSPACE_ROOT`（来自进程或项目 `.env`）。
2. runtime JSON 的 `workspace_root`。
3. `ECHO_DEFAULT_WORKSPACE_ROOT`。
4. 项目内 `_echo_workspace`。

runtime JSON 默认是项目 `.echo_runtime_config.json`，可用 `ECHO_RUNTIME_CONFIG_FILE` 指定。现有 `HISTORY_DIR` / 会话 ID 规则保留。`ECHO_WORKSPACE_ROOT` 会在下次启动继续优先于已保存的工作区；希望保存的选择成为默认时，应移除这一显式覆盖。

## 运行中修改

当前桌面设置页负责后端地址、访问凭据、观察偏好和工作区选择。模型配置使用 `.env`，或已授权的 `POST /runtime-config` API。模型请求字段为 `primary_api_key`、`primary_base_url`、`primary_model_name`、`vision_api_key`、`vision_base_url`、`vision_model_name`，工作区字段为 `workspace_root`。

配置了 admin token 时通过 `X-Admin-Token` 请求头授权；没有 token 时沿用本地写入规则，不把凭据放 URL。GET `/runtime-config` 只报告模型/地址、工作区与是否设置 key，不返回 key 本身。不要将真实模型密钥写到文档示例或命令历史中。

| 设置 | 何时生效 | 保存位置 | 后端重启 |
| --- | --- | --- | --- |
| 进程变量 / 项目 `.env` | 启动时 | 启动环境 / 用户本地文件 | 重新读取 |
| API 模型更新 | 当前进程立即重建对应服务 | 内存属性和当前进程 os.environ | 不在服务端恢复；重新读取启动配置 |
| API/设置页工作区选择 | 当前进程刷新工作区资源 | runtime JSON 的 workspace_root | 无 ECHO_WORKSPACE_ROOT 覆盖时恢复 |
| 桌面连接与观察偏好 | 客户端应用设置时 | 当前客户端 localStorage | 客户端保留；它不是服务端模型配置存储 |

API 模型更新不改 `.env`，不写服务端 runtime JSON，也不会自动写入当前桌面设置页的 localStorage。若自定义客户端保存模型参数并在启动后重新应用，那是该客户端的行为；现有桌面设置页没有 Chat/Vision 模型填写控件。Streamlit `app.py` 是遗留可选本地入口，不与 Electron 的设置、鉴权和任务 UI 等价。

## 核查结论

F-45 的函数定义先于 config 单例不是运行时错误：模块导入完成后调用函数，会解析已经创建的全局单例。隔离新进程已验证默认路径保存、原有未知字段保留和再次读取，不需要额外延迟 import。

这些测试只复制配置源码并使用合成 `.env`、runtime JSON 和临时工作区，不展示真实凭据。更改来源优先级后，依赖“`.env` 压过启动环境”的旧流程需要改为移除进程覆盖或使用规范的 PRIMARY_* 名称。
