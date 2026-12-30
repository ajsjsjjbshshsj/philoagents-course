import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from opik.integrations.langchain import OpikTracer
from pydantic import BaseModel, Field, UUID4, ValidationError

from pymongo.errors import PyMongoError

from philoagents.domain.temporary_reply import failure_reason, temporary_reply
from philoagents.domain.debate import DebateRequest, using as debate_scope
from .turn_receipts import Receipt, RequestConflict
from . import analytics, auth, companions, recovery, roundtables
from philoagents.application import roundtable
from .trial_budget import check_storage, close_clients
from .chat_history import ensure_indexes, get_turns, open_portrait, open_socrates, save_turn
from .opik_utils import configure, tracing_enabled
from .rate_limit import allow
from .session import InvalidSession, issue, normalize_player_id, verify
from philoagents.application.conversation_service.turn_evidence import collect
from philoagents.application.conversation_service.workflow.chains import get_chat_model
from philoagents.application.conversation_service.generate_response import (
    get_response,
    get_streaming_response,
    shutdown_workflow_graph,
)
from philoagents.application.conversation_service.reset_conversation import (
    reset_conversation_state,
)
from philoagents.config import settings
from philoagents.application.rag.english import load_index, status
from philoagents.application.rag.siliconflow import hosted
from philoagents.domain.cast import GUESTS, PORTRAITS
from philoagents.domain.emotion import EmotionStream
from philoagents.domain.exceptions import (
    PhilosopherContextNotFound,
    PhilosopherNameNotFound,
    PhilosopherPerspectiveNotFound,
    PhilosopherStyleNotFound,
)
from philoagents.domain.philosopher_factory import PhilosopherFactory

configure()

logger = logging.getLogger(__name__)

# A browser cannot add headers to a WebSocket, so the token arrives as the first frame.
# Nobody is served while we wait for it, hence the short deadline.
_WS_AUTH_TIMEOUT_SECONDS = 10


