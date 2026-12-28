"""Shared, numeric-only contract between the web app and the isolated MCP client.

No Django imports here: this is also copied into the offline tools image.
"""
import json
import math
import os
from pathlib import Path
import socket

SERVERS = {"math": "math_mcp", "rigor": "rigor.mcp_server"}
TOOLS = {
    "descriptive_statistics": ("math", "描述统计，区分样本标准差 stdev 和总体标准差 pstdev。", {"numbers": "sample"}),
    "solve_linear_system": ("math", "解 Ax=b。a 是按行排列的方阵，b 是右端向量。", {"a": "matrix", "b": "vector"}),
    "matrix_multiply": ("math", "计算矩阵乘积 A×B，矩阵按行给出。", {"a": "matrix", "b": "matrix"}),
    "pearson_correlation": ("rigor", "计算配对样本 Pearson 线性相关系数和双侧检验。", {"x": "paired", "y": "paired"}),
    "spearman_correlation": ("rigor", "计算配对样本 Spearman 秩相关系数和双侧检验。", {"x": "paired", "y": "paired"}),
    "simple_linear_regression": ("rigor", "一元最小二乘回归 y=intercept+slope*x，提供 R² 和斜率检验。", {"x": "paired", "y": "paired"}),
    "two_sample_t_test": ("rigor", "两组独立样本的双侧 Welch t 检验，不假定方差相等。", {"a": "sample", "b": "sample"}),
}
MAX_FRAME = 16384
MAX_RESULT = 4096


def configured_servers():
    path = os.environ.get("MM_MCP_SOCKET")
    return list(SERVERS) if path and Path(path).is_socket() else []


def schema(kind):
    minimum = {"vector": 1, "paired": 3, "sample": 2, "matrix": 1}[kind]
    items = schema("vector") if kind == "matrix" else {"type": "number", "minimum": -1e12, "maximum": 1e12}
    return {"type": "array", "minItems": minimum, "maxItems": 12 if kind in ("matrix", "vector") else 200, "items": items}


def definitions(servers):
    return [
        {"type": "function", "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "additionalProperties": False, "required": list(args),
                           "properties": {k: schema(v) for k, v in args.items()}}}}
        for name, (server, description, args) in TOOLS.items() if server in servers
    ]


def validate(name, arguments):
    """Never accept code, paths, credentials, arbitrary tool names or endpoints."""
    if name not in TOOLS or not isinstance(arguments, dict) or arguments.keys() != TOOLS[name][2].keys():
        raise ValueError("arguments")

    def check(values, kind):
        spec = schema(kind)
        if not isinstance(values, list) or not spec["minItems"] <= len(values) <= spec["maxItems"]:
            raise ValueError("dimensions")
        if kind == "matrix":
            for row in values:
                check(row, "vector")
                if len(row) != len(values[0]):
                    raise ValueError("ragged")
        elif any(type(v) not in (int, float) or not -1e12 <= v <= 1e12 for v in values):
            raise ValueError("numbers")
        if kind == "paired" and len(set(values)) < 2:
            raise ValueError("constant")

    for key, kind in TOOLS[name][2].items():
        check(arguments[key], kind)
    if "x" in arguments and len(arguments["x"]) != len(arguments["y"]):
        raise ValueError("unpaired")
    if name in ("solve_linear_system", "matrix_multiply"):
        a, b = arguments["a"], arguments["b"]
        if len(a[0]) != len(b) or (name == "solve_linear_system" and len(a) != len(b)):
            raise ValueError("dimensions")


def numeric_result(name, data):
    """Return only known result fields. Never forward server text to the model."""
    if not isinstance(data, dict):
        raise ValueError("no result")
    keys = {
        "descriptive_statistics": ("count", "mean", "median", "sum", "min", "max", "stdev", "pstdev", "variance", "pvariance"),
        "solve_linear_system": ("result",),
        "matrix_multiply": ("result",),
        "simple_linear_regression": ("slope", "intercept", "r_squared", "n", "slope_p_value", "slope_confidence_interval"),
    }.get(name, ("statistic", "p_value", "df", "confidence_interval"))

    def clean(value, depth=0):
        if depth < 2 and isinstance(value, list) and 1 <= len(value) <= 12:
            return [clean(item, depth+1) for item in value]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("non-numeric")
        return value

    result = {k: clean(data[k]) for k in keys if k != "confidence_interval" or data.get(k) is not None}
    if len(json.dumps(result)) > MAX_RESULT:
        raise ValueError("result too large")
    return result


def invoke(name, arguments, timeout=6):
    validate(name, arguments)
    frame = json.dumps({"name": name, "arguments": arguments}, allow_nan=False).encode() + b"\n"
    if len(frame) > MAX_FRAME:
        raise ValueError("oversize")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(os.environ["MM_MCP_SOCKET"])
        sock.sendall(frame)
        with sock.makefile("rb") as reader:
            raw = reader.readline(MAX_FRAME)
    if not raw.endswith(b"\n"):
        raise OSError("missing reply")
    response = json.loads(raw)
    if response.get("error") == "invalid":
        raise ValueError("computation rejected")
    if "data" not in response:
        raise OSError("service unavailable")
    return numeric_result(name, response["data"])
