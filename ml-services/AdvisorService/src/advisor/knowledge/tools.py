"""Tools: search_knowledge and search_user_memory."""
from __future__ import annotations

from advisor.tools.base import ToolContext
from advisor.tools.envelope import ToolResult

from .bootstrap import IndexMismatchError, KnowledgeIndex


async def search_knowledge(index: KnowledgeIndex, args: dict,
                           ranks: list[list[str]] | None = None,
                           candidates: list[list[dict]] | None = None, *, include_curriculum: bool = True) -> ToolResult:
    if not index.ready:
        reason = "the knowledge base is still being prepared" if index.state == "building" else \
            f"the knowledge base is unavailable ({index.error or 'index failed'})"
        return ToolResult.unavailable(reason)
    try:
        hits = await index.search(args["query"], args.get("cluster"), args.get("type"), limit=5,
                                  include_curriculum=include_curriculum)
    except IndexMismatchError as e:
        return ToolResult.unavailable(f"knowledge index must be rebuilt: {e}")
    if ranks is not None:
        ranks.append([h.payload["file_id"] for h in hits])
    weak = index.is_weak(hits)
    if candidates is not None:
        candidates.append([
            {"rank": i, "chunk_id": h.id, "document_id": h.payload["file_id"], "ref": h.payload["ref"],
             "title": h.payload["title"], "excerpt": h.payload["text"][:1500],
             "fusion_score": h.score, "vector_score": h.vector_score, "keyword_score": h.keyword_score,
             "selected_by_tool": i <= 3 and not weak}
            for i, h in enumerate(hits, 1)
        ])
    if not hits:
        return ToolResult.empty("nothing relevant in the knowledge base")
    shown = [] if weak else hits[:3]      # weak hits are hidden: the caller falls back to the web
    return ToolResult.ok({"weak": weak, "hits": [
        {"id": h.id, "score": round(h.score, 4), "vector_score": round(h.vector_score, 3),
         "title": h.payload["title"], "heading": h.payload["heading"], "ref": h.payload["ref"],
         "text": h.payload["text"][:1500]} for h in shown]})


async def search_user_memory(memory, args: dict, ctx: ToolContext) -> ToolResult:
    """The user id comes from the server-side context, never from model arguments."""
    if not ctx.user_id:
        return ToolResult.empty("no user")
    if (ctx.profile or {}).get("consent", {}).get("store_memory") is False:
        return ToolResult.empty("the student did not allow memory")
    hits = await memory.search(ctx.user_id, args["query"], 3)
    return ToolResult.ok({"hits": hits}) if hits else ToolResult.empty("no relevant memories")
