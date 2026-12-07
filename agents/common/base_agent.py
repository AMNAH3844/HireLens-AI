"""Common base for the three agents."""
from agents.common.llm_client import LLMClient


class BaseAgent:
    name: str = "agent"
    version: str = "1.0"

    def __init__(self, llm: LLMClient | None = None):
        # llm=None means "use the agent's offline rule-based engine"
        self.llm = llm

    @property
    def actor_id(self) -> str:
        """Identifier written to the audit trail."""
        return f"agent:{self.name}"
