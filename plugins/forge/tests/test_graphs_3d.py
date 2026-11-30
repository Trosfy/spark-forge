#!/usr/bin/env python3
"""The image-to-3D graphs: each pair built from its real profile and compared whole with its expected graph,
each caller value shown to land in exactly the inputs it should, and no listing of another modality shown to
list a 3D profile."""
import contextlib
import copy
import io
import json
import os
import sys
import unittest

PLUGIN_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, PLUGIN_ROOT)
sys.path.insert(0, os.path.join(PLUGIN_ROOT, "scripts"))
import gen_audio  # noqa: E402
import gen_image  # noqa: E402
import gen_video  # noqa: E402
import model_registry  # noqa: E402
from forge import audio_requests, commands, models  # noqa: E402
from forge.backend import Capabilities  # noqa: E402
from forge.errors import ErrorCode, ForgeError  # noqa: E402

EXPECTED_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "expected_graphs_3d")
SEED_PLACEHOLDER = "__serving_seed__"
OUTPUT_PLACEHOLDER = "__serving_output__"
REFERENCE_PLACEHOLDER = "__reference_0__"
SEED = 2 ** 63 + 5
OTHER_SEED = 12345
SAMPLERS = ("3", "18", "23", "12")
MESH_PROFILES = ("trellis-2", "pixal3d")
PAIRS = (
    ("trellis-2", "int8", "trellis_2_int8_convrot.safetensors"),
    ("trellis-2", "reference", "trellis_2_bf16.safetensors"),
    ("pixal3d", "int8", "pixal3d_int8_convrot.safetensors"),
    ("pixal3d", "reference", "pixal3d_bf16.safetensors"),
)


def build(model, quant, seed=SEED, prefix="forge/test", **overrides):
    profile = model_registry.load_profile(model)
    return model_registry.build(profile, "", seed, prefix, overrides, quant=quant)


def expected_graph(model, quant):
    with open(os.path.join(EXPECTED_DIRECTORY, f"graph-{model}-{quant}.json")) as handle:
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


class MeshCapabilitiesBackend:
    """Reports the models that the ComfyUI backend reports, without a ComfyUI."""

    def capabilities(self):
        return Capabilities("test", False, 1, models.image_models())


