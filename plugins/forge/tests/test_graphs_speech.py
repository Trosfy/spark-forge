#!/usr/bin/env python3
"""The speech graph: built from its real profile and compared whole with its expected graph for each voice, each
caller value shown to land in exactly the inputs it should, and the image, video and audio commands shown to refuse it."""
import contextlib
import copy
import io
import json
import os
import sys
import unittest
import unittest.mock

PLUGIN_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, PLUGIN_ROOT)
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
import gen_image  # noqa: E402
import gen_video  # noqa: E402
import ming3_tts_graph  # noqa: E402
import model_registry  # noqa: E402
from forge import audio_requests, models  # noqa: E402
from forge.errors import ErrorCode, ForgeError  # noqa: E402

EXPECTED_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "expected_graphs_speech")
PROFILE = "ming-3.0-tts-0.5b"
VOICES = ("US_James", "UK_Charlotte")
TEXT_PLACEHOLDER = "__serving_prompt__"
SEED_PLACEHOLDER = "__serving_seed__"
OUTPUT_PLACEHOLDER = "__serving_output__"
SEED = 2 ** 63 + 5


def build(text="Hold the line.", seed=SEED, prefix="forge/test", **overrides):
    return model_registry.build(model_registry.load_profile(PROFILE), text, seed, prefix, overrides, quant="bf16")


def expected_graph(voice):
    with open(os.path.join(EXPECTED_DIRECTORY, f"graph-ming-{voice}.json")) as handle:
        return json.load(handle)


def canonical(graph):
    return json.dumps(graph, sort_keys=True)


def changed_inputs(before, after):
    assert before.keys() == after.keys()
    return {(node, name) for node in before for name in before[node]["inputs"]
            if before[node]["inputs"][name] != after[node]["inputs"].get(name)}


def printed_names(list_models):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        list_models()
    return [line.split()[0] for line in output.getvalue().splitlines() if line.strip()]


class SpeechGraphTests(unittest.TestCase):
    def test_each_voice_builds_its_expected_graph(self):
        for voice in VOICES:
            with self.subTest(voice=voice):
                built = build(TEXT_PLACEHOLDER, SEED_PLACEHOLDER, OUTPUT_PLACEHOLDER, voice=voice)
                self.assertEqual(canonical(built), canonical(expected_graph(voice)))

    def test_the_first_voice_of_the_profile_is_the_default(self):
        built = build(TEXT_PLACEHOLDER, SEED_PLACEHOLDER, OUTPUT_PLACEHOLDER)
        self.assertEqual(canonical(built), canonical(expected_graph(VOICES[0])))

    def test_the_voice_lands_only_in_the_task_voice_input(self):
        self.assertEqual(changed_inputs(build(voice=VOICES[0]), build(voice=VOICES[1])), {("2", "task.voice")})

    def test_the_text_the_seed_and_the_prefix_land_in_one_input_each(self):
        base = build()
        self.assertEqual(changed_inputs(base, build(text="Another line.")), {("2", "text")})
        self.assertEqual(changed_inputs(base, build(seed=12345)), {("2", "seed")})
        self.assertEqual(changed_inputs(base, build(prefix="forge/other")), {("3", "filename_prefix")})
        self.assertEqual((base["2"]["inputs"]["text"], base["2"]["inputs"]["seed"]), ("Hold the line.", SEED))

    def test_the_form_of_the_task_input_comes_from_one_function(self):
        self.assertEqual(ming3_tts_graph.task_inputs("US_Emma"), {"task": "ip", "task.voice": "US_Emma"})
        inputs = build()["2"]["inputs"]
        self.assertEqual({key: inputs[key] for key in ("task", "task.voice")}, ming3_tts_graph.task_inputs(VOICES[0]))
        with unittest.mock.patch.object(ming3_tts_graph, "task_inputs", lambda voice: {"task": "ip", "voice": voice}):
            changed = build()["2"]["inputs"]
        self.assertEqual(("task.voice" in changed, changed["voice"]), (False, VOICES[0]))

    def test_the_model_is_never_downloaded_and_loads_in_bf16(self):
        for overrides in ({}, {"download_if_missing": True, "precision": "fp32"}):
            with self.subTest(overrides=overrides):
                load = build(**overrides)["1"]["inputs"]
                self.assertEqual(load, {"model": "Ming-3.0-tts-0.5b", "precision": "bf16", "device": "auto",
                                        "download_if_missing": False})

    def test_a_voice_that_the_profile_does_not_list_is_refused(self):
        for voice in ("US_Emma", "us_james", "../x"):
            with self.subTest(voice=voice), self.assertRaisesRegex(SystemExit, "is not one of the voices"):
                build(voice=voice)

    def test_the_graph_is_load_generate_save_and_nothing_else(self):
        graph = build()
        self.assertEqual({node: graph[node]["class_type"] for node in graph},
                         {"1": "MingLoadModel", "2": "MingGenerate", "3": "SaveAudio"})
        self.assertEqual((graph["2"]["inputs"]["model"], graph["3"]["inputs"]["audio"]), (["1", 0], ["2", 0]))

    def test_builders_do_not_change_params(self):
        profile = model_registry.load_profile(PROFILE)
        params = {**model_registry.resolve_params(profile, "bf16"), "voice": VOICES[1], "output_cap_mib": 12, "probe": False}
        before = copy.deepcopy(params)
        model_registry.FAMILIES[profile["family"]]("a line", SEED, "forge/test", params)
        self.assertEqual(params, before)


