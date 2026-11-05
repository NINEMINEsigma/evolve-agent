---
name: review-plan
description: 审查单个 RIPER-5 技术计划。仅在用户显式调用 $review-plan 或 $plan 流程委派审查时使用。
---

# Plan Review Command

这是 `.cursor/commands/review-plan.md` 的 Codex 适配入口。将用户消息中 `$review-plan` 之后的内容视为待审查任务文件路径；由 `$plan` 调用时，使用该流程刚写入的任务文件路径。未提供路径时，询问用户要审查哪个文件；一次只审查一个任务文件。

1. 以 `[MODE: PLAN-REVIEW]` 开头。
2. 读取 `.codex/agents/plan-reviewer.toml` 中的审查定义。
3. 使用可用的子 Agent 工具委派 `plan-reviewer`，提供单个任务文件路径及仓库根目录。若工具支持命名的自定义 Agent，直接使用该定义；若仅支持通用子 Agent，将该文件的 `developer_instructions` 原文作为审查任务的一部分传入，继承父 Agent 的模型设置。
4. 等待审查真正完成，检查返回结果是否覆盖定义中的全部维度和证据，再向用户汇报总判定、阻塞性缺陷与建议修订项。
5. 仅在子 Agent 工具不可用或委派明确失败时，由当前开发助手AI按照同一定义完成只读审查，并明确说明未完成独立子 Agent 审查。

只读审查，不修改任务文件、不编写代码、不运行校验命令。`[MODE: PLAN-REVIEW]` 仅是审查输出标记，不切换 RIPER-5 模式或 Codex 自身交互模式。完整审查标准以 `.codex/agents/plan-reviewer.toml` 为唯一来源。
