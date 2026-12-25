"""两个本机网页服务共用的部分：桌宠的窗口（library.py）和远程连接（remote.py）。它自己不开端口。"""
from __future__ import annotations

import time
from typing import Any


class WaitForReader:
    def close_request(self, request: Any) -> None:
        """回完话，等对方收完再断开，最多等两秒。

        拒绝一个请求时往往还没读它的内容。这时直接断开，对方看到的是“连接中断”，看不到回的是什么。
        """
        end = time.monotonic() + 2
        try:
            request.settimeout(1)
            while time.monotonic() < end and request.recv(65536):
                pass
        except OSError:                           # 对方已经走了
            pass
        request.close()
