import asyncio
import uuid
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, AsyncGenerator, Union
from weakref import WeakValueDictionary

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, RemoveMessage
from langgraph.checkpoint.mongodb.aio import AsyncMongoDBSaver
from loguru import logger
from opik.integrations.langchain import OpikTracer

from philoagents.application.conversation_service.workflow.graph import (
    create_workflow_graph,
    graph as draft_graph,
)
from philoagents.application.conversation_service.workflow.state import PhilosopherState
from philoagents.config import settings
from philoagents.domain.cast import GUESTS, PORTRAITS
from philoagents.domain.emotion import DialogueStream, public_text
from philoagents.domain.dialogue_style import research_question
from philoagents.domain.readings import reading_for
from philoagents.infrastructure.chat_history import OPENING
from philoagents.infrastructure.opik_utils import tracing_enabled

_stack: AsyncExitStack | None = None
_graph = None
_tracing_callbacks: list = []


async def get_compiled_graph():
    """Build the checkpointer and the compiled graph once per process.

    Both used to be created inside every request, which meant a fresh Mongo connection
    and a full graph compile per player message.
    """
    global _stack, _graph

    if _graph is not None:
        return _graph

    stack = AsyncExitStack()
    checkpointer = await stack.enter_async_context(
        AsyncMongoDBSaver.from_conn_string(
            conn_string=settings.MONGO_URI,
            db_name=settings.MONGO_DB_NAME,
            checkpoint_collection_name=settings.MONGO_STATE_CHECKPOINT_COLLECTION,
            writes_collection_name=settings.MONGO_STATE_WRITES_COLLECTION,
        )
    )

    graph = create_workflow_graph().compile(checkpointer=checkpointer)
    if tracing_enabled():
        _tracing_callbacks.append(OpikTracer(graph=graph.get_graph(xray=True)))

    _stack, _graph = stack, graph
    logger.info("Conversation workflow compiled and cached")
    return _graph


async def shutdown_workflow_graph() -> None:
    global _stack, _graph

    if _stack is not None:
        await _stack.aclose()
    _stack, _graph = None, None
    _tracing_callbacks.clear()


def _thread_config(thread_id: str, companion_id: str | None = None) -> dict:
    # Never pass private notebook context to the application's optional Opik tracer.
    config = {"configurable": {"thread_id": thread_id}, "callbacks": _tracing_callbacks}
    if companion_id:
        config["configurable"]["companion_id"] = companion_id
        config["callbacks"] = []
    return config


_turn_locks = WeakValueDictionary()


@asynccontextmanager
async def _draft(graph, config, philosopher_id, messages):
    # Serialize HTTP and streaming turns from the same player and speaker within
    # this worker. Other conversations don't have to wait for their model call.
    thread = config["configurable"]["thread_id"]
    async with _turn_locks.setdefault(thread, asyncio.Lock()):
        previous = (await graph.aget_state(config)).values
        history = list(previous.get("messages", []))
        if philosopher_id in PORTRAITS:
            # An older checkpoint can end in unanswered questions or tool calls.
            while history and not _answer(history[-1]):
                history.pop()
        state = {**previous, "messages": history}
        turn = _turn_input(state, philosopher_id, messages)
        yield previous, {**state, **turn, "messages": history + turn["messages"]}


def _answer(message) -> bool:
    return isinstance(message, AIMessage) and not message.tool_calls and bool(message.content.strip())


async def _commit(graph, config, previous, result):
    # Run every node without a saver, then publish a single completed state.
    # add_messages merges by ID, so explicitly remove entries pruned by summary.
    if not result or not result.get("messages") or not _answer(result["messages"][-1]):
        raise ValueError("Missing model response")
    kept = {m.id for m in result["messages"]}
    removed = [RemoveMessage(id=m.id) for m in previous.get("messages", []) if m.id not in kept]
    await graph.aupdate_state(
        config, {**result, "messages": removed + result["messages"]},
        as_node="summarize_conversation_node",
    )


def _turn_input(previous, philosopher_id, messages):
    formatted = __format_messages(messages)
    if philosopher_id in PORTRAITS and len(formatted) == 1 and isinstance(formatted[0], HumanMessage):
        if not previous.get("messages") and not previous.get("summary"):
            # The UI plays the stored opening without a generation. Seed the first real
            # model request with the same assistant line, including after a memory reset.
            return {
                "messages": [
                    AIMessage(
                        content=OPENING if philosopher_id == "socrates" else GUESTS[philosopher_id].opening,
                        id=f"{philosopher_id}-opening",
                        response_metadata={"emotion": "questioning"},
                    ),
                    *formatted,
                ],
                "question_streak": 1,
            }
    return {"messages": formatted}


