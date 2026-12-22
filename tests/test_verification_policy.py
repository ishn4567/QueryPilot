"""Offline checks using stubbed model and database boundaries."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

AGENTS = Path(__file__).resolve().parents[1] / "backend" / "agents"


def load_agent(name):
    spec = importlib.util.spec_from_file_location(name, AGENTS / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.state = dict(user_question="Total sales?", mode="deep",
                          execution_result=dict(row_count=1, columns=["total"], rows=[[20]]))
        self.good = dict(answers_question=True, value_plausible=True,
                         result_shape_correct=True, is_verified=True)
        with patch.dict(sys.modules, {name: MagicMock() for name in (
                "services", "services.data_engine", "services.groq_client",
                "agents", "agents.agent_state", "langgraph", "langgraph.graph")}):
            self.critic = load_agent("critic_agent")
            self.graph = load_agent("graph")
            self.narrator = load_agent("narrator_agent")
        self.score = load_agent("confidence_scorer").run
        self.model = self.critic.call_groq
        self.model.return_value = self.good

    def test_failed_execution_skips_model(self):
        self.state["execution_result"] = {"error": "failed"}
        self.critic.run(self.state)
        self.model.assert_not_called()
        self.assertFalse(self.state["is_verified"])
        self.assertEqual(self.score(self.state)["confidence_score"], 0)

    def test_timeout_avoids_rewrite(self):
        self.model.side_effect = TimeoutError
        self.critic.run(self.state)
        self.assertFalse(self.state["is_verified"])
        self.assertEqual(self.graph._route_after_critic(self.state), "confidence")
        self.assertEqual(self.score(self.state)["confidence_score"], 0)

    def test_malformed_verdict(self):
        for response in ({}, None, dict(self.good, is_verified="false"),
                         dict(self.good, value_plausible=1)):
            with self.subTest(response=response):
                self.model.return_value = response
                self.critic.run(self.state)
                self.assertFalse(self.state["is_verified"])
                self.assertTrue(self.state["verification_unavailable"])

    def test_contradiction_retries_with_limit(self):
        self.model.return_value = dict(self.good, answers_question=False)
        self.critic.run(self.state)
        self.assertFalse(self.state["is_verified"])
        for mode in ("deep", "compare"):
            self.state.update(mode=mode, retry_count=0)
            self.assertEqual(self.graph._route_after_critic(self.state), "self_correct")
            self.state["retry_count"] = 2
            self.assertEqual(self.graph._route_after_critic(self.state), "confidence")
        self.state.update(mode="quick", retry_count=0)
        self.assertEqual(self.graph._route_after_critic(self.state), "narrator")
        self.model.return_value = "Sales were 20."
        self.assertTrue(self.narrator.run(self.state)["insight_narrative"].startswith("Unverified"))

    def test_itemized_score(self):
        self.state.update(assumptions=[{"risk": "RISKY"}, {}, {"risk": "SAFE"}], retry_count=2)
        self.critic.run(self.state)
        self.assertTrue(self.state["is_verified"])
        self.assertEqual(self.score(self.state)["confidence_score"], 60)
        ledger = self.state["trust_trace"][-1]["details"]["deductions"]
        self.assertEqual([d["points"] for d in ledger], [15, 10, 10, 5])
        self.model.assert_called_once()

    def test_bounds(self):
        self.state["execution_result"]["row_count"] = 5
        self.critic.run(self.state)
        self.assertEqual(self.score(self.state)["confidence_score"], 100)
        self.state["assumptions"] = [{"risk": "RISKY"}] * 8
        self.assertEqual(self.score(self.state)["confidence_score"], 0)
