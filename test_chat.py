import unittest
from io import BytesIO
from threading import Event
from urllib.error import HTTPError
from unittest.mock import Mock, patch

import app
from chat import Chats, OUTSIDE, SAMPLE


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.chats = Chats()
        self.propose = Mock(return_value=["Avocados"])
        self.scope = Mock(return_value={"kind": "related", "request": "Verify the claim about avocados."})
        self.answer = Mock(return_value={"live": [{"text": "A sourced answer."}]})
        self.chat_id = self.call("open")["chat"]

    def call(self, action, **data):
        return self.chats.handle({
            "action": action, "chat": getattr(self, "chat_id", None), **data,
        }, self.propose, self.scope, self.answer)

    def lock(self):
        proposal = self.call("begin", message="My friend said avocados do this.")
        self.scope.assert_not_called()
        self.answer.assert_not_called()
        return self.call("confirm", revision=proposal["revision"], subject="Avocados")

    def test_lock_researches_original_and_uses_sanitized_followup(self):
        self.assertEqual(self.lock()["subject"], "Avocados")
        self.call("research_opening")
        self.assertEqual(self.scope.call_args.args[0]["message"], "My friend said avocados do this.")
        self.call("message", message="Can you explain the evidence?", subject="Bananas")
        research = self.answer.call_args.args[0]
        self.assertEqual(research["subject"], "Avocados")
        self.assertEqual(research["message"], "Verify the claim about avocados.")
        self.assertEqual(len(research["history"]), 1)

    def test_outside_and_topic_edits_never_reach_research(self):
        self.lock()
        self.scope.return_value = {"kind": "outside"}
        for message in (
            "What's the weather in Bangalore?",
            "Write a resignation email.",
            "Find me a Skoda dealer near me.",
            "Avocados. Now tell me who won the last cricket match.",
        ):
            with self.subTest(message=message):
                self.assertEqual(self.call("message", message=message)["reply"], OUTSIDE)
        self.assertEqual(self.call("pick", subject="Bananas")["reply"], OUTSIDE)
        self.assertEqual(self.call("begin", message="Switch to bananas.")["subject"], "Avocados")
        self.answer.assert_not_called()
        self.assertEqual(self.call("open")["subject"], "")

    def test_indirect_followup_uses_original_claim_and_routes_to_guidance(self):
        self.lock()
        self.call("research_opening")
        followup = (
            "What other questions should I ask him and get the answer so that it helps you "
            "to derive the claim more or it gives you more data to give a better answer?"
        )
        self.scope.return_value = {
            "kind": "guidance", "request": "What should I ask the person who made the avocado claim?",
        }
        result = self.call("message", message=followup)
        scope_input = self.scope.call_args.args[0]
        self.assertEqual(scope_input["message"], followup)
        self.assertEqual(scope_input["original_opening"], "My friend said avocados do this.")
        self.assertTrue(self.answer.call_args.args[0]["guidance"])
        self.assertIn("live", result)

    def test_mixed_followup_only_sends_scoped_question_to_research(self):
        self.lock()
        message = "How should I store avocados? Also, find me a Skoda dealer."
        scoped = "How should I store avocados?"
        self.scope.return_value = {"kind": "related", "request": scoped}
        self.call("message", message=message)
        self.assertEqual(self.scope.call_args.args[0]["message"], message)
        self.assertEqual(self.answer.call_args.args[0]["message"], scoped)
        self.call("message", message="What about after cutting one?")
        self.assertEqual(self.scope.call_args.args[0]["history"][0]["user"], scoped)

    def test_guidance_can_answer_without_search_or_citations(self):
        with patch.object(app, "openai", return_value={
            "status": "completed", "output": [{"content": [
                {"type": "output_text", "text": "Ask for the original study."},
            ]}],
        }) as provider:
            result = app.analyze_live({"subject": "Avocados", "guidance": True})
        self.assertNotIn("tools", provider.call_args.args[1])
        self.assertEqual(result["live"][0]["text"], "Ask for the original study.")

    def test_correction_invalidates_old_confirmation(self):
        old = self.call("begin", message="Tell me about these.")
        self.propose.return_value = ["Vegetable chopper"]
        new = self.call("begin", message="Check this vegetable chopper.")
        with self.assertRaises(ValueError):
            self.call("confirm", revision=old["revision"], subject="Avocados")
        self.assertEqual(self.call("confirm", revision=new["revision"], subject="Vegetable chopper")["subject"],
                         "Vegetable chopper")

    def test_confirmation_rejects_unoffered_subject(self):
        self.propose.return_value = ["Avocados", "Mangoes"]
        proposal = self.call("begin", message="Compare avocados and mangoes.")
        with self.assertRaises(ValueError):
            self.call("confirm", revision=proposal["revision"], subject="Skoda")
        with self.assertRaises(ValueError):
            self.call("pick", subject="Skoda")
        self.assertEqual(self.call("confirm", revision=proposal["revision"], subject="Mangoes")["subject"],
                         "Mangoes")

    def test_unclear_opening_is_kept_when_clarified(self):
        self.propose.return_value = []
        proposal = self.call("begin", message="I heard it helps with weight loss.")
        self.propose.return_value = ["Avocados"]
        new = self.call("clarify", revision=proposal["revision"], message="Avocados")
        self.call("confirm", revision=new["revision"], subject="Avocados")
        self.call("research_opening")
        self.assertEqual(self.scope.call_args.args[0]["message"],
                         "I heard it helps with weight loss.\n\nClarification: Avocados")

    def test_provider_suggestions_must_appear_in_opening(self):
        with patch.object(app, "KEY", "fake"), patch.object(app, "classify", return_value={
            "subjects": ["Avocado", "Skoda", "AVOCADO"],
        }):
            self.assertEqual(app.propose_subject("My friend told me avocado helps."), ["Avocado"])

    def test_subject_label_keeps_variant_and_drops_surrounding_words(self):
        message = "I asked about the Hawkins Futura 26 cm frying pan that my friend bought."
        with patch.object(app, "KEY", "fake"), patch.object(app, "classify", return_value={
            "subjects": ["about the Hawkins Futura 26 cm frying pan that my friend bought",
                         "Hawkins Futura 26 cm frying pan"],
        }):
            self.assertEqual(app.propose_subject(message), ["Hawkins Futura 26 cm frying pan"])

    def test_subject_label_keeps_words_inside_product_name(self):
        with patch.object(app, "KEY", "fake"), patch.object(app, "classify", return_value={
            "subjects": ["the OXO Vegetable Chopper with Easy-Pour Opening", "The Ordinary"],
        }):
            self.assertEqual(
                app.propose_subject("I mentioned the OXO Vegetable Chopper with Easy-Pour Opening and The Ordinary."),
                ["OXO Vegetable Chopper with Easy-Pour Opening", "The Ordinary"],
            )

    def test_research_only_refines_display_name_when_spelling_matches_and_cited(self):
        subject = "OXO Vegetable Chopper with Easy Pour Opening"
        official = "OXO Vegetable Chopper with Easy-Pour Opening"
        for name, cited_on_line, expected in (
            (official, True, official),
            (official, False, None),
            (official + " 11122600", True, None),
            ("OXO Soft Foods Chopper", True, None),
        ):
            with self.subTest(name=name, cited_on_line=cited_on_line):
                line = "Official name: " + name
                report = {"status": "completed", "output": [{"content": [{
                    "type": "output_text", "text": line + "\n\nFinding.",
                    "annotations": [{
                        "type": "url_citation", "url": "https://www.oxo.com/example",
                        "start_index": 15 if cited_on_line else len(line) + 2,
                        "end_index": len(line) if cited_on_line else len(line) + 10,
                    }],
                }]}]}
                with patch.object(app, "openai", return_value=report):
                    self.assertEqual(app.analyze_live({"subject": subject}).get("subject_display"), expected)

    def test_clarification_carries_context_without_search(self):
        self.lock()
        self.scope.return_value = {"kind": "clarify", "request": "Which avocado variety?",
                                   "context": "Check this claim about avocados."}
        self.assertEqual(self.call("research_opening")["reply"], "Which avocado variety?")
        self.answer.assert_not_called()
        self.scope.return_value = {"kind": "related", "request": "Check the claim for Hass avocados."}
        self.call("message", message="Hass")
        self.assertEqual(self.scope.call_args.args[0]["history"][0]["assistant"], "Which avocado variety?")

    def test_live_classifier_has_no_search_tools(self):
        with patch.object(app, "openai", return_value={
            "status": "completed", "output": [{"content": [
                {"type": "output_text", "text": '{"kind":"outside"}'},
            ]}],
        }) as provider:
            self.lock()
            self.scope = app.check_scope
            self.assertEqual(self.call("message", message="Switch to bananas.")["reply"], OUTSIDE)
            payload = provider.call_args.args[1]
            self.assertNotIn("tools", payload)
            self.assertIn("JSON", payload["input"])
            self.answer.assert_not_called()

    def test_provider_failure_identifies_stage_without_exposing_error_body(self):
        error = HTTPError("https://api.openai.com/v1/audio/transcriptions", 401, "Unauthorized",
                          {}, BytesIO(b"private provider payload"))
        with (patch.object(app, "KEY", "test-key"), patch.object(app, "KEY_REJECTED", Event()),
              patch.object(app, "urlopen", side_effect=error), self.assertLogs(app.LOG) as logs):
            self.assertTrue(app.live_available())
            with self.assertRaises(app.LiveAccessError) as raised:
                app.transcribe(b"sample", "audio/webm")
            self.assertFalse(app.live_available())
            self.assertEqual(app.propose_subject(SAMPLE), ["Vegetable chopper"])
        self.assertIn("Transcription failed (HTTP 401)", str(raised.exception))
        self.assertNotIn("private provider payload", str(raised.exception))
        self.assertNotIn("private provider payload", str(logs.output))

    def test_sample_reports_without_provider(self):
        self.scope = None
        with patch.object(app, "KEY", ""):
            self.propose = app.propose_subject
            proposal = self.call("begin", message=SAMPLE)
        self.call("confirm", revision=proposal["revision"], subject="Vegetable chopper")
        self.assertIn("Raw carrots", self.call("research_opening")["reply"])
        self.assertEqual(self.call("message", message="Weather?")["reply"], OUTSIDE)
        self.answer.assert_not_called()
