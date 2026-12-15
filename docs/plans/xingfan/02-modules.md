# 02 · 项目目录与模块边界

[返回需求文档](../2026-12-15-xingfan-agent-design.md) · [架构图](01-architecture.md) · [数据设计](03-data.md)

以下路径相对仓库根目录。可点击链接指向设计时已提交的文件。代码样式标注的新路径是后续实现建议，无需一次建齐。

## 从现有代码切入

| 现有入口 | 保留职责 | 按版本拆出的责任 |
| --- | --- | --- |
| [workbench.py](../../../src/app/api/routers/workbench.py) | 免 Key 体验、当前问数与验证接口 | 新的持久任务接口放入 `src/app/api/routers/tasks.py`，不改变原流式客户端 |
| [dialogue.py](../../../src/app/services/dialogue.py) 和 [tool_agent.py](../../../src/app/services/tool_agent.py) | 条件澄清、工具参数、原生模型基线 | 将引擎接口和工具执行校验分开，规则、现有模型、Pi 共用校验 |
| [agent_runner.py](../../../src/app/services/agent_runner.py) 和 [diagnosis.py](../../../src/app/services/diagnosis.py) | SQL 模板、诊断与金额核对 | 补 SKU 维度和独立交集计算，不让各 Agent 重写计算逻辑 |
| [plans.py](../../../src/app/api/routers/plans.py) 和 [accounts.py](../../../src/app/services/accounts.py) | 登录、店铺检查、单号版本、创建人与审批约束 | 人与受托工具调用同一个单据服务，数据库通过适配器切换 |
| [skills_registry.py](../../../src/app/services/skills_registry.py) | 保留已有技能 ID 和兼容查询 | 增加声明式目录和版本读取，技能文字不能覆盖服务端权限 |
| [agent_eval.py](../../../src/app/services/agent_eval.py)、[eval_suite.py](../../../src/app/services/eval_suite.py) | 保留两套原始基线 | 独立维护参考查询和冻结案例，不引用生产计算结果当答案 |
| [page.tsx](../../../frontend/src/app/page.tsx)、[Operations.tsx](../../../frontend/src/components/Operations.tsx)、[Restock.tsx](../../../frontend/src/components/Restock.tsx) | 复用经营概览、复核表格与历史版本 | 工作台、任务详情与审批入口共享任务 ID 和单号，避免多个页面重复提交 |

## 新模块与依赖方向

| 拟建路径 | 唯一责任 | 不应承担 |
| --- | --- | --- |
| `src/app/services/tasks/` | 目标、状态迁移、事件序号、检查点与调度 | 调用供应商 SDK 或计算商品金额 |
| `src/app/services/runtime/` | 统一引擎事件、模型绑定、Pi 适配与故障分类 | 决定业务写入权限 |
| `src/app/services/harness/` | 校验权限、预留预算、调用受控工具、检查目标 | 保存模型私有消息 |
| `src/app/services/tools/` | 原生工具签名、受信工具表、MCP Client 和观察结果 | 接受模型传来的任意店铺 ID 或任意 SQL |
| `src/app/services/planning/` | 库存核验、试算、委托、单据状态迁移 | 依赖 FastAPI 请求对象 |
| `src/app/services/knowledge/` | 文档版本、受限检索、记忆确认 | 把历史销量直接用作当前库存 |
| `src/app/services/evaluation/` 与 `src/app/services/improvement/` | 独立评分与候选生成分别实现 | 向生成器开放独立验收答案 |
| `src/app/worker.py` | 领取任务、检查租约、推进步骤与恢复 | 复制一套审批或预算规则 |
| `pi-runtime/src/` | 封装 Pi SDK、流式事件和取消信号 | 直接访问业务库或单据 API |
| `erp-mcp/` | 只读采购查询，隔离 Sandbox 与 Import 数据 | 维护审批状态或触发真实采购 |
| `skills/<skill-id>/` | SKILL.md、依赖清单、参考资料和例题 | 可执行脚本或可编辑的验收答案 |
| `frontend/src/features/` | 工作台、任务、审批、知识、观测等新交互 | 自行推断授权或任务已完成 |

调用方向固定为路由或 Worker → 应用服务 → 领域规则及工具端口 → 数据库或外部适配器。应用服务通过明确的请求参数取得授权上下文，不能从模型输出恢复用户身份。

## 按业务能力迁移

1. 先用 [test_tool_agent.py](../../../tests/test_tool_agent.py) 保住原问数和澄清行为。为同名不同 ID、销售额相同的第十名、空交集补样例。生产查询和独立参考查询都用 SKU ID，但分别编写。
2. 引入 Pi 时保留旧引擎选择开关。工具表只维护一份，启动时检查名称、版本、Schema 和风险等级。未注册工具默认拒绝。
3. 先验证沙箱单据和 Full 单据在相同操作序列下给出一致的状态与冲突结果，再启用受托写入。禁用新写入后仍能查询原单据和处理待审批单。
4. 评测、Trace、记忆和 RSI 各自读取已授权的证据摘要。只有发布服务能更新生效版本指针。业务服务不得依赖观测平台在线。

**兼容性检查。** 当前已发布版本不保证包含本地工作区的补货试算、SQL 中断等未提交改动。后续开发先复核这些差异，再决定整合方式。设计文档不将其作为已发布依赖。