def flush_tracing() -> None:
    if tracing_enabled():
        OpikTracer().flush()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles startup and shutdown events for the API."""
    if not settings.auth_enabled:
        logger.warning(
            "SESSION_SECRET is empty - every endpoint accepts unauthenticated calls and "
            "the per-player rate limit can be dodged by sending a fresh player_id."
        )
    await asyncio.to_thread(check_storage)
    await asyncio.to_thread(ensure_indexes)
    await asyncio.to_thread(recovery.ensure_indexes)
    await asyncio.to_thread(auth.ensure_indexes)
    app.state.analytics_ready = False
    if settings.ANALYTICS_ENABLED:
        try:
            await asyncio.to_thread(analytics.prepare)
            app.state.analytics_ready = True
        except Exception:
            logger.warning("Analytics unavailable, collection disabled")
    try:
        await asyncio.to_thread(load_index)
        if settings.QWEN_API_KEY and settings.TRIAL_BUDGET_DB:
            # Initialize the SDK and shared metered transports without making a request.
            await asyncio.to_thread(get_chat_model)
        yield
    finally:
        hosted.close()
        await close_clients()
        await shutdown_workflow_graph()
        flush_tracing()


app = FastAPI(lifespan=lifespan)

_origins = settings.cors_origins
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        # Account cookies need credentialed CORS. "*" plus credentials is rejected by
        # browsers, so credentials stay off when the origin list is a wildcard.
        allow_credentials=_origins != ["*"],
        allow_methods=["*"],
        # "*" is not treated as a wildcard by browsers once a request carries Authorization.
        allow_headers=["Content-Type", "Authorization"],
    )

app.include_router(auth.router)


@app.get("/health")
def health():
    # Liveness stays green when optional retrieval is temporarily unavailable.
    result = {"status": "ok", **status()}
    revision = os.environ.get("GAME_REVISION", "")
    if re.fullmatch("[a-f0-9]{40}", revision):
        result["revision"] = revision
    return result


class ChatMessage(BaseModel):
    debate: DebateRequest | None = None
    request_id: UUID4 | None = None
    companion_key: UUID4 | None = None
    message: str = Field(min_length=1, max_length=settings.MAX_MESSAGE_CHARS)
    philosopher_id: str = Field(min_length=1, max_length=64)
    # Only honoured while SESSION_SECRET is unset; an authenticated caller's identity comes
    # from the token, so this field can no longer name somebody else's save game.
    player_id: str | None = Field(default=None, max_length=100)


class ResetRequest(BaseModel):
    player_id: str | None = Field(default=None, max_length=100)


class SessionRequest(BaseModel):
    player_id: str | None = Field(default=None, max_length=100)


def bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing bearer token")
    return token.strip()


def resolve_player_id(request: Request, claimed: str | None = None) -> str:
    """Return the player this request acts as.

    Raises:
        HTTPException: 401 when a token is absent, forged or expired.
    """
    if not settings.auth_enabled:
        return normalize_player_id(claimed)

    try:
        return verify(bearer_token(request))
    except InvalidSession as exc:
        raise HTTPException(status_code=401, detail=str(exc))


def too_much(key: str, limit: int | None = None) -> None:
    allowed, retry_after = allow(key, limit)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Wait before trying again.",
            headers={"Retry-After": str(retry_after)},
        )


def to_http_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc,
        (
            PhilosopherNameNotFound,
            PhilosopherPerspectiveNotFound,
            PhilosopherStyleNotFound,
            PhilosopherContextNotFound,
        ),
    ):
        return HTTPException(status_code=404, detail=str(exc))

    return HTTPException(status_code=500, detail=str(exc))


@app.post("/events", status_code=204)
def collect_event(payload: analytics.Event, request: Request):
    if not (settings.ANALYTICS_ENABLED and settings.auth_enabled
            and getattr(app.state, "analytics_ready", False)):
        raise HTTPException(status_code=404)
    player_id = resolve_player_id(request)
    too_much(f"events:{player_id}", 60)
    analytics.record(player_id, payload)


@app.post("/session")
async def create_session(payload: SessionRequest, request: Request):
    """Issue a signed identity for a player.

    A recognised ``player_id`` is kept, so reopening the page does not orphan the existing
    checkpoints. There is no account system behind this, so knowing another player's UUID
    is still enough to claim it - unchanged from before, and the reason the game has no
    server-side notion of ownership over a save game.
    """
    client_ip = request.client.host if request.client else "unknown"
    too_much(f"session:{client_ip}", settings.RATE_LIMIT_MAX_SESSIONS)

    player_id = normalize_player_id(payload.player_id)
    token, expires_at = issue(player_id)
    return {"token": token, "expires_at": expires_at, "player_id": player_id}


@app.post("/recovery/status")
async def recovery_status(payload: SessionRequest, request: Request):
    player_id = resolve_player_id(request, payload.player_id)
    # Opening the panel always reads status. Keep that read on its own, looser
    # budget so a few refreshes cannot exhaust issue/revoke.
    too_much(f"recovery-status:{player_id}", 60)
    return await asyncio.to_thread(recovery.status, player_id)


@app.post("/recovery/issue")
async def recovery_issue(payload: recovery.RecoveryIssue, request: Request):
    player_id = resolve_player_id(request, payload.player_id)
    too_much(f"recovery-write:{player_id}", 8)
    return await asyncio.to_thread(recovery.issue, player_id, str(payload.companion_key))


@app.post("/recovery/revoke")
async def recovery_revoke(payload: SessionRequest, request: Request):
    player_id = resolve_player_id(request, payload.player_id)
    too_much(f"recovery-write:{player_id}", 8)
    return await asyncio.to_thread(recovery.revoke, player_id)


@app.post("/recovery/restore")
async def recovery_restore(payload: recovery.RecoveryRestore, request: Request):
    """Switch this browser onto the identity bound to a recovery code.

    Restore is keyed on client IP so guessing cannot be dodged by minting a fresh
    anonymous session. Failures use one generic message.
    """
    client_ip = request.client.host if request.client else "unknown"
    too_much(f"recovery-restore:{client_ip}", 8)
    try:
        restored = await asyncio.to_thread(recovery.restore, payload.code)
    except recovery.RecoveryDenied as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    token, expires_at = issue(restored["player_id"])
    return {**restored, "token": token, "expires_at": expires_at}


@app.post("/socrates/opening")
async def socrates_opening(payload: SessionRequest, request: Request):
    player_id = resolve_player_id(request, payload.player_id)
    too_much(f"opening:{player_id}")
    return await asyncio.to_thread(open_socrates, player_id)


@app.post("/portraits/{philosopher_id}/opening")
async def portrait_opening(philosopher_id: str, payload: SessionRequest, request: Request):
    player_id = resolve_player_id(request, payload.player_id)
    if philosopher_id not in PORTRAITS:
        raise HTTPException(status_code=404, detail="Unknown portrait")
    too_much(f"opening:{player_id}")
    turn = await asyncio.to_thread(open_portrait, player_id, philosopher_id)
    if philosopher_id in GUESTS and turn.get("kind") == "opening":
        turn["replies"] = GUESTS[philosopher_id].replies
    return turn


@app.post("/companions/{speaker}")
async def manage_companion(speaker: str, payload: companions.Command, request: Request):
    player = resolve_player_id(request, payload.player_id)
    if speaker not in PORTRAITS:
        raise HTTPException(status_code=404, detail="Unknown portrait")
    too_much(f"companion:{player}", 60)
    identity = companions.profile_id(player, speaker, payload.companion_key)
    try:
        return await asyncio.to_thread(companions.command, identity, payload)
    except companions.Conflict:
        raise HTTPException(status_code=409, detail="记录已更新，请重新打开")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def stream_answer(socket, args, portrait, meta):
    parser = EmotionStream() if portrait else None
    parts = []
    connected = True

    async def send(frame):
        nonlocal connected
        if connected:
            try:
                await socket.send_json(frame)
            except (OSError, WebSocketDisconnect, RuntimeError):
                # Finish the original turn so a client can recover it by ID.
                connected = False

    await send({"streaming": True})
    async for chunk in get_streaming_response(turn_meta=meta, **args):
        body = parser.feed(chunk) if parser else chunk
        if body:
            parts.append(body)
            await send({"chunk": body})
    if parser:
        tail, emotion = parser.finish()
        meta.setdefault("emotion", emotion)
        if tail:
            parts.append(tail)
            await send({"chunk": tail})
    return "".join(parts)


async def answer_turn(payload, player, socket=None):
    philosopher = PhilosopherFactory().get_philosopher(payload.philosopher_id)
    speaker = philosopher.id
    portrait = speaker in PORTRAITS
    identity = companions.profile_id(player, speaker, payload.companion_key) if portrait else None
    receipt = None
    match = None
    if payload.debate and (not portrait or not payload.request_id or not payload.message.strip()):
        raise RequestConflict
    if payload.request_id:
        receipt = Receipt(player, speaker, str(payload.request_id))
        if payload.debate:
            match = await asyncio.to_thread(receipt.debate_turn, payload.debate, payload.message)
        previous = await asyncio.to_thread(receipt.begin, payload.message, identity, match)
        if previous:
            return previous
    args = dict(
        companion_id=identity, messages=payload.message, philosopher_id=speaker,
        philosopher_name=philosopher.name, philosopher_perspective=philosopher.perspective,
        philosopher_style=philosopher.style, philosopher_context="", player_id=player,
    )
    meta = {}
    try:
        with collect(speaker) as evidence, debate_scope(match):
            async with asyncio.timeout(35 if portrait else 105):
                if socket is not None:
                    response = await stream_answer(socket, args, portrait, meta)
                else:
                    response, state = await get_response(**args)
                    if portrait:
                        meta.update(emotion=state.get("emotion", "calm"), turn_index=state.get("turn_index"))
                if not response or not response.strip():
                    raise ValueError("Empty answer")
    except Exception as error:
        # A failed checkpoint is a storage failure. Don't present it as a model reply.
        cause = error
        while cause is not None:
            if isinstance(cause, PyMongoError):
                raise
            cause = cause.__cause__
        reason = failure_reason(error)
        details = {"timing": evidence.timing()}
        if evidence.sources:
            details["sources"] = list(evidence.sources)
        logger.warning("Dialogue generation unavailable (%s) %s", reason, details["timing"])
        if receipt:
            return await asyncio.to_thread(receipt.fail, reason, **details)
        return {**temporary_reply(speaker, reason), **details}

    if match:
        meta["debate"] = match.receipt()
    if evidence.sources:
        meta["sources"] = evidence.sources
    if receipt and evidence.model_calls:
        meta["timing"] = evidence.timing()
    saved = await asyncio.to_thread(
        save_turn, player, speaker, payload.message, response, receipt=receipt, **meta
    )
    if receipt and not saved:
        return await asyncio.to_thread(receipt.resolve)
    meta.update(await asyncio.to_thread(
        companions.after_turn, identity, payload.message, response
    ))
    if receipt:
        meta["kind"] = "saved"
    return {"response": response, **meta}


@app.post("/chat")
async def chat(chat_message: ChatMessage, request: Request):
    player_id = resolve_player_id(request, chat_message.player_id)
    too_much(f"chat:{player_id}")
    try:
        return await answer_turn(chat_message, player_id)
    except RequestConflict:
        raise HTTPException(status_code=409, detail="Request ID reused")
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Storage unavailable")
    except Exception as e:
        raise to_http_error(e)


class ReceiptQuery(SessionRequest):
    request_id: UUID4


@app.post("/chat-history/{philosopher_id}/receipt")
async def check_receipt(philosopher_id: str, payload: ReceiptQuery, request: Request):
    player = resolve_player_id(request, payload.player_id)
    too_much(f"receipts:{player}", 60)
    try:
        speaker = PhilosopherFactory().get_philosopher(philosopher_id).id
    except PhilosopherNameNotFound:
        raise HTTPException(status_code=404, detail="Unknown philosopher")
    receipt = Receipt(player, speaker, str(payload.request_id))
    try:
        return await asyncio.to_thread(receipt.resolve)
    except PyMongoError:
        raise HTTPException(status_code=503, detail="Storage unavailable")


async def authenticate_socket(websocket: WebSocket) -> str:
    """Consume the opening frame and return the player it names.

    The frame is always read, even unauthenticated: skipping it would let the handshake be
    parsed as a turn. Its ``player_id`` only matters while SESSION_SECRET is unset - with a
    secret configured the identity comes from the signature and the claim is ignored.

    Raises:
        HTTPException: reused only for its status code, so the caller can answer 401.
    """
    try:
        frame = await asyncio.wait_for(
            websocket.receive_json(), _WS_AUTH_TIMEOUT_SECONDS
        )
    except (TimeoutError, asyncio.TimeoutError, ValueError, ValidationError):
        raise HTTPException(status_code=401, detail="No auth frame received")

    if not isinstance(frame, dict):
        raise HTTPException(status_code=401, detail="First frame must be an object")

    if not settings.auth_enabled:
        return normalize_player_id(frame.get("player_id"))

    token = frame.get("auth")
    if not isinstance(token, str):
        raise HTTPException(status_code=401, detail='First frame must carry {"auth": token}')

    try:
        return verify(token)
    except InvalidSession as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket):
    await websocket.accept()

    try:
        player_id = await authenticate_socket(websocket)
    except HTTPException as exc:
        await websocket.send_json({"error": exc.detail})
        await websocket.close(code=4401)
        return

    try:
        while True:
            data = await websocket.receive_json()

            try:
                payload = ChatMessage.model_validate(data)
            except ValidationError:
                await websocket.send_json({
                    "error": "message and philosopher_id are required"
                })
                continue

            # The socket was authorised once; every turn on it belongs to that player,
            # whatever player_id the frame itself claims.
            allowed, retry_after = allow(f"chat:{player_id}")
            if not allowed:
                await websocket.send_json({
                    "error": f"Too many messages. Try again in {retry_after}s."
                })
                continue

            try:
                result = await answer_turn(payload, player_id, websocket)
            except RequestConflict:
                result = {"error": "Request ID reused"}
            except Exception:
                result = {"error": "Turn status unavailable"}
            await websocket.send_json({**result, "streaming": False})

    except WebSocketDisconnect:
        pass


@app.get("/chat-history/{philosopher_id}")
async def read_chat_history(
        philosopher_id: str,
        request: Request,
        player_id: str | None = Query(default=None, max_length=100),
):
    """获取当前玩家与指定哲学家的历史对话。"""

    player_id = resolve_player_id(request, player_id)

    try:
        # 验证 NPC 是否存在
        PhilosopherFactory().get_philosopher(philosopher_id)

        turns = await asyncio.to_thread(
            get_turns,
            player_id,
            philosopher_id,
        )

        return {"turns": turns}

    except Exception as e:
        raise to_http_error(e)


@app.post("/roundtable")
async def discuss(payload: roundtable.Command, request: Request):
    owner = resolve_player_id(request, payload.player_id)
    too_much("table:" + owner, 90)
    if payload.action in ("open", "next", "speak"):
        too_much("chat:" + owner)
    offline = getattr(request.app.state, "simulated_table", None)
    try:
        data = await roundtables.handle(owner, payload, offline or roundtable.generate)
    except roundtables.Conflict:
        raise HTTPException(409, "Refresh discussion")
    except PyMongoError:
        raise HTTPException(503, "Discussion unavailable")
    return {**data, "offline": offline is not None}


@app.post("/reset-memory")
async def reset_conversation(payload: ResetRequest, request: Request):
    """Clears one player's conversation state.

    It used to drop the checkpoint collections outright, which reset every player in the
    database at once. Only the caller's own threads are removed now, and with a session
    token they cannot even name another player.

    Returns:
        dict: the player and how many documents each collection lost.
    """
    player_id = resolve_player_id(request, payload.player_id)
    try:
        return await asyncio.to_thread(reset_conversation_state, player_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
