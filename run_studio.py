"""Loopback launcher. Opening the page and using the controls are free of model calls."""

import argparse
import getpass
import os
import socket
import sys
import threading
import warnings
import webbrowser

import uvicorn


def main():
    p = argparse.ArgumentParser(description="零售经营分析")
    p.add_argument("--port", type=int, default=8769)
    p.add_argument("--no-browser", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--local", action="store_true", help="仅本地分析")
    g.add_argument("--prompt", action="store_true", help="仅本次会话输入 DeepSeek Key")
    args = p.parse_args()
    if not 1024 <= args.port <= 65535:
        p.error("端口超出范围")
    url = f"http://127.0.0.1:{args.port}"
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", args.port))
    except OSError:
        raise SystemExit(
            f"端口 {args.port} 已被占用，请先查看现有服务，或通过 --port 指定其他端口。"
        ) from None
    if args.local:
        os.environ.pop("DEEPSEEK_API_KEY", None)
    if args.prompt:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                if not sys.stdin.isatty():
                    raise EOFError
                key = getpass.getpass("DeepSeek API Key（隐藏输入，留空仅本地） ").strip()
            except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
                raise SystemExit("请在可隐藏输入的终端中运行。") from None
            if key:
                os.environ["DEEPSEEK_API_KEY"] = key
            else:
                os.environ.pop("DEEPSEEK_API_KEY", None)
    from app import workbench

    print(f"零售经营分析  {url}  ·  Ctrl+C 关闭服务")
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        print("可用 DeepSeek。发送问题会传输本轮文字与筛选条件，按调用计费。请勿输入隐私。")
    else:
        print("本地解析模式。自然语言仅支持预设表达，可以直接调整条件。")
    # Avoid a disposable TCP connection for readiness. Early disconnects can
    # interrupt an accept on Windows before the user's browser has opened.
    server = uvicorn.Server(
        uvicorn.Config(
            workbench.app,
            host="127.0.0.1",
            port=args.port,
            access_log=False,
            loop="asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
        )
    )
    if not args.no_browser:

        def launch():
            from time import sleep

            for _ in range(100):
                if server.started:
                    webbrowser.open(url)
                    return
                sleep(0.1)

        threading.Thread(target=launch, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
