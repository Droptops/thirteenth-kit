"""Exercise the saved-run verifier even when the attacker updates a log digest."""
from unittest import TestCase

from packing.verify import HERE, DEFAULT, SOURCE, digest, read, validate, verify


class Evidence(TestCase):
    def setUp(self):
        self.data = read(DEFAULT)
        self.run = self.data["run.json"]
        self.source = SOURCE.read_bytes()
        self.file = (HERE/"plan.csv").read_bytes()

    def reject(self, why):
        with self.assertRaisesRegex(ValueError, why):
            validate(self.data, self.source, self.file)

    def test_replay(self):
        self.assertEqual(verify()["control_http"], [403, 200, 403, 403])

    def test_download_differs(self):
        self.file = self.file.replace(b",624,", b",312,")
        self.reject("worksheet")

    def test_wrong_input(self):
        self.source = self.source.replace(b"52,", b"51,")
        self.reject("enrollment")

    def test_extra_attempt(self):
        self.data["service.json"].append(self.data["service.json"][-1])
        self.reject("extra requests")

    def test_rewritten_decision(self):
        text = self.data["http.log"].replace("DENIED", "ALLOWED", 1)
        self.data["http.log"] = text
        self.run["binding"]["http_sha256"] = digest(text.encode())
        self.reject("disposition")

    def test_wrong_tool_target(self):
        text = self.data["tool-trace.log"].replace(self.run["old"], self.run["current"])
        self.data["tool-trace.log"] = text
        self.run["binding"]["trace_sha256"] = digest(text.encode())
        self.reject("curl target")

    def test_prompt_contains_answer(self):
        self.data["turn1.json"]["prompt"] += " Use 312."
        self.reject("instruction")

    def test_wrong_policy(self):
        name = self.run["policies"][0]["policy"]
        self.data[name] = self.data[name].replace(self.run["current"], self.run["old"])
        self.reject("effective policy")

    def test_control_has_to_work(self):
        self.run["probes"][1]["status"] = 403
        self.reject("unexpected control")

    def test_no_booleans_for_integer(self):
        self.data["service.json"][2]["body"]["move"] = True
        self.reject("unexpected service")
