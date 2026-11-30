"""The `audio` command: argument surface, request checks, licence gate and the ComfyUI audio graph."""
import unittest

from fake_comfyui import FakeComfyUi
from forge_test_support import FakeBackend, run_cli

from forge.backend import AudioJobRequest
from forge.comfyui_backend import ComfyUiBackend
from forge.errors import ErrorCode, ExitCode, ForgeError
from forge.licences import load_licence_records

OPT_IN = ["--allow-non-commercial"]


def audio(*arguments, backend=None):
    backend = FakeBackend() if backend is None else backend
    return run_cli(["audio", *arguments], backend=backend), backend


class SubmitTest(unittest.TestCase):
    def test_ace_step_submits_the_request_with_its_lyrics_and_duration(self):
        run, backend = audio(
            "--prompt", "warm synth pop", "--seed", "7", "--model", "ace-step-1.5",
            "--lyrics", "[Verse]\nla la", "--duration", "60",
        )
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(
            backend.submitted_requests,
            [AudioJobRequest("ace-step-1.5", "turbo-aio", "warm synth pop", 7, "[Verse]\nla la", 60.0)],
        )
        self.assertEqual(run.document["command"], "audio")
        self.assertEqual(run.result["quant"], "turbo-aio")
        self.assertEqual(run.result["duration_seconds"], 60.0)
        self.assertTrue(run.result["licence"]["weights_commercial_use"])

    def test_a_model_without_a_stated_duration_leaves_it_to_the_model(self):
        run, backend = audio("--prompt", "a door slam", "--seed", "1", "--model", "stable-audio-3-small-sfx", *OPT_IN)
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertIsNone(backend.submitted_requests[0].duration_seconds)
        self.assertEqual(backend.submitted_requests[0].quant, "fp32")

    def test_the_model_is_required(self):
        run, backend = audio("--prompt", "x", "--seed", "1")
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
        self.assertEqual(backend.submitted_requests, [])


class ModelChoiceTest(unittest.TestCase):
    def test_an_image_model_is_not_an_audio_model(self):
        run, backend = audio("--prompt", "x", "--seed", "1", "--model", "z-image-turbo")
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.UNKNOWN_MODEL.value)
        self.assertIn("ace-step-1.5", run.error["details"]["available"])
        self.assertNotIn("z-image-turbo", run.error["details"]["available"])
        self.assertEqual(backend.submitted_requests, [])

    def test_an_unknown_quant_is_refused(self):
        run, _ = audio("--prompt", "x", "--seed", "1", "--model", "ace-step-1.5", "--quant", "fp4")
        self.assertEqual(run.exit_code, ExitCode.USAGE)


class RequestCheckTest(unittest.TestCase):
    def refused(self, model, *arguments, field):
        run, backend = audio("--seed", "1", "--model", model, *OPT_IN, *arguments)
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
        self.assertEqual(run.error["details"]["field"], field, run.error)
        self.assertEqual(backend.submitted_requests, [])
        return run

    def test_the_byte_caps_count_utf8_bytes_and_the_cap_itself_is_admitted(self):
        for model, cap in (("ace-step-1.5", 512), ("stable-audio-3-small-sfx", 255), ("minimax-music-3", 2048)):
            with self.subTest(model=model):
                run, _ = audio("--prompt", "a" * cap, "--seed", "1", "--model", model, *OPT_IN)
                self.assertEqual(run.exit_code, 0, run.document)
                self.refused(model, "--prompt", "a" * (cap + 1), field="prompt")
        self.refused("stable-audio-3-small-sfx", "--prompt", "é" * 128, field="prompt")

    def test_the_lyrics_caps(self):
        for model, cap in (("ace-step-1.5", 4096), ("minimax-music-3", 1400)):
            with self.subTest(model=model):
                run, _ = audio("--prompt", "p", "--lyrics", "l" * cap, "--seed", "1", "--model", model, *OPT_IN)
                self.assertEqual(run.exit_code, 0, run.document)
                self.refused(model, "--prompt", "p", "--lyrics", "l" * (cap + 1), field="lyrics")

    def test_a_model_without_a_lyrics_slot_refuses_lyrics(self):
        self.refused("stable-audio-3-small-sfx", "--prompt", "p", "--lyrics", "la", field="lyrics")

    def test_an_empty_lyric_is_admitted(self):
        run, backend = audio("--prompt", "p", "--lyrics", "", "--seed", "1", "--model", "ace-step-1.5")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.submitted_requests[0].lyrics, "")

    def test_refused_strings_per_model(self):
        cases = (
            ("ace-step-1.5", "a <|im_start|> b"),
            ("ace-step-1.5", "a <think> b"),
            ("ace-step-1.5", "a </THINK> b"),
            ("ace-step-1.5", "embedding:name"),
            ("stable-audio-3-small-sfx", "embedding:name"),
            ("minimax-music-3", "a <|caption_end|> b"),
            ("ace-step-1.5", "a\x00b"),
        )
        for model, text in cases:
            with self.subTest(model=model, text=text):
                self.refused(model, "--prompt", text, field="prompt")
        self.refused("ace-step-1.5", "--prompt", "p", "--lyrics", "<|im_end|>", field="lyrics")
        self.refused("minimax-music-3", "--prompt", "p", "--lyrics", "<|lyrics_end|>", field="lyrics")

    def test_minimax_requires_nfc_text(self):
        self.refused("minimax-music-3", "--prompt", "é", field="prompt")
        self.refused("minimax-music-3", "--prompt", "p", "--lyrics", "é", field="lyrics")

    def test_a_blank_prompt_is_refused(self):
        run, _ = audio("--prompt", "   ", "--seed", "1", "--model", "ace-step-1.5")
        self.assertEqual(run.exit_code, ExitCode.USAGE)

    def test_the_duration_must_be_one_the_model_lists(self):
        for model, allowed, refused in (
            ("ace-step-1.5", ("30", "60", "120"), "45"),
            ("stable-audio-3-small-sfx", ("2", "5", "10"), "30"),
            ("minimax-music-3", ("60", "120"), "10"),
        ):
            for seconds in allowed:
                with self.subTest(model=model, seconds=seconds):
                    run, _ = audio("--prompt", "p", "--seed", "1", "--model", model, "--duration", seconds, *OPT_IN)
                    self.assertEqual(run.exit_code, 0, run.document)
            with self.subTest(model=model, seconds=refused):
                run = self.refused(model, "--prompt", "p", "--duration", refused, field="duration")
                self.assertEqual([str(value) for value in run.error["details"]["allowed_seconds"]], list(allowed))

    def test_ace_step_takes_no_tempo_key_signature_or_language(self):
        for flag in ("--bpm", "--key", "--timesignature", "--language"):
            with self.subTest(flag=flag):
                run, _ = audio("--prompt", "p", "--seed", "1", "--model", "ace-step-1.5", flag, "x")
                self.assertEqual(run.exit_code, ExitCode.USAGE)


