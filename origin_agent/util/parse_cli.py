import sys


def parse_cli() -> dict:
    """从 sys.argv 解析 ``--key value`` 参数。

    格式：``--key value`` 作为两个独立的 sys.argv 条目。
    单独的 ``--flag``（无值）存储为 True。
    """
    parsed: dict = {}
    args: list[str] = sys.argv[1:]
    i: int = 0
    while i < len(args):
        arg: str = args[i]
        if arg.startswith("--"):
            body: str = arg[2:]
            if i + 1 < len(args) and not args[i + 1].startswith("--"):
                parsed[body] = args[i + 1].strip("\"'")
                i += 1
            else:
                parsed[body] = True
        i += 1
    return parsed