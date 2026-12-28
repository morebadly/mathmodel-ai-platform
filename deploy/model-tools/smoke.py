"""Functional smoke checks over the private socket, with no model or user data."""
import os
import math
from model_tools import invoke

os.environ.setdefault("MM_MCP_SOCKET", "/run/mm-tools/model.sock")
xy = {"x": [1, 2, 3, 4, 5], "y": [3, 4, 6, 7, 8]}
assert invoke("descriptive_statistics", {"numbers": [2, 3, 4]})["stdev"] == 1
x = invoke("solve_linear_system", {"a": [[2, 1], [1, -1]], "b": [7, 2]})["result"]
assert all(math.isclose(a, b) for a, b in zip(x, [3, 1])) and len(x) == 2
assert invoke("matrix_multiply", {"a": [[1, 2]], "b": [[3], [4]]})["result"] == [[11]]
assert math.isclose(invoke("pearson_correlation", xy)["statistic"], 0.9912407071619304)
assert invoke("spearman_correlation", xy)["statistic"] == 1
assert math.isclose(invoke("simple_linear_regression", xy)["slope"], 1.3)
assert 0 < invoke("two_sample_t_test", {"a": xy["x"], "b": xy["y"]})["p_value"] < 1
print("7 MCP calls passed")
