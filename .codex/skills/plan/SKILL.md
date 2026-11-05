---
name: plan
description: 运行RIPER-5 技术规划与计划审查流程。仅在用户显式调用 $plan 时使用。
---

# Plan Command

将用户消息中 `$plan` 之后的内容视为本次任务输入。

这是 `.cursor/commands/plan.md` 的 Codex 适配入口。这里的 PLAN 仅指 RIPER-5 协议模式，不是 Codex 自身交互模式；不调用交互模式切换工具。

1. 每次响应以 `[MODE: PLAN]` 开头。
2. 先读取并遵循 `.agents/skills/riper-core/SKILL.md` 与 `.agents/skills/plan-mode/SKILL.md`。
3. 根据任务输入定位 `.tasks/` 中的对应任务文件；存在时先读取其研究结论、任务进度和既有修订记录。
4. 补充阅读制定计划所需的源码，形成包含精确文件路径、组件关系、函数或类签名、数据结构、错误处理、依赖变化和测试方法的技术规范。
5. 将实施工作转换为编号、顺序明确、可独立审查的原子操作清单。不得编写实现代码。
6. 将计划写入本任务的任务文件；不存在时按 RIPER-5 模板创建，已存在时更新步骤并追加计划修订记录，不得覆盖既有内容。
7. 计划写入完成后，读取 `.codex/skills/review-plan/SKILL.md`，按其委派流程使用 `.codex/agents/plan-reviewer.toml` 中的审查定义审查本次单个任务文件，等待审查完成并汇报结论。该审查是本入口的组成步骤，无需用户另行调用 `$review-plan`。

不得自行转入 EXECUTE 模式。
