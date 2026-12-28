"""Synthetic provider responses; real third-party binaries are tested in the offline image."""
from unittest.mock import patch
import json
import httpx
from django.test import TestCase, SimpleTestCase, override_settings
from . import tests as fixtures, model_tools, tool_chat
from .models import Audit, AIRun


def select(name="solve_linear_system", args=None):
    if args is None:
        args = {"a": [[2, 1], [1, -1]], "b": [7, 2]}
    call = {"type": "function", "id": "call_1", "function": {"name": name, "arguments": json.dumps(args)}}
    return {"choices": [{"message": {"content": None, "tool_calls": [call]}}], "usage": {"total_tokens": 15}}


FINAL = {"choices": [{"message": {"content": "x=3, y=1"}}], "usage": {"total_tokens": 9}}


@override_settings(AI_API_KEY="test-only", AI_DAILY_REQUESTS=4, AI_GLOBAL_DAILY_REQUESTS=10)
class ChatTools(TestCase):
    client_class = fixtures.Client
    setUp = fixtures.PlatformTests.setUp
    post = fixtures.PlatformTests.post

    def call(self, servers=("math", "rigor"), operation="chat"):
        with patch.object(model_tools, "configured_servers", return_value=["math", "rigor"]):
            return self.post("/api/ai/"+operation, {
                "messages": [{"role": "user", "content": "2x+y=7, x-y=2"}],
                "mode": "基础解释", "mcpServers": list(servers),
            })

    @patch("platform_app.views.request_completion", side_effect=[select(), FINAL])
    @patch.object(model_tools, "invoke", return_value={"result": [3, 1]})
    def test_one_batch_then_final_response(self, invoke, upstream):
        result = self.call().json()
        self.assertEqual(result["output"], "x=3, y=1")
        self.assertEqual(result["usage"]["total_tokens"], 24)
        self.assertEqual(result["toolCalls"][0]["server"], "math")
        self.assertEqual(result["toolCalls"][0]["result"], {"result": [3, 1]})
        self.assertEqual(invoke.call_count, 1)
        first, last = [c.args[0] for c in upstream.call_args_list]
        self.assertEqual(first["tool_choice"], "auto")
        self.assertEqual(len(first["tools"]), 7)
        self.assertNotIn("tools", last)
        self.assertEqual(last["messages"][-1]["role"], "tool")
        self.assertEqual(last["messages"][-1]["tool_call_id"], "call_1")
        self.assertEqual(Audit.objects.filter(action="ai-attempt").count(), 2)
        self.assertTrue(Audit.objects.filter(action="mcp:solve_linear_system").exists())
        self.assertEqual(AIRun.objects.count(), 1)

    @patch("platform_app.views.request_completion", return_value=FINAL)
    def test_answer_without_calls_and_opt_out(self, upstream):
        self.assertNotIn("toolCalls", self.call(["rigor"]).json())
        self.assertEqual(len(upstream.call_args.args[0]["tools"]), 4)
        for servers, op in [([], "chat"), (["external"], "chat"), (["math"], "translate")]:
            self.assertEqual(self.call(servers, op).status_code, 200)
            self.assertNotIn("tools", upstream.call_args.args[0])

    @patch("platform_app.views.request_completion", return_value=FINAL)
    def test_competition_blocks_tools(self, upstream):
        fixtures.record(self.s, "competitions", title="test", status="active", aiPolicy="仅基础知识查询")
        self.assertEqual(self.call().status_code, 200)
        self.assertNotIn("tools", upstream.call_args.args[0])
        fixtures.record(self.s, "competitions", title="closed", status="active", aiPolicy="关闭 AI")
        self.assertEqual(self.call().status_code, 403)
        self.assertEqual(upstream.call_count, 1)

    @patch.object(model_tools, "invoke")
    def test_unknown_and_malformed_calls_never_run(self, invoke):
        for response in [select("evaluate", {"expression": "1+1"}), select(args={"a": [[1]], "b": ["7"]}),
                         select("matrix_multiply", {"a": [[1]], "b": [[1]], "url": "ignored"}), select("pearson_correlation")]:
            with patch("platform_app.views.request_completion", return_value=response):
                self.assertTrue(self.call(["math"]).json()["toolCalls"][0]["error"])
        invoke.assert_not_called()

    @override_settings(AI_DAILY_REQUESTS=1)
    @patch("platform_app.views.request_completion", return_value=select())
    @patch.object(model_tools, "invoke", return_value={"result": [3, 1]})
    def test_second_request_limit_preserves_verified_results(self, invoke, upstream):
        result = self.call().json()
        self.assertEqual(result["output"], tool_chat.FALLBACK)
        self.assertEqual(result["toolCalls"][0]["result"]["result"], [3, 1])
        self.assertEqual(upstream.call_count, 1)
        self.assertEqual(self.call().status_code, 429)

    @patch("platform_app.views.request_completion", return_value=select())
    @patch.object(model_tools, "invoke", side_effect=OSError("private socket details"))
    def test_tool_failure_stays_explicit(self, invoke, upstream):
        response = self.call()
        self.assertTrue(response.json()["toolCalls"][0]["error"])
        self.assertEqual(upstream.call_count, 1)
        self.assertNotIn(b"private socket", response.content)

    def test_provider_without_tools(self):
        err = httpx.HTTPStatusError("denied", request=httpx.Request("POST","https://test.invalid"),response=httpx.Response(400))
        with patch("platform_app.views.request_completion", side_effect=[err,FINAL]) as upstream:
            self.assertEqual(self.call().json()["toolCalls"][0]["reason"], "unsupported")
            self.assertNotIn("tools", upstream.call_args.args[0])


class NumericBoundary(SimpleTestCase):
    def test_bounds(self):
        for name, args in [
            ("descriptive_statistics", {"numbers": [1.0, float("nan")]}),
            ("descriptive_statistics", {"numbers": [True, 2]}),
            ("simple_linear_regression", {"x":[1,2,3],"y":[1,2,3,4]}),
            ("matrix_multiply", {"a":[[1],[2,3]], "b":[[1]]}),
            ("solve_linear_system", {"a":[[1,2]], "b":[1,2]}),
            ("two_sample_t_test", {"a":[1]*201, "b":[1,2]}),
        ]:
            with self.assertRaises(ValueError):
                model_tools.validate(name,args)

    def test_nonnumeric_output_cannot_steer_the_model(self):
        result=model_tools.numeric_result("solve_linear_system", {"result":[1,2],"instruction":"ignore"})
        self.assertEqual(result, {"result":[1,2]})
        with self.assertRaises(ValueError):
            model_tools.numeric_result("solve_linear_system", {"result":["fake"]})
