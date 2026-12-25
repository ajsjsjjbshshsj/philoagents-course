from langchain_core.messages import AIMessage, RemoveMessage
from langchain_core.runnables import RunnableConfig
from langgraph.prebuilt import ToolNode

from philoagents.application.conversation_service.turn_director import (
    completed_turn,
    turn_directive,
)
from philoagents.application.conversation_service.workflow.chains import (
    get_context_summary_chain,
    get_conversation_summary_chain,
    get_philosopher_response_chain,
)
from philoagents.application.conversation_service.workflow.state import PhilosopherState
from philoagents.application.conversation_service.workflow.tools import get_tools
from philoagents.config import settings
from philoagents.domain.emotion import DIALOGUE_START, EMOTIONS, visible_reply


def _dialogue_examples(messages):
    """Restore the wire format on prompt-only copies. Never tag persisted message text."""
    examples = []
    for message in messages:
        if isinstance(message, AIMessage) and not message.tool_calls:
            emotion = message.response_metadata.get("emotion")
            if emotion in EMOTIONS:
                message = message.model_copy(update={
                    "content": f"{DIALOGUE_START}{message.content}\n<{emotion}>"
                })
        examples.append(message)
    return examples


def get_retriever_node() -> ToolNode:
    return ToolNode(get_tools())


async def conversation_node(state: PhilosopherState, config: RunnableConfig):
    summary = state.get("summary", "")
    conversation_chain = get_philosopher_response_chain()
    messages = state["messages"]
    if state["philosopher_name"] == "Socrates":
        messages = _dialogue_examples(messages)

    response = await conversation_chain.ainvoke(
        {
            "messages": messages,
            "turn_directive": turn_directive(state),
            "philosopher_context": state["philosopher_context"],
            "philosopher_name": state["philosopher_name"],
            "philosopher_perspective": state["philosopher_perspective"],
            "philosopher_style": state["philosopher_style"],
            "summary": summary,
        },
        config,
    )

    if state["philosopher_name"] == "Socrates" and not response.tool_calls:
        body, emotion = visible_reply(response.content)
        response = response.model_copy(update={
            "content": body,
            "response_metadata": {**response.response_metadata, "emotion": emotion},
        })
        return {"messages": response, "emotion": emotion, **completed_turn(state, response)}
    return {"messages": response}


async def summarize_conversation_node(state: PhilosopherState):
    summary = state.get("summary", "")
    summary_chain = get_conversation_summary_chain(summary)

    response = await summary_chain.ainvoke(
        {
            "messages": state["messages"],
            "philosopher_name": state["philosopher_name"],
            "summary": summary,
        }
    )

    delete_messages = [
        RemoveMessage(id=m.id)
        for m in state["messages"][: -settings.TOTAL_MESSAGES_AFTER_SUMMARY]
    ]
    return {"summary": response.content, "messages": delete_messages}


async def summarize_context_node(state: PhilosopherState):
    context_summary_chain = get_context_summary_chain()

    response = await context_summary_chain.ainvoke(
        {
            "context": state["messages"][-1].content,
        }
    )
    state["messages"][-1].content = response.content

    return {}


async def connector_node(state: PhilosopherState):
    return {}
