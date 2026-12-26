import asyncio

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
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
from philoagents.application.rag.english import context
from philoagents.config import settings
from philoagents.domain.cast import GUESTS, PORTRAITS
from philoagents.domain.emotion import DIALOGUE_START, EMOTIONS, visible_reply


def _is_lookup(message):
    return isinstance(message, ToolMessage) or (
        isinstance(message, AIMessage) and bool(message.tool_calls)
    )


def _current_sources(messages):
    """Retain dialogue history, but only feed in tool records from the current turn."""
    latest = next(
        (i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], HumanMessage)),
        len(messages),
    )
    return [m for i, m in enumerate(messages) if i >= latest or not _is_lookup(m)]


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
    messages = state["messages"]
    speaker = state.get("philosopher_id", "")
    portrait = speaker in PORTRAITS or state["philosopher_name"] == "Socrates"
    facts = state["philosopher_context"]
    # One proactive lookup, then at most one agent-chosen lookup per player turn.
    if portrait and isinstance(messages[-1], HumanMessage):
        facts = await asyncio.to_thread(context, speaker, messages[-1].content) or facts
    if portrait and isinstance(messages[-1], ToolMessage):
        conversation_chain = get_philosopher_response_chain(with_tools=False)
    else:
        conversation_chain = get_philosopher_response_chain()
    if portrait:
        messages = _dialogue_examples(_current_sources(messages))

    response = await conversation_chain.ainvoke(
        {
            "messages": messages,
            "turn_directive": turn_directive(state),
            "philosopher_context": facts,
            "guest_name": GUESTS[speaker].zh if speaker in GUESTS else "",
            "philosopher_name": state["philosopher_name"],
            "philosopher_perspective": state["philosopher_perspective"],
            "philosopher_style": state["philosopher_style"],
            "summary": summary,
        },
        config,
    )

    if portrait and not response.tool_calls:
        body, emotion = visible_reply(response.content)
        response = response.model_copy(update={
            "content": body,
            "response_metadata": {**response.response_metadata, "emotion": emotion},
        })
        progress = completed_turn(state, response) if speaker not in GUESTS else {
            "turn_index": state.get("turn_index", 0) + 1,
        }
        return {"messages": response, "emotion": emotion, **progress}
    return {"messages": response}


async def summarize_conversation_node(state: PhilosopherState):
    summary = state.get("summary", "")
    summary_chain = get_conversation_summary_chain(summary)

    messages = state["messages"]
    if state.get("philosopher_id") in PORTRAITS:
        messages = [m for m in messages if not _is_lookup(m)]
    response = await summary_chain.ainvoke(
        {
            "messages": messages,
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
    if state.get("philosopher_id") in PORTRAITS:
        return {}  # Keep the two bounded English excerpts in their original form.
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
