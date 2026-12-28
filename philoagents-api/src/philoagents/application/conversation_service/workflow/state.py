from typing import NotRequired

from langgraph.graph import MessagesState


class PhilosopherState(MessagesState):
    """State class for the LangGraph workflow. It keeps track of the information necessary to maintain a coherent
    conversation between the Philosopher and the user.

    Attributes:
        philosopher_context (str): The historical and philosophical context of the philosopher.
        philosopher_name (str): The name of the philosopher.
        philosopher_perspective (str): The perspective of the philosopher about AI.
        philosopher_style (str): The style of the philosopher.
        summary (str): A summary of the conversation. This is used to reduce the token usage of the model.
    """

    philosopher_id: NotRequired[str]
    philosopher_context: str
    initial_lookup: NotRequired[str]
    philosopher_name: str
    philosopher_perspective: str
    philosopher_style: str
    summary: str
    emotion: NotRequired[str]
    turn_index: NotRequired[int]
    question_streak: NotRequired[int]
    # Reserved for later phases. No progression logic in P0.
    rapport: NotRequired[int]
    debate: NotRequired[dict]
    open_question: NotRequired[dict]


def state_to_str(state: PhilosopherState) -> str:
    if "summary" in state and bool(state["summary"]):
        conversation = state["summary"]
    elif "messages" in state and bool(state["messages"]):
        conversation = state["messages"]
    else:
        conversation = ""

    return f"""
PhilosopherState(philosopher_context={state["philosopher_context"]}, 
philosopher_name={state["philosopher_name"]}, 
philosopher_perspective={state["philosopher_perspective"]}, 
philosopher_style={state["philosopher_style"]}, 
conversation={conversation})
        """
