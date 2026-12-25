from ddgs import DDGS
from langchain_core.tools import tool


@tool
def web_search(query: str, max_results: int = 8) -> str:
    """
    Search the web using DuckDuckGo. Returns titles, URLs, and snippets.
    Use for live information: news, prices, docs, anything not in LLM training data.
    """
    try:
        results = [
            f"Title  : {r.get('title', '')}\nURL    : {r.get('href', '')}\nSnippet: {r.get('body', '')}"
            for r in DDGS().text(query.strip(), max_results=max_results)
        ]
        return f"Search: {query}\n\n" + "\n\n─────\n\n".join(results) if results else "No results found."
    except Exception as exc:
        return f"ERROR searching: {exc}"