class SpeechProfileTests(unittest.TestCase):
    def test_the_profile_lists_two_voices_one_quant_and_its_memory(self):
        profile = model_registry.load_profile(PROFILE)
        self.assertEqual(profile["voices"], list(VOICES))
        self.assertEqual(model_registry.quants_of(profile), ["bf16"])
        self.assertEqual(model_registry.effective_quant(profile), "bf16")
        self.assertEqual(model_registry.resolve_params(profile, "bf16")["resident_gb"], 11)

    def test_a_fragment_of_fifty_words_fits_in_the_steps_of_the_profile(self):
        # The pack cuts a text into fragments of up to 50 words, which need about 18 s. One step is 80 ms.
        max_steps = model_registry.resolve_params(model_registry.load_profile(PROFILE), "bf16")["max_steps"]
        self.assertEqual(max_steps, 250)
        self.assertGreaterEqual(max_steps * 0.08, 18)
        self.assertEqual(build()["2"]["inputs"]["max_steps"], max_steps)

    def test_the_profile_is_a_speech_family_with_the_modality_audio(self):
        profile = model_registry.load_profile(PROFILE)
        self.assertIn(profile["family"], model_registry.SPEECH_FAMILIES)
        self.assertEqual(model_registry.modality_of(profile), "audio")
        self.assertFalse(model_registry.SPEECH_FAMILIES & model_registry.AUDIO_FAMILIES)


class ListingTests(unittest.TestCase):
    def test_the_image_and_video_scripts_do_not_list_the_speech_profile(self):
        for script in (gen_image, gen_video):
            with self.subTest(script=script.__name__):
                self.assertNotIn(PROFILE, printed_names(script.list_models))

    def test_the_image_models_do_not_show_the_speech_profile(self):
        self.assertNotIn(PROFILE, {model.name for model in models.image_models()})

    def test_the_image_and_audio_commands_refuse_the_speech_profile(self):
        with self.assertRaises(ForgeError) as image_refusal:
            models.resolve_image_model(PROFILE, None)
        self.assertEqual(image_refusal.exception.code, ErrorCode.MODEL_NOT_IMAGE)
        self.assertEqual(image_refusal.exception.details, {"modality": "audio"})
        with self.assertRaises(ForgeError) as audio_refusal:
            audio_requests.resolve_audio_model(PROFILE, None)
        self.assertEqual(audio_refusal.exception.code, ErrorCode.UNKNOWN_MODEL)
        self.assertNotIn(PROFILE, audio_refusal.exception.details["available"])


if __name__ == "__main__":
    unittest.main()