async def get_response(
    messages: str | list[str] | list[dict[str, Any]],
    philosopher_id: str,
    philosopher_name: str,
    philosopher_perspective: str,
    philosopher_style: str,
    philosopher_context: str,
    new_thread: bool = False,
    player_id:str="local",
    companion_id: str | None = None,
) -> tuple[str, PhilosopherState]:
    """Run a conversation through the workflow graph.

    Args:
        message: Initial message to start the conversation.
        philosopher_id: Unique identifier for the philosopher.
        philosopher_name: Name of the philosopher.
        philosopher_perspective: Philosopher's perspective on the topic.
        philosopher_style: Style of conversation (e.g., "Socratic").
        philosopher_context: Additional context about the philosopher.

    Returns:
        tuple[str, PhilosopherState]: A tuple containing:
            - The content of the last message in the conversation.
            - The final state after running the workflow.

    Raises:
        RuntimeError: If there's an error running the conversation workflow.
    """

    try:
        graph = await get_compiled_graph()
        config = _thread_config(
            _thread_id(player_id, philosopher_id, new_thread),
            companion_id if philosopher_id in PORTRAITS else None,
        )

        async with _draft(graph, config, philosopher_id, messages) as (previous, draft):
            output_state = await draft_graph.ainvoke(
                input={
                    **draft,
                    "philosopher_id": philosopher_id,
                    "philosopher_name": philosopher_name,
                    "philosopher_perspective": philosopher_perspective,
                    "philosopher_style": philosopher_style,
                    "philosopher_context": philosopher_context,
                },
                config=config,
            )

            await _commit(graph, config, previous, output_state)
            last_message = output_state["messages"][-1]
            return last_message.content, PhilosopherState(**output_state)
    except Exception as e:
        raise RuntimeError(f"Error running conversation workflow: {str(e)}") from e


async def get_streaming_response(
    messages: str | list[str] | list[dict[str, Any]],
    philosopher_id: str,
    philosopher_name: str,
    philosopher_perspective: str,
    philosopher_style: str,
    philosopher_context: str,
    new_thread: bool = False,
    player_id:str="local",
    turn_meta: dict | None = None,
    companion_id: str | None = None,
) -> AsyncGenerator[str, None]:
    """Run a conversation through the workflow graph with streaming response.

    Args:
        messages: Initial message to start the conversation.
        philosopher_id: Unique identifier for the philosopher.
        philosopher_name: Name of the philosopher.
        philosopher_perspective: Philosopher's perspective on the topic.
        philosopher_style: Style of conversation (e.g., "Socratic").
        philosopher_context: Additional context about the philosopher.
        new_thread: Whether to create a new conversation thread.

    Yields:
        Chunks of the response as they become available.

    Raises:
        RuntimeError: If there's an error running the conversation workflow.
    """
    try:
        graph = await get_compiled_graph()
        config = _thread_config(
            _thread_id(player_id, philosopher_id, new_thread),
            companion_id if philosopher_id in PORTRAITS else None,
        )

        async with _draft(graph, config, philosopher_id, messages) as (previous, draft):
            dialogue = DialogueStream() if philosopher_id in PORTRAITS else None
            # Never publish search terms or unvalidated drafts as dialogue.
            latest = next((m for m in reversed(draft["messages"]) if isinstance(m, HumanMessage)), None)
            hold = dialogue and latest and (
                reading_for(philosopher_id, latest.content) or research_question(latest.content)
            )
            output_state = None
            async for mode, chunk in draft_graph.astream(
                input={
                    **draft,
                    "philosopher_id": philosopher_id,
                    "philosopher_name": philosopher_name,
                    "philosopher_perspective": philosopher_perspective,
                    "philosopher_style": philosopher_style,
                    "philosopher_context": philosopher_context,
                },
                config=config,
                stream_mode=["messages", "updates", "values"],
            ):
                if mode == "values":
                    output_state = chunk
                    continue
                if mode == "updates":
                    update = chunk.get("conversation_node") or {}
                    if dialogue and update:
                        if "turn_index" in update and not dialogue.started:
                            yield public_text(update["messages"].content)
                        dialogue = DialogueStream()
                    if turn_meta is not None and "turn_index" in update:
                        turn_meta.update(turn_index=update["turn_index"], emotion=update["emotion"])
                    continue
                if not hold and chunk[1]["langgraph_node"] == "conversation_node" and isinstance(
                    chunk[0], AIMessageChunk
                ):
                    token = public_text(chunk[0].content)
                    visible = dialogue.feed(token) if dialogue else token
                    if visible:
                        yield visible
            await _commit(graph, config, previous, output_state)
    except Exception as e:
        raise RuntimeError(
            f"Error running streaming conversation workflow: {str(e)}"
        ) from e


def _thread_id(player_id: str, philosopher_id: str, new_thread: bool) -> str:
    base_thread_id = f"{player_id}:{philosopher_id}"
    if not new_thread:
        return base_thread_id
    return f"{base_thread_id}:{uuid.uuid4()}"


def __format_messages(
    messages: Union[str, list[dict[str, Any]]],
) -> list[Union[HumanMessage, AIMessage]]:
    """Convert various message formats to a list of LangChain message objects.

    Args:
        messages: Can be one of:
            - A single string message
            - A list of string messages
            - A list of dictionaries with 'role' and 'content' keys

    Returns:
        List[Union[HumanMessage, AIMessage]]: A list of LangChain message objects
    """

    if isinstance(messages, str):
        return [HumanMessage(content=messages)]

    if isinstance(messages, list):
        if not messages:
            return []

        if (
            isinstance(messages[0], dict)
            and "role" in messages[0]
            and "content" in messages[0]
        ):
            result = []
            for msg in messages:
                if msg["role"] == "user":
                    result.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    result.append(AIMessage(content=msg["content"]))
            return result

        return [HumanMessage(content=message) for message in messages]

    return []
