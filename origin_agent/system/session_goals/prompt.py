"""Pure rendering of an already bounded goal context snapshot."""

import json

from entity.constant.session_goals import GOAL_PROMPT_END, GOAL_PROMPT_START
from entity.puretype import GoalPromptSnapshot


def build_goal_state_block(snapshot: GoalPromptSnapshot) -> str:
    if not snapshot.can_manage:
        return (f"{GOAL_PROMPT_START}\nThe session main Agent owns TODO and goal management. "
                f"Contribute results without changing the goal. Active goal: {snapshot.active_goal_id or 'none'}.\n"
                f"{GOAL_PROMPT_END}")
    payload = json.dumps(snapshot.model_dump(mode="json"), ensure_ascii=False)
    return f"{GOAL_PROMPT_START}\n{payload}\n{GOAL_PROMPT_END}"