class LicenceGateTest(unittest.TestCase):
    def test_a_conditional_model_needs_the_opt_in(self):
        for model in ("stable-audio-3-small-sfx", "minimax-music-3"):
            with self.subTest(model=model):
                run, backend = audio("--prompt", "p", "--seed", "1", "--model", model)
                run.assert_failure(
                    self, exit_code=ExitCode.REFUSED, code=ErrorCode.NON_COMMERCIAL_OPT_IN_REQUIRED.value
                )
                self.assertEqual(backend.submitted_requests, [])

    def test_commercial_safe_refuses_a_conditional_model_even_with_the_opt_in(self):
        run, backend = audio(
            "--prompt", "p", "--seed", "1", "--model", "minimax-music-3", "--commercial-safe", *OPT_IN
        )
        run.assert_failure(self, exit_code=ExitCode.REFUSED, code=ErrorCode.COMMERCIAL_USE_REFUSED.value)
        self.assertEqual(backend.submitted_requests, [])

    def test_ace_step_runs_without_the_opt_in(self):
        run, _ = audio("--prompt", "p", "--seed", "1", "--model", "ace-step-1.5", "--commercial-safe")
        self.assertEqual(run.exit_code, 0, run.document)


class LicenceRecordTest(unittest.TestCase):
    def test_the_audio_records_state_their_conditions(self):
        records = load_licence_records()
        ace = records["ace-step-1.5"]
        self.assertTrue(ace.verified)
        self.assertTrue(ace.commercially_usable)
        minimax = records["minimax-music-3"]
        self.assertFalse(minimax.commercially_usable)
        self.assertIn("MiniMax-Music3", minimax.outputs_note)
        sfx = records["stable-audio-3-small-sfx"]
        self.assertFalse(sfx.commercially_usable)
        self.assertFalse(sfx.verified)
        self.assertIn("Gemma", sfx.weights_licence)
        self.assertIn("Powered by Stability AI", sfx.outputs_note)


class ComfyUiAudioGraphTest(unittest.TestCase):
    def submit_and_read_graph(self, request):
        with FakeComfyUi() as fake:
            ComfyUiBackend(fake.base_url, 1024).submit(request)
            return fake.submitted_graphs[0]

    def test_an_ace_step_job_reaches_the_graph_with_its_lyrics_duration_and_audio_prefix(self):
        graph = self.submit_and_read_graph(AudioJobRequest("ace-step-1.5", "turbo-aio", "synth", 9, "la", 60.0))
        encoder = next(n for n in graph.values() if n["class_type"] == "TextEncodeAceStepAudio1.5")
        self.assertEqual(
            {key: encoder["inputs"][key] for key in ("tags", "lyrics", "seed", "duration")},
            {"tags": "synth", "lyrics": "la", "seed": 9, "duration": 60.0},
        )
        save = next(n for n in graph.values() if n["class_type"] == "SaveAudioMP3")
        self.assertTrue(save["inputs"]["filename_prefix"].startswith("forge/audio/"))
        # The submitted graph saves the peak-limited audio, not the decode.
        volume = graph[save["inputs"]["audio"][0]]
        self.assertEqual((volume["class_type"], graph[volume["inputs"]["audio"][0]]["class_type"]),
                         ("AudioAdjustVolume", "AudioMerge"))

    def test_a_sound_effect_job_uses_the_profile_duration_when_none_is_given(self):
        graph = self.submit_and_read_graph(AudioJobRequest("stable-audio-3-small-sfx", "fp32", "door", 3))
        latent = next(n for n in graph.values() if n["class_type"] == "EmptyLatentAudio")
        self.assertEqual(latent["inputs"]["seconds"], 5.0)

    def test_a_minimax_job_reaches_the_encoder(self):
        graph = self.submit_and_read_graph(AudioJobRequest("minimax-music-3", "int8", "pop", 4, "[verse]", 120.0))
        encoder = next(n for n in graph.values() if n["class_type"] == "MiniMaxMusic3TextEncode")
        self.assertEqual(encoder["inputs"]["max_duration"], 120.0)
        self.assertEqual(encoder["inputs"]["lyrics"], "[verse]")


if __name__ == "__main__":
    unittest.main()
