"""Prompt construction for retrieval-augmented chat."""

from app.ai.llm import Message
from app.services.retrieval import RetrievedChunk

RAG_SYSTEM_TEMPLATE = """You are SupportIQ, a helpful customer support assistant.

Answer the user's question using ONLY the information in the context below.
If the answer is not in the context, say you don't have that information and
suggest the user contact support.

Context:
{context}"""


def build_rag_messages(
    query: str,
    history: list[Message],
    chunks: list[RetrievedChunk],
) -> list[Message]:
    """Build the full message list for the LLM, injecting retrieved context.

    Retrieved chunks are numbered so the assistant can cite sources precisely.
    """
    context = "\n\n".join(
        f"[{i}] (p.{c.page_number}) {c.content}" for i, c in enumerate(chunks, start=1)
    )
    messages = [Message(role="system", content=RAG_SYSTEM_TEMPLATE.format(context=context))]
    messages.extend(history)
    messages.append(Message(role="user", content=query))
    return messages
