"""Local MCP Gmail reading tools. Remote exposure needs separate per-client grants.

Without a mirror (the default) every call reads the newest few messages straight from Gmail and keeps nothing.
With one, made by `monash gmail sync --query`, they read that and work offline. They never change the mailbox;
mailbox writes live in student_tools and are opt-in.
"""
from . import gmail
from .untrusted import wrap_untrusted


def query_store(operation, arguments):
    store = gmail.open_store()
    try:
        if operation == "status":
            return store.status()
        if operation == "thread" and store.path is None:
            gmail.live_thread(gmail.Client(), store, arguments["thread_id"])
        elif store.path is None:
            gmail.fill(gmail.Client(), store)
        if operation == "todo":
            return store.inbox_todo(days=arguments.get("days", 7), limit=arguments.get("limit", 10))
        if operation == "search":
            return store.search(arguments.get("query", ""), limit=arguments.get("limit", 20), offset=arguments.get("offset", 0))
        if operation == "thread":
            res = store.read_thread(
                arguments["thread_id"],
                offset=arguments.get("offset", 0),
                max_chars=arguments.get("max_chars", 20000),
            )
            if res.get("text"):
                return {**res, "text": wrap_untrusted(res["text"], source="gmail_message")}
            return res
        raise ValueError("Unknown Gmail cache operation")
    finally:
        store.close()


TOOLS = {
    "get_gmail_cache_status": (lambda a: query_store("status", a), "查看邮件工具现在读的是哪些邮件：默认是收件箱里最新的 5 封，不存在电脑上；用户自己要过副本的，说明副本的范围和时间。不联网。", {}),
    "get_gmail_inbox_todo": (lambda a: query_store("todo", a),
                             "邮件待办：收件箱里最新的 5 封中还没读的学校邮件，已去掉推广和社交类；用户问“邮箱里有什么要处理的”先用这个。"
                             "as_of 是读取的时间。",
                             {"days": ("integer", False), "limit": ("integer", False)}),
    "search_gmail_cache": (lambda a: query_store("search", a),
                           "看收件箱里最新的 5 封邮件，读过的也算；query 可以不填，填了就在这几封里找（普通关键词，不是 Gmail 搜索语法）。"
                           "更早的邮件请用户去 Gmail 里搜。每条带日期、未读、在收件箱、星标、重要、"
                           "分类和附件数，以及来源链接和覆盖范围。",
                           {"query": ("string", False), "limit": ("integer", False), "offset": ("integer", False)}),
    "read_gmail_cached_thread": (lambda a: query_store("thread", a), "读一个邮件对话的全文，支持字符分页，附件只列名字和 part_id。",
                                 {"thread_id": ("string", True), "offset": ("integer", False), "max_chars": ("integer", False)}),
}
