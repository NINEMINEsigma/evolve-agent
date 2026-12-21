"""子 Agent 子系统。

核心模块：
- ``context.py`` — Complete startup material builders
- ``orchestrator.py`` — SubAgentOrchestrator（按主会话管理多个上下文）
- ``profile.py`` — CharacterProfileResolver

统一执行单元位于 ``entry.agent_loop.AgentLoop``，子会话/临时子会话仅通过显式
配置字段与注入协作者表达差异，不再定义独立 Loop 子类。
"""