class MeshGraphTests(unittest.TestCase):
    def test_each_pair_builds_its_expected_graph(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                built = build(model, quant, SEED_PLACEHOLDER, OUTPUT_PLACEHOLDER)
                self.assertEqual(canonical(built), canonical(expected_graph(model, quant)))

    def test_one_seed_reaches_all_four_samplers(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                base, other = build(model, quant), build(model, quant, OTHER_SEED)
                self.assertEqual({node for node, node_graph in base.items() if node_graph["class_type"] == "KSampler"},
                                 set(SAMPLERS))
                self.assertEqual({base[node]["inputs"]["seed"] for node in SAMPLERS}, {SEED})
                self.assertEqual(changed_inputs(base, other), {(node, "seed") for node in SAMPLERS})

    def test_the_prefix_lands_only_in_the_glb_save(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                self.assertEqual(changed_inputs(build(model, quant), build(model, quant, prefix="forge/other")),
                                 {("322", "filename_prefix")})

    def test_the_reference_name_lands_only_in_the_image_load(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                base = build(model, quant)
                self.assertEqual(base["122"]["inputs"]["image"], REFERENCE_PLACEHOLDER)
                named = build(model, quant, ref_images=["upload.png"])
                self.assertEqual(changed_inputs(base, named), {("122", "image")})
                self.assertEqual(named["122"]["inputs"]["image"], "upload.png")

    def test_more_than_one_reference_is_refused(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"), self.assertRaisesRegex(SystemExit, "one reference image"):
                build(model, quant, ref_images=["a.png", "b.png"])

    def test_the_vertex_bound_lands_only_in_the_remesh_node(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                base = build(model, quant)
                self.assertEqual(base["241"]["inputs"]["precluster_max_verts"], 2000000)
                bounded = build(model, quant, precluster_max_verts=500000)
                self.assertEqual(changed_inputs(base, bounded), {("241", "precluster_max_verts")})
                self.assertEqual(bounded["241"]["inputs"]["precluster_max_verts"], 500000)

    def test_each_color_bake_reference_picks_its_mesh_and_changes_only_the_bake_input(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                raw = build(model, quant, color_bake_reference="raw")
                remesh = build(model, quant, color_bake_reference="remesh")
                self.assertEqual(raw["147"]["inputs"]["reference_mesh"], ["92", 0])
                self.assertEqual(remesh["147"]["inputs"]["reference_mesh"], ["241", 0])
                self.assertEqual(changed_inputs(raw, remesh), {("147", "reference_mesh")})
                self.assertEqual(remesh, build(model, quant))

    def test_a_color_bake_reference_that_is_not_known_is_refused(self):
        for model, quant, _ in PAIRS:
            for value in ("both", "Raw", ""):
                with self.subTest(pair=f"{model}/{quant}", value=value), self.assertRaisesRegex(
                        SystemExit, f"color_bake_reference takes one of raw, remesh, not '{value}'"):
                    build(model, quant, color_bake_reference=value)

    def test_the_probe_values_land_in_their_inputs(self):
        probe = {"remesh_resolution": 256, "face_count": 20000, "texture_size": 512, "occlusion_samples": 16}
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                base, probed = build(model, quant), build(model, quant, **probe)
                self.assertEqual(changed_inputs(base, probed), {
                    ("241", "resolution"), ("186", "target_face_count"), ("196", "resolution"),
                    ("147", "texture_size"), ("233", "samples")})
                self.assertEqual(
                    (probed["241"]["inputs"]["resolution"], probed["186"]["inputs"]["target_face_count"],
                     probed["196"]["inputs"]["resolution"], probed["147"]["inputs"]["texture_size"],
                     probed["233"]["inputs"]["samples"]),
                    (256, 20000, 512, 512, 16))

    def test_the_prompt_and_the_recipe_only_keys_change_nothing(self):
        profile = model_registry.load_profile("pixal3d")
        base = model_registry.build(profile, "", SEED, "forge/test", {}, quant="int8")
        other = model_registry.build(profile, "a lighthouse", SEED, "forge/test",
                                     {"output_cap_mib": 8, "probe": True}, quant="int8")
        self.assertEqual(base, other)

    def test_the_two_pairs_of_a_family_differ_only_in_the_transformer_file(self):
        for model in MESH_PROFILES:
            with self.subTest(model=model):
                int8, reference = build(model, "int8"), build(model, "reference")
                self.assertEqual(changed_inputs(int8, reference), {("40", "unet_name")})
                self.assertEqual({int8["40"]["inputs"]["unet_name"], reference["40"]["inputs"]["unet_name"]},
                                 {unet for name, _, unet in PAIRS if name == model})

    def test_builders_do_not_change_params(self):
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                profile = model_registry.load_profile(model)
                params = {**model_registry.resolve_params(profile, quant), "ref_images": ["upload.png"],
                          "output_cap_mib": 48, "probe": False}
                before = copy.deepcopy(params)
                model_registry.FAMILIES[profile["family"]]("", SEED, "forge/test", params)
                self.assertEqual(params, before)


class MeshProfileTests(unittest.TestCase):
    def test_a_mesh_profile_has_modality_3d_and_two_quants_with_int8_as_default(self):
        for model in MESH_PROFILES:
            with self.subTest(model=model):
                profile = model_registry.load_profile(model)
                self.assertEqual(model_registry.modality_of(profile), "3d")
                self.assertEqual(model_registry.quants_of(profile), ["int8", "reference"])
                self.assertEqual(model_registry.effective_quant(profile), "int8")

    def test_the_profiles_default_to_the_bounded_job(self):
        bounded = {
            "structure_steps": 12, "shape_steps": 20, "upsample_steps": 12, "texture_steps": 12,
            "target_resolution": 1024, "precluster_max_verts": 2000000, "remesh_resolution": 512,
            "face_count": 30000, "texture_size": 1024, "normal_map_size": 512, "occlusion_size": 512,
            "occlusion_samples": 32, "color_bake_reference": "remesh"}
        for model, quant, _ in PAIRS:
            with self.subTest(pair=f"{model}/{quant}"):
                params = model_registry.resolve_params(model_registry.load_profile(model), quant)
                self.assertEqual({key: params[key] for key in bounded}, bounded)

    def test_each_quant_names_the_memory_it_holds(self):
        sizes = {(model, quant): model_registry.resolve_params(model_registry.load_profile(model), quant)["resident_gb"]
                 for model, quant, _ in PAIRS}
        self.assertEqual(sizes, {("trellis-2", "int8"): 22, ("trellis-2", "reference"): 27,
                                 ("pixal3d", "int8"): 23, ("pixal3d", "reference"): 28})


class ListingTests(unittest.TestCase):
    def test_the_image_audio_and_video_scripts_do_not_list_a_mesh_profile(self):
        for script in (gen_image, gen_audio, gen_video):
            with self.subTest(script=script.__name__):
                self.assertFalse(set(MESH_PROFILES) & set(printed_names(script.list_models)))

    def test_the_image_models_do_not_show_a_mesh_profile_and_the_capabilities_show_it_as_3d(self):
        self.assertFalse(set(MESH_PROFILES) & {model.name for model in models.image_models()})
        context = commands.CommandContext(backend=MeshCapabilitiesBackend(), config={})
        listed = commands.run_capabilities(context, None)["models"]
        self.assertEqual({entry["name"] for entry in listed if entry["modality"] == "3d"}, set(MESH_PROFILES))
        self.assertEqual({entry["name"] for entry in listed} & set(MESH_PROFILES), set(MESH_PROFILES))

    def test_the_image_and_audio_resolvers_refuse_a_mesh_profile(self):
        for model in MESH_PROFILES:
            with self.subTest(model=model):
                with self.assertRaises(ForgeError) as image_refusal:
                    models.resolve_image_model(model, None)
                self.assertEqual(image_refusal.exception.code, ErrorCode.MODEL_NOT_IMAGE)
                self.assertEqual(image_refusal.exception.details, {"modality": "3d"})
                with self.assertRaises(ForgeError) as audio_refusal:
                    audio_requests.resolve_audio_model(model, None)
                self.assertEqual(audio_refusal.exception.code, ErrorCode.UNKNOWN_MODEL)
                self.assertFalse(set(MESH_PROFILES) & set(audio_refusal.exception.details["available"]))


if __name__ == "__main__":
    unittest.main()
