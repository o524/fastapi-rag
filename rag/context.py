import logging
import config
from storage.pgvector_store import get_session
from storage.models import Conversation

logger = logging.getLogger(__name__)


class ContextManager:
    def __init__(self, session_id: str, user_id: str = ""):
        self.session_id = session_id
        self.user_id = user_id

    def add_turn(self, role: str, content: str) -> str:
        session = get_session()
        try:
            turn_index = self._get_next_turn(session)
            conv = Conversation(
                session_id=self.session_id,
                user_id=self.user_id,
                role=role,
                content=content,
                turn_index=turn_index,
            )
            session.add(conv)
            session.commit()
            return conv.id
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def get_history(self, max_turns: int | None = None) -> list[dict]:
        if max_turns is None:
            max_turns = config.MAX_HISTORY_TURNS
        session = get_session()
        try:
            query = session.query(Conversation).filter(
                Conversation.session_id == self.session_id,
                Conversation.deleted_at.is_(None),
            )
            if self.user_id:
                query = query.filter(Conversation.user_id == self.user_id)
            records = (
                query
                .order_by(Conversation.turn_index.desc())
                .limit(max_turns * 2)
                .all()
            )
            records.reverse()
            return [{"id": r.id, "role": r.role, "content": r.content, "turn_index": r.turn_index} for r in records]
        finally:
            session.close()

    def clear_history(self):
        session = get_session()
        try:
            query = session.query(Conversation).filter(Conversation.session_id == self.session_id)
            if self.user_id:
                query = query.filter(Conversation.user_id == self.user_id)
            query.delete()
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _get_next_turn(self, session) -> int:
        query = session.query(Conversation.turn_index).filter(Conversation.session_id == self.session_id)
        if self.user_id:
            query = query.filter(Conversation.user_id == self.user_id)
        last = (
            query
            .order_by(Conversation.turn_index.desc())
            .first()
        )
        return (last[0] + 1) if last else 0

    @staticmethod
    def assemble_context(
        retrieved_chunks: list[dict],
        max_tokens: int | None = None,
    ) -> str:
        if max_tokens is None:
            max_tokens = config.MAX_CONTEXT_TOKENS
        context_parts: list[str] = []
        used_tokens = 0
        for chunk in retrieved_chunks:
            content = chunk["content"]
            source = f"[{chunk['document_name']} 第{chunk['page_number']}页]"
            if chunk.get("heading"):
                source += f" {chunk['heading']}"
            block = f"{source}\n{content}"
            block_tokens = _estimate_tokens(block)
            if used_tokens + block_tokens > max_tokens:
                remaining = max_tokens - used_tokens
                if remaining > 100:
                    truncated = block[: remaining * 2]
                    context_parts.append(truncated)
                break
            context_parts.append(block)
            used_tokens += block_tokens
        return "\n\n---\n\n".join(context_parts)


def _estimate_tokens(text: str) -> int:
    return len(text) // 2
