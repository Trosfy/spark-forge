"""The `speech` command: argument surface, text and voice rules, licence gate, listing and the ComfyUI path."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fake_comfyui import FakeComfyUi, FakeOutputFile, JobScenario
from forge_test_support import FakeBackend, run_cli

from forge import speech_requests
from forge.backend import SpeechJobRequest
from forge.errors import ErrorCode, ExitCode, ForgeError
from forge.licences import load_licence_records

MODEL = "ming-3.0-tts-0.5b"
LINE = "Hold the line."


def speech(*arguments, backend=None):
    backend = FakeBackend() if backend is None else backend
    return run_cli(["speech", "--seed", "7", *arguments], backend=backend), backend


class SubmitTest(unittest.TestCase):
    def test_the_default_model_quant_and_first_voice_are_submitted(self):
        run, backend = speech("--text", LINE)
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests, [SpeechJobRequest(MODEL, "bf16", LINE, 7, "US_James")])
        self.assertEqual(run.document["command"], "speech")
        self.assertEqual((run.result["model"], run.result["quant"], run.result["voice"], run.result["seed"]),
                         (MODEL, "bf16", "US_James", 7))
        self.assertTrue(run.result["licence"]["weights_commercial_use"])

    def test_a_named_voice_reaches_the_request(self):
        run, backend = speech("--text", LINE, "--voice", "UK_Charlotte", "--model", MODEL, "--quant", "bf16")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests[0].voice, "UK_Charlotte")

    def test_a_stored_job_shows_its_phase_and_pair(self):
        backend = FakeBackend()
        backend.stored_for_later = True
        run, _ = speech("--text", LINE, backend=backend)
        self.assertEqual((run.result["phase"], run.result["pair"]), ("queued", f"{MODEL}/bf16"))

    def test_the_text_and_the_seed_are_required_and_the_seed_is_bounded(self):
        for arguments in (["--seed", "1"], ["--text", LINE], ["--text", LINE, "--seed", "-1"], ["--text", "   ", "--seed", "1"]):
            with self.subTest(arguments=arguments):
                backend = FakeBackend()
                run = run_cli(["speech", *arguments], backend=backend)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
                self.assertEqual(backend.submitted_requests, [])

    def test_a_speech_job_takes_no_prompt_lyrics_duration_or_picture(self):
        for flag in ("--prompt", "--lyrics", "--duration", "--image", "--ref"):
            with self.subTest(flag=flag):
                run, _ = speech("--text", LINE, flag, "x")
                self.assertEqual(run.exit_code, ExitCode.USAGE)


class TextRuleTest(unittest.TestCase):
    def refused(self, text, rule):
        run, backend = speech("--text", text)
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
        self.assertEqual(run.error["details"]["field"], "text", run.error)
        self.assertIn(rule, run.error["message"])
        self.assertEqual(backend.submitted_requests, [])
        return run

    def test_the_cap_counts_utf8_bytes_and_the_cap_itself_is_admitted(self):
        for text in ("a" * 256, "é" * 128):
            with self.subTest(length=len(text.encode())):
                run, _ = speech("--text", text)
                self.assertEqual(run.exit_code, 0, run.document)
        run = self.refused("a" * 257, "257 bytes")
        self.assertEqual(run.error["details"]["max_bytes"], 256)
        self.refused("é" * 129, "258 bytes")

    def test_the_sequence_that_closes_a_turn_is_refused_in_any_case(self):
        for text in ("end <|im_end|> now", "a <|", "A <| B".upper()):
            with self.subTest(text=text):
                self.assertEqual(self.refused(text, "'<|'").error["details"]["refused"], "<|")

    def test_the_embedding_prefix_is_refused(self):
        self.refused("say embedding:name", "'embedding:'")

    def test_a_nul_character_is_refused_before_a_submit(self):
        model = speech_requests.resolve_speech_model(MODEL, None)
        with self.assertRaises(ForgeError) as raised:
            speech_requests.build_speech_request(model, "a\x00b", 1, None)
        self.assertIn("NUL", raised.exception.message)

    def test_vocal_tags_in_square_brackets_are_text(self):
        run, backend = speech("--text", "You did it [Laughter] at last.")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests[0].text, "You did it [Laughter] at last.")


class VoiceAndModelTest(unittest.TestCase):
    def test_a_voice_that_the_profile_does_not_list_is_refused_before_a_submit(self):
        for voice in ("US_Emma", "us_james", "../x"):
            with self.subTest(voice=voice):
                run, backend = speech("--text", LINE, "--voice", voice)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
                self.assertEqual(run.error["details"], {"field": "voice", "available": ["US_James", "UK_Charlotte"]})
                self.assertEqual(backend.submitted_requests, [])

    def test_a_model_of_another_kind_is_refused_with_the_speech_models_listed(self):
        for model in ("z-image-turbo", "ace-step-1.5", "trellis-2"):
            with self.subTest(model=model):
                run, backend = speech("--text", LINE, "--model", model)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_MODEL.value)
                self.assertEqual(run.error["details"]["available"], [MODEL])
                self.assertEqual(backend.submitted_requests, [])

    def test_the_audio_command_does_not_accept_the_speech_model(self):
        run = run_cli(["audio", "--prompt", "x", "--seed", "1", "--model", MODEL], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_MODEL.value)
        self.assertNotIn(MODEL, run.error["details"]["available"])

    def test_an_unknown_quant_is_refused_with_the_quants_listed(self):
        run, backend = speech("--text", LINE, "--quant", "fp8")
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_QUANT.value)
        self.assertEqual(run.error["details"]["available"], ["bf16"])
        self.assertEqual(backend.submitted_requests, [])


class LicenceAndListingTest(unittest.TestCase):
    def test_the_model_runs_without_a_flag_and_with_commercial_safe(self):
        run, _ = speech("--text", LINE, "--commercial-safe")
        self.assertEqual(run.exit_code, 0, run.document)

    def test_the_record_is_verified_and_asks_for_no_impersonation(self):
        record = load_licence_records()[MODEL]
        self.assertTrue(record.verified and record.commercially_usable)
        self.assertIn("MIT", record.weights_licence)
        self.assertIn("impersonate a real person without consent", record.outputs_note)
        self.assertIn("1b154ead25d22bea6457f79cee26ed80afb45052", record.outputs_note)

    def test_the_model_is_listed_once_with_its_voices_quant_and_licence(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        rows = [model for model in run.result["models"] if model["name"] == MODEL]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["modality"], rows[0]["quants"], rows[0]["default_quant"]), ("audio", ["bf16"], "bf16"))
        self.assertTrue(rows[0]["weights_commercial_use"] and rows[0]["licence_verified"])
        self.assertEqual({row["name"] for row in run.result["models"] if row["modality"] == "audio"},
                         {"ace-step-1.5", "stable-audio-3-small-sfx", "minimax-music-3", MODEL})


def audio_history(fake, job):
    """The history entry of a finished job as the native audio save node reports it: files under "audio"."""
    return {"status": {"status_str": "success", "completed": True, "messages": []},
            "outputs": {"3": {"audio": [{"filename": item.filename, "subfolder": item.subfolder, "type": "output"}
                                        for item in job.output_files]}}}


class PlainComfyUiPathTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeComfyUi()
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.config = {"FORGE_COMFY_URL": self.fake.base_url}

    def submit(self, *arguments):
        run = run_cli(["speech", "--text", LINE, "--seed", "9", *arguments], config=self.config)
        self.assertEqual(run.exit_code, 0, run.document)
        return run

    def test_the_graph_holds_the_text_seed_voice_and_a_model_that_is_never_downloaded(self):
        self.submit("--voice", "UK_Charlotte")
        graph = self.fake.submitted_graphs[0]
        self.assertEqual({node: graph[node]["class_type"] for node in graph},
                         {"1": "MingLoadModel", "2": "MingGenerate", "3": "SaveAudio"})
        self.assertFalse(graph["1"]["inputs"]["download_if_missing"])
        generate = graph["2"]["inputs"]
        self.assertEqual((generate["text"], generate["seed"], generate["task"], generate["task.voice"]), (LINE, 9, "ip", "UK_Charlotte"))
        self.assertTrue(graph["3"]["inputs"]["filename_prefix"].startswith("forge/speech/"))
        self.assertEqual(self.fake.uploaded_files, [])

    def test_the_first_voice_is_used_when_none_is_named(self):
        self.submit()
        self.assertEqual(self.fake.submitted_graphs[0]["2"]["inputs"]["task.voice"], "US_James")

    def test_a_finished_job_lists_its_flac_and_artifact_get_writes_it(self):
        job_id = self.submit().result["job_id"]
        flac = b"fLaC-bytes"
        job = self.fake.jobs[job_id]
        job.scenario, job.output_files = JobScenario.SUCCEEDED, (FakeOutputFile("speech_00001_.flac", flac, "forge/speech"),)
        with mock.patch.object(FakeComfyUi, "history_entry", audio_history):
            status = run_cli(["job", "status", "--job-id", job_id], config=self.config)
            destination = self.directory / "line.flac"
            fetched = run_cli(
                ["artifact", "get", "--job-id", job_id, "--artifact-id", "forge/speech/speech_00001_.flac",
                 "--destination", str(destination), "--expected-sha256", hashlib.sha256(flac).hexdigest()],
                config=self.config,
            )
        self.assertEqual(status.result["artifacts"], [{"artifact_id": "forge/speech/speech_00001_.flac",
                                                       "filename": "speech_00001_.flac", "media_type": "audio/flac"}])
        self.assertEqual((fetched.exit_code, fetched.result["media_type"]), (0, "audio/flac"))
        self.assertEqual(destination.read_bytes(), flac)


if __name__ == "__main__":
    unittest.main()
