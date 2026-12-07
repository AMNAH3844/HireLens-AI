"""Echo-agent2: runs the screening conversation. Offline by default; a model (if configured) only helps read messages."""
from agents.common.base_agent import BaseAgent
from agents.common.llm_client import LLMError
from agents.screening.dialogue import EchoDialogue
from agents.screening.prompts import ECHO_SYSTEM, build_interpret_prompt
from agents.screening.questions import compose_questions
from agents.screening.summarizer import build_result
from app.schemas.screening import DialogueState, EchoInterpretation, Question

OFFLINE_VERSION = "echo-offline-rules-v1"


class EchoAgent(BaseAgent):
    name = "echo-agent2"

    @property
    def model_version(self) -> str:
        return self.llm.model_version if self.llm is not None else OFFLINE_VERSION

    def compose_questions(self, template, *, candidate_name, missing, entry_level=False, include_gap=True) -> list[Question]:
        return compose_questions(template, candidate_name=candidate_name, missing=missing, entry_level=entry_level,
                                 include_gap=include_gap)

    def _soft(self, text: str, question: Question | None) -> EchoInterpretation | None:
        if self.llm is None:
            return None
        try:
            return self.llm.complete_json(system=ECHO_SYSTEM, user=build_interpret_prompt(question, text), schema=EchoInterpretation)
        except LLMError:
            return None  # fall back to the rule-based reading for this message

    def _dialogue(self, questions: list[Question], job_title: str) -> EchoDialogue:
        from app.core.config import get_settings
        return EchoDialogue(questions, job_title, soft=self._soft if self.llm is not None else None,
                            announce_ai=get_settings().echo_announce_ai)

    def start(self, questions: list[Question], job_title: str) -> tuple[DialogueState, str]:
        return self._dialogue(questions, job_title).open()

    def reply(self, questions: list[Question], job_title: str, state: DialogueState, text: str):
        return self._dialogue(questions, job_title).step(state, text)

    @staticmethod
    def summarise(questions: list[Question], state: DialogueState) -> dict:
        return build_result(questions, state)
