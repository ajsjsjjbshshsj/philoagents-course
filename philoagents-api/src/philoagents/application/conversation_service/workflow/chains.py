from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI

from philoagents.application.conversation_service.workflow.tools import get_tools
from philoagents.config import settings
from philoagents.infrastructure.trial_budget import chat_parameters, model_options
from philoagents.domain.prompts import (
    CONTEXT_SUMMARY_PROMPT,
    EXTEND_SUMMARY_PROMPT,
    SUMMARY_PROMPT,
    get_philosopher_prompt,
)


def get_chat_model(temperature: float = 0.7, *, critical: bool = False) -> ChatOpenAI:
    if not settings.QWEN_API_KEY:
        raise RuntimeError("QWEN_API_KEY is not set. The philosopher cannot answer.")

    return ChatOpenAI(
        **model_options(),
        api_key=settings.QWEN_API_KEY,
        base_url=settings.QWEN_BASE_URL,
        **chat_parameters(critical=critical),
        temperature=temperature,
    )


def get_philosopher_response_chain(*, with_tools: bool = True, for_sources: bool = False, structured=False,
                                   debate_mode=False, closing=False, challenge=False):
    model = get_chat_model(critical=True) if debate_mode else get_chat_model()
    if debate_mode:
        options = {"temperature": 0.2 if closing else 0.55}
        if closing or challenge:
            options["response_format"] = {"type": "json_object"}
        prompt = get_philosopher_prompt(debate_mode=True).partial(closing=closing, challenge=challenge)
        return prompt | model.bind(**options)
    if structured:
        return get_philosopher_prompt(structured=True) | model.bind(
            temperature=0.1, response_format={"type": "json_object"}
        )
    if for_sources:
        # The proactive lookup already ran. Do not request tools on a sourced answer or revision.
        return get_philosopher_prompt() | model.bind(temperature=0.15)
    return get_philosopher_prompt() | (model.bind_tools(get_tools()) if with_tools else model)


def get_conversation_summary_chain(summary: str = ""):
    model = get_chat_model()

    summary_message = EXTEND_SUMMARY_PROMPT if summary else SUMMARY_PROMPT

    prompt = ChatPromptTemplate.from_messages(
        [
            MessagesPlaceholder(variable_name="messages"),
            ("human", summary_message.prompt),
        ],
        template_format="jinja2",
    )

    return prompt | model


def get_context_summary_chain():
    model = get_chat_model()
    prompt = ChatPromptTemplate.from_messages(
        [
            ("human", CONTEXT_SUMMARY_PROMPT.prompt),
        ],
        template_format="jinja2",
    )

    return prompt | model
