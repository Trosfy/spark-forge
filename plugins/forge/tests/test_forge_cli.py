"""The forge command line: JSON shape, exit codes, error classes, licence gate and argument surface."""
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fake_comfyui import FakeComfyUi, FakeOutputFile, JobScenario
from forge_test_support import (
    FAKE_ARTIFACT_ID,
    FAKE_JOB_ID,
    FAKE_MAX_ARTIFACT_BYTES,
    PLUGIN_ROOT,
    FakeBackend,
    isolated_environment,
    run_cli,
    write_config_file,
)

from forge import configuration
from forge.comfyui_backend import ComfyUiBackend
from forge.errors import EXIT_CODE_BY_ERROR_CODE, ErrorCode, ExitCode, ForgeError

SCHEMA_VERSION = 1
IMAGE_ARGUMENTS = ["image", "--prompt", "a brass astrolabe", "--seed", "7"]
ARTIFACT_ARGUMENTS = ["artifact", "get", "--job-id", FAKE_JOB_ID, "--artifact-id", FAKE_ARTIFACT_ID]
COMMAND_LINES = {
    "capabilities": ["capabilities"],
    "image": IMAGE_ARGUMENTS + ["--model", "z-image-turbo"],
    "job status": ["job", "status", "--job-id", FAKE_JOB_ID],
    "artifact get": ARTIFACT_ARGUMENTS + ["--destination", "unused.png"],
    "mode status": ["mode", "status"],
    "mode on": ["mode", "on"],
    "mode off": ["mode", "off"],
}
DOCUMENTED_EXIT_CODES = {
    ExitCode.OK: 0,
    ExitCode.INTERNAL: 1,
    ExitCode.USAGE: 2,
    ExitCode.CONFIGURATION: 3,
    ExitCode.REFUSED: 4,
    ExitCode.UNSUPPORTED: 5,
    ExitCode.BACKEND_UNAVAILABLE: 6,
    ExitCode.BACKEND_ERROR: 7,
    ExitCode.ARTIFACT_INTEGRITY: 8,
    ExitCode.LOCAL_IO: 9,
}


def backend_failing_with(failure):
    backend = FakeBackend()
    for operation in ("capabilities", "job_status"):
        backend.failures[operation] = failure
    return backend


class OutputContractTest(unittest.TestCase):
    def test_a_success_document_has_the_envelope_and_a_zero_exit(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(
            set(run.document), {"schema_version", "ok", "command", "backend", "result"}
        )
        self.assertEqual(
            {key: run.document[key] for key in ("schema_version", "ok", "command", "backend")},
            {"schema_version": SCHEMA_VERSION, "ok": True, "command": "capabilities", "backend": "fake"},
        )
        self.assertEqual(run.stderr_text, "")

    def test_a_failure_document_has_a_code_a_message_and_details_when_there_are_any(self):
        run = run_cli(
            ["job", "status", "--job-id", "x"],
            backend=backend_failing_with(ForgeError(ErrorCode.JOB_NOT_FOUND, "no such job", {"job_id": "x"})),
        )
        self.assertEqual(set(run.document), {"schema_version", "ok", "command", "error"})
        self.assertEqual({key: run.document[key] for key in ("ok", "command")}, {"ok": False, "command": "job status"})
        self.assertEqual(run.error, {"code": "job_not_found", "message": "no such job", "details": {"job_id": "x"}})

    def test_a_failure_without_details_omits_the_details_key(self):
        run = run_cli(
            ["job", "status", "--job-id", "x"],
            backend=backend_failing_with(ForgeError(ErrorCode.JOB_NOT_FOUND, "no such job")),
        )
        self.assertEqual(set(run.error), {"code", "message"})

    def test_an_unexpected_exception_is_an_internal_error_with_the_traceback_on_stderr(self):
        run = run_cli(["capabilities"], backend=backend_failing_with(RuntimeError("boom")))
        self.assertEqual(run.exit_code, ExitCode.INTERNAL)
        self.assertEqual(run.error["code"], "internal_error")
        self.assertNotIn("boom", run.stdout_text)
        self.assertIn("RuntimeError: boom", run.stderr_text)


class ExitCodeTableTest(unittest.TestCase):
    def test_the_documented_numbers_are_pinned(self):
        self.assertEqual({code: int(code) for code in ExitCode}, DOCUMENTED_EXIT_CODES)

    def test_every_error_code_maps_to_a_non_zero_exit_code(self):
        self.assertEqual(set(EXIT_CODE_BY_ERROR_CODE), set(ErrorCode))
        self.assertNotIn(ExitCode.OK, EXIT_CODE_BY_ERROR_CODE.values())

    def test_every_non_zero_exit_code_is_used_by_at_least_one_error_code(self):
        self.assertEqual(set(EXIT_CODE_BY_ERROR_CODE.values()), set(ExitCode) - {ExitCode.OK})

    def test_the_process_exits_with_the_code_of_each_error_code(self):
        for error_code in ErrorCode:
            with self.subTest(error_code=error_code.value):
                backend = FakeBackend()
                backend.failures["job_status"] = ForgeError(error_code, "scripted")
                run = run_cli(["job", "status", "--job-id", FAKE_JOB_ID], backend=backend)
                self.assertEqual(run.error["code"], error_code.value)
                self.assertEqual(run.exit_code, int(EXIT_CODE_BY_ERROR_CODE[error_code]))


class CapabilitiesCommandTest(unittest.TestCase):
    def test_lists_models_with_their_licence_summary(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        self.assertEqual(
            set(run.result), {"backend_version", "mode_supported", "max_artifact_bytes", "models"}
        )
        self.assertEqual(run.result["max_artifact_bytes"], FAKE_MAX_ARTIFACT_BYTES)
        models = {model["name"]: model for model in run.result["models"]}
        self.assertEqual(
            models["flux2-dev"],
            {
                "name": "flux2-dev",
                "family": "flux2",
                "quants": ["fp8", "nvfp4"],
                "default_quant": "nvfp4",
                "modality": "image",
                "weights_commercial_use": False,
                "licence_verified": True,
            },
        )
        self.assertTrue(models["z-image-turbo"]["weights_commercial_use"])


class ImageCommandTest(unittest.TestCase):
    def test_a_job_that_the_backend_stores_for_later_shows_its_phase_and_pair_and_another_shows_neither(self):
        stored = FakeBackend()
        stored.stored_for_later = True
        arguments = IMAGE_ARGUMENTS + ["--model", "z-image-turbo", "--quant", "bf16"]
        result = run_cli(arguments, backend=stored).result
        self.assertEqual((result["phase"], result["pair"]), ("queued", "z-image-turbo/bf16"))
        immediate = run_cli(arguments, backend=FakeBackend()).result
        self.assertNotIn("phase", immediate)
        self.assertNotIn("pair", immediate)

    def test_submits_one_request_and_returns_the_job_the_model_and_the_licence(self):
        backend = FakeBackend()
        run = run_cli(
            IMAGE_ARGUMENTS + ["--model", "z-image-turbo", "--quant", "bf16", "--width", "512"], backend=backend
        )
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(
            {key: run.result[key] for key in ("job_id", "state", "model", "quant", "seed")},
            {"job_id": FAKE_JOB_ID, "state": "accepted", "model": "z-image-turbo", "quant": "bf16", "seed": 7},
        )
        self.assertEqual(
            set(run.result["licence"]),
            {
                "weights_licence", "source", "weights_commercial_use", "outputs_commercial_use",
                "outputs_note", "verified", "verified_on", "non_commercial_opt_in",
            },
        )
        (submitted,) = backend.submitted_requests
        self.assertEqual(
            {name: getattr(submitted, name) for name in ("model", "quant", "prompt", "seed", "width", "height")},
            {
                "model": "z-image-turbo",
                "quant": "bf16",
                "prompt": "a brass astrolabe",
                "seed": 7,
                "width": 512,
                "height": None,
            },
        )

    def test_the_model_and_quant_default_to_the_configuration(self):
        backend = FakeBackend()
        run = run_cli(IMAGE_ARGUMENTS, backend=backend, config={"FORGE_MODEL": "z-image-turbo", "FORGE_QUANT": "fp8"})
        self.assertEqual(
            {key: run.result[key] for key in ("model", "quant")}, {"model": "z-image-turbo", "quant": "fp8"}
        )

    def test_the_profile_default_quant_is_used_when_none_is_given(self):
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "z-image-turbo"], backend=FakeBackend())
        self.assertEqual(run.result["quant"], "nvfp4")

    def test_a_non_commercial_model_is_refused_without_the_opt_in_and_never_submitted(self):
        backend = FakeBackend()
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "flux2-dev"], backend=backend)
        run.assert_failure(self, exit_code=ExitCode.REFUSED, code="non_commercial_opt_in_required")
        self.assertEqual(run.error["details"]["model"], "flux2-dev")
        self.assertFalse(run.error["details"]["licence"]["weights_commercial_use"])
        self.assertEqual(backend.submitted_requests, [])

    def test_the_default_model_is_refused_too_when_the_configuration_names_a_non_commercial_one(self):
        run = run_cli(IMAGE_ARGUMENTS, backend=FakeBackend(), config={"FORGE_MODEL": "flux2-dev"})
        self.assertEqual(run.error["code"], "non_commercial_opt_in_required")

    def test_the_opt_in_runs_a_non_commercial_model_and_the_result_records_it(self):
        backend = FakeBackend()
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "flux2-dev", "--allow-non-commercial"], backend=backend)
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(run.result["licence"]["non_commercial_opt_in"], True)
        self.assertEqual(run.result["licence"]["weights_commercial_use"], False)
        self.assertEqual(len(backend.submitted_requests), 1)

    def test_a_commercial_safe_request_is_refused_for_a_non_commercial_model_even_with_the_opt_in(self):
        backend = FakeBackend()
        run = run_cli(
            IMAGE_ARGUMENTS + ["--model", "flux2-dev", "--commercial-safe", "--allow-non-commercial"],
            backend=backend,
        )
        run.assert_failure(self, exit_code=ExitCode.REFUSED, code="commercial_use_refused")
        self.assertEqual(backend.submitted_requests, [])

    def test_a_commercial_safe_request_runs_a_commercially_licensed_model(self):
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "z-image-turbo", "--commercial-safe"], backend=FakeBackend())
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(run.result["licence"]["non_commercial_opt_in"], False)

    def test_a_model_with_unstated_terms_is_refused_for_commercial_safe_output(self):
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "krea-2", "--commercial-safe"], backend=FakeBackend())
        self.assertEqual(run.error["code"], "commercial_use_refused")

    def test_a_model_without_a_licence_record_is_refused(self):
        with mock.patch("forge.licences.load_licence_records", return_value={}):
            run = run_cli(IMAGE_ARGUMENTS + ["--model", "z-image-turbo"], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.REFUSED, code="licence_unrecorded")

    def test_unknown_model_and_quant_and_wrong_modality_are_usage_errors(self):
        cases = {
            "unknown_model": ["--model", "no-such-model"],
            "unknown_quant": ["--model", "z-image-turbo", "--quant", "int3"],
            "model_not_image": ["--model", "ace-step-1.5"],
        }
        for expected_code, extra_arguments in cases.items():
            with self.subTest(expected_code):
                run = run_cli(IMAGE_ARGUMENTS + extra_arguments, backend=FakeBackend())
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=expected_code)

    def test_bad_values_are_usage_errors(self):
        bad_values_by_option = {
            "--seed": ["-1", "seven", str(2**64)],
            "--prompt": ["  "],
            "--width": ["0", "wide"],
            "--height": ["-3"],
            "--steps": ["x", "0"],
            "--guidance": ["nan", "inf", "0", "-1"],
        }
        base_arguments = ["image", "--prompt", "p", "--seed", "1", "--model", "z-image-turbo"]
        for option, bad_values in bad_values_by_option.items():
            for bad_value in bad_values:
                with self.subTest(option=option, value=bad_value):
                    backend = FakeBackend()
                    run = run_cli(base_arguments + [option, bad_value], backend=backend)
                    run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")
                    self.assertEqual(backend.submitted_requests, [])

    def test_missing_required_arguments_are_a_usage_error_with_the_usage_text(self):
        run = run_cli(["image", "--prompt", "only a prompt"], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")
        self.assertIn("--seed", run.error["message"])
        self.assertIn("usage: forge image", run.error["details"]["help"])
        self.assertIn("--allow-non-commercial", run.error["details"]["help"])

    def test_reference_images_need_a_reference_capable_model_and_a_real_image_file(self):
        with tempfile.TemporaryDirectory() as directory:
            reference = Path(directory) / "subject.png"
            reference.write_bytes(b"png")
            text_file = Path(directory) / "notes.txt"
            text_file.write_text("not an image")
            cases = [
                ("reference_unsupported", "z-image-turbo", str(reference)),
                ("reference_unreadable", "flux2-dev", str(Path(directory) / "missing.png")),
                ("reference_unreadable", "flux2-dev", str(text_file)),
            ]
            for expected_code, model, reference_argument in cases:
                with self.subTest(expected_code, model=model):
                    backend = FakeBackend()
                    run = run_cli(
                        IMAGE_ARGUMENTS + ["--model", model, "--allow-non-commercial", "--ref", reference_argument],
                        backend=backend,
                    )
                    run.assert_failure(self, exit_code=ExitCode.USAGE, code=expected_code)
                    self.assertEqual(backend.submitted_requests, [])

            backend = FakeBackend()
            run = run_cli(
                IMAGE_ARGUMENTS + ["--model", "flux2-dev", "--allow-non-commercial", "--ref", str(reference)],
                backend=backend,
            )
            self.assertEqual(run.exit_code, 0)
            self.assertEqual(backend.submitted_requests[0].reference_images, (reference,))


class JobStatusCommandTest(unittest.TestCase):
    def test_reports_state_terminal_flag_and_artifacts(self):
        run = run_cli(["job", "status", "--job-id", FAKE_JOB_ID], backend=FakeBackend())
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(run.document["command"], "job status")
        self.assertEqual(
            run.result,
            {
                "job_id": FAKE_JOB_ID,
                "state": "succeeded",
                "terminal": True,
                "artifacts": [
                    {"artifact_id": FAKE_ARTIFACT_ID, "filename": "image_00001_.png", "media_type": "image/png"}
                ],
                "failure_summary": None,
            },
        )

    def test_requires_a_job_id(self):
        run = run_cli(["job", "status"], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")


class ArtifactGetCommandTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.destination = Path(directory.name) / "image.png"
        self.backend = FakeBackend()

    def get(self, *extra_arguments):
        arguments = ARTIFACT_ARGUMENTS + ["--destination", str(self.destination)] + list(extra_arguments)
        return run_cli(arguments, backend=self.backend)

    def test_writes_the_artifact_and_reports_where_how_big_and_its_digest(self):
        run = self.get()
        self.assertEqual(run.exit_code, 0)
        self.assertEqual(self.destination.read_bytes(), self.backend.artifact_content)
        self.assertEqual(
            run.result,
            {
                "destination": str(self.destination),
                "size_bytes": len(self.backend.artifact_content),
                "sha256": hashlib.sha256(self.backend.artifact_content).hexdigest(),
                "media_type": "image/png",
                "digest_verified": False,
            },
        )

    def test_a_matching_expected_digest_is_reported_as_verified(self):
        digest = hashlib.sha256(self.backend.artifact_content).hexdigest()
        self.assertTrue(self.get("--expected-sha256", digest.upper()).result["digest_verified"])

    def test_a_wrong_digest_is_an_integrity_error_and_writes_nothing(self):
        run = self.get("--expected-sha256", "0" * 64)
        run.assert_failure(self, exit_code=ExitCode.ARTIFACT_INTEGRITY, code="digest_mismatch")
        self.assertFalse(self.destination.exists())

    def test_a_malformed_digest_is_a_usage_error(self):
        run = self.get("--expected-sha256", "abc")
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")

    def test_an_artifact_over_the_bound_is_an_integrity_error(self):
        self.backend.artifact_content = b"x" * (FAKE_MAX_ARTIFACT_BYTES + 1)
        run = self.get()
        run.assert_failure(self, exit_code=ExitCode.ARTIFACT_INTEGRITY, code="artifact_too_large")
        self.assertFalse(self.destination.exists())

    def test_an_existing_destination_is_a_local_io_error_until_overwrite_is_given(self):
        self.destination.write_bytes(b"previous")
        run = self.get()
        run.assert_failure(self, exit_code=ExitCode.LOCAL_IO, code="destination_exists")
        self.assertEqual(self.destination.read_bytes(), b"previous")
        self.assertEqual(self.get("--overwrite").exit_code, 0)

    def test_requires_job_artifact_and_destination(self):
        run = run_cli(["artifact", "get", "--job-id", FAKE_JOB_ID], backend=self.backend)
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")


class ModeCommandTest(unittest.TestCase):
    def test_every_mode_command_reports_unsupported_on_a_backend_without_a_mode(self):
        for command_name in ("mode status", "mode on", "mode off"):
            with self.subTest(command_name):
                run = run_cli(COMMAND_LINES[command_name], backend=FakeBackend(mode_supported=False))
                run.assert_failure(self, exit_code=ExitCode.UNSUPPORTED, code="unsupported")
                self.assertEqual(run.error["details"], {"operation": command_name, "backend": "fake"})
                self.assertEqual(run.document["command"], command_name)

    def test_mode_commands_pass_through_the_result_of_a_backend_that_has_a_mode(self):
        backend = FakeBackend(mode_supported=True)
        status = run_cli(["mode", "status"], backend=backend)
        switched_on = run_cli(["mode", "on"], backend=backend)
        switched_off = run_cli(["mode", "off"], backend=backend)
        self.assertEqual(status.result, {"outcome": "reported", "view": {"state": "on"}})
        self.assertEqual(switched_on.result, {"outcome": "accepted", "view": {"desired": "on"}})
        self.assertEqual(switched_off.result, {"outcome": "accepted", "view": {"desired": "off"}})
        self.assertEqual({run.exit_code for run in (status, switched_on, switched_off)}, {0})


class ArgumentSurfaceTest(unittest.TestCase):
    FORBIDDEN_ARGUMENTS = [
        ["--backend", "other"],
        ["--backend=other"],
        ["--url", "http://127.0.0.1:1"],
        ["--comfy-url", "http://127.0.0.1:1"],
        ["--host", "127.0.0.1"],
        ["--endpoint", "http://127.0.0.1:1"],
        ["--back", "other"],
    ]

    def test_no_command_accepts_an_argument_that_selects_a_backend_or_a_url(self):
        for command_name, command_line in COMMAND_LINES.items():
            for forbidden in self.FORBIDDEN_ARGUMENTS:
                with self.subTest(command=command_name, argument=forbidden[0]):
                    backend = FakeBackend()
                    run = run_cli(command_line + forbidden, backend=backend)
                    run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")
                    self.assertEqual(backend.submitted_requests, [])

    def test_a_command_is_required(self):
        run = run_cli([], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")
        self.assertIsNone(run.document["command"])

    def test_help_flags_are_not_special_and_print_no_text_on_stdout(self):
        run = run_cli(["--help"], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code="invalid_argument")


class BackendSelectionTest(unittest.TestCase):
    def test_the_configuration_chooses_the_backend(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        self.assertEqual(run.document["backend"], "fake")

    def test_the_plain_comfyui_backend_is_the_default(self):
        backend = configuration.select_backend({"FORGE_COMFY_URL": "http://127.0.0.1:1"})
        self.assertIsInstance(backend, ComfyUiBackend)

    def test_an_unknown_backend_in_the_configuration_is_a_configuration_error(self):
        run = run_cli(["capabilities"], config={"FORGE_BACKEND": "nonexistent"})
        run.assert_failure(self, exit_code=ExitCode.CONFIGURATION, code="unknown_backend")
        self.assertEqual(run.error["details"], {"available": ["comfyui"]})

    def test_an_invalid_comfyui_url_in_the_configuration_is_a_configuration_error(self):
        run = run_cli(["capabilities"], config={"FORGE_COMFY_URL": "file:///etc/passwd"})
        run.assert_failure(self, exit_code=ExitCode.CONFIGURATION, code="invalid_configuration")

    def test_an_unreachable_comfyui_is_a_backend_unavailable_error(self):
        run = run_cli(["capabilities"], config={"FORGE_COMFY_URL": "http://127.0.0.1:1"})
        run.assert_failure(self, exit_code=ExitCode.BACKEND_UNAVAILABLE, code="backend_unreachable")


class BackendPluginTest(unittest.TestCase):
    module_name = "forge_example_backend_plugin"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(sys.modules.pop, self.module_name, None)
        self.parent = Path(directory.name).resolve()
        self.path = self.parent / "plugins"
        self.path.mkdir(mode=0o700)
        self.module_file = self.path / f"{self.module_name}.py"

        # The system temp directory may be world-writable; keep real metadata inside the fixture.
        trusted = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        self.stat_overrides = dict.fromkeys(self.parent.parents, trusted)
        real_stat = Path.stat

        def fixture_stat(path, **kwargs):
            if path in self.stat_overrides:
                return self.stat_overrides[path]
            return real_stat(path, **kwargs)

        patch = mock.patch.object(Path, "stat", fixture_stat)
        patch.start()
        self.addCleanup(patch.stop)
        self.config = {
            "FORGE_BACKEND": "fake",
            "FORGE_BACKEND_PLUGIN": f"{self.module_name}:build",
            "FORGE_BACKEND_PLUGIN_PATH": str(self.path),
        }

    def assert_plugin_error(self, message, **overrides):
        original_path = sys.path[:]
        run = run_cli(["capabilities"], config=self.config | overrides)
        run.assert_failure(self, exit_code=ExitCode.CONFIGURATION, code="invalid_configuration")
        self.assertIn(message, run.error["message"])
        self.assertEqual(run.stderr_text, "")
        self.assertEqual(sys.path, original_path)

    def test_a_dotted_classmethod_factory_receives_config_and_provides_capabilities(self):
        self.module_file.write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "from forge_test_support import FakeBackend\n"
            "BACKEND_NAME = 'fake'\n"
            "class _ExampleBackend(FakeBackend):\n"
            "    @classmethod\n"
            "    def from_config(cls, config):\n"
            "        assert str(Path(__file__).parent) not in sys.path\n"
            "        return cls(mode_supported=config['FORGE_EXAMPLE_MODE'] == 'on')\n",
            encoding="utf-8",
        )
        run = run_cli(["capabilities"], config=self.config | {
            "FORGE_BACKEND_PLUGIN": f"{self.module_name}:_ExampleBackend.from_config",
            "FORGE_EXAMPLE_MODE": "on",
        })
        self.assertEqual(run.exit_code, ExitCode.OK)
        self.assertEqual(run.document["backend"], "fake")
        self.assertTrue(run.result["mode_supported"])

    def test_a_plugin_on_the_normal_import_path_needs_no_path_or_name_export(self):
        self.module_file.write_text(
            "from forge_test_support import FakeBackend\n"
            "def build(config):\n"
            "    return FakeBackend()\n",
            encoding="utf-8",
        )
        with mock.patch.object(sys, "path", [str(self.path), *sys.path]):
            run = run_cli(["capabilities"], config=self.config | {"FORGE_BACKEND_PLUGIN_PATH": ""})
        self.assertEqual(run.exit_code, ExitCode.OK)
        self.assertEqual(run.document["backend"], "fake")

    def test_the_environment_can_set_or_override_all_backend_keys(self):
        for file_values in ({}, dict.fromkeys(self.config, "from-file")):
            with self.subTest(file_values=file_values), isolated_environment(file_values):
                with mock.patch.dict(os.environ, self.config):
                    loaded = configuration.load_configuration()
                self.assertEqual({key: loaded[key] for key in self.config}, self.config)

    def test_an_unimportable_module_is_a_configuration_error(self):
        self.assert_plugin_error("cannot import")

    def test_a_malformed_factory_reference_is_a_configuration_error(self):
        self.assert_plugin_error("module:attribute", FORGE_BACKEND_PLUGIN=f".{self.module_name}:build")

    def test_invalid_dotted_factory_references_are_configuration_errors(self):
        self.module_file.write_text("class Factory: pass\n", encoding="utf-8")
        for attribute, message in (
            ("Factory.missing.from_config", "callable"),
            ("Factory..from_config", "module:attribute"),
            ("Factory.__class__", "dunder"),
        ):
            with self.subTest(attribute=attribute):
                self.assert_plugin_error(message, FORGE_BACKEND_PLUGIN=f"{self.module_name}:{attribute}")

    def test_a_non_callable_factory_is_a_configuration_error(self):
        self.module_file.write_text("build = 1\n", encoding="utf-8")
        self.assert_plugin_error("callable")

    def test_a_wrong_declared_name_is_refused_before_calling_the_factory(self):
        self.module_file.write_text(
            "BACKEND_NAME = 'other'\n"
            "def build(config):\n"
            "    raise AssertionError('factory must not run')\n",
            encoding="utf-8",
        )
        self.assert_plugin_error("BACKEND_NAME")

    def test_a_built_in_name_is_refused_before_import(self):
        self.module_file.write_text("raise AssertionError('plugin must not import')\n", encoding="utf-8")
        self.assert_plugin_error("built-in", FORGE_BACKEND="comfyui")

    def test_an_unsafe_directory_is_refused_before_import(self):
        self.module_file.write_text("raise AssertionError('plugin must not import')\n", encoding="utf-8")
        for mode in (0o770, 0o707):
            with self.subTest(mode=oct(mode)):
                self.path.chmod(mode)
                self.assert_plugin_error("group- or world-writable")

    def test_a_writable_ancestor_is_refused_before_import(self):
        self.module_file.write_text("raise AssertionError('plugin must not import')\n", encoding="utf-8")
        for mode in (0o770, 0o1777):
            with self.subTest(mode=oct(mode)):
                self.parent.chmod(mode)
                self.assert_plugin_error("group- or world-writable")

    def test_a_writable_ancestor_of_a_symlink_is_refused(self):
        writable = self.parent / "writable"
        writable.mkdir()
        writable.chmod(0o1777)
        alias = writable / "alias"
        alias.symlink_to(self.path, target_is_directory=True)
        self.assert_plugin_error("group- or world-writable", FORGE_BACKEND_PLUGIN_PATH=str(alias))

    def test_an_ancestor_with_an_untrusted_owner_is_refused_before_import(self):
        self.module_file.write_text("raise AssertionError('plugin must not import')\n", encoding="utf-8")
        self.stat_overrides[self.parent] = SimpleNamespace(
            st_mode=self.parent.stat().st_mode, st_uid=os.geteuid() + 1,
        )
        self.assert_plugin_error("must be owned by root or the current user")

    def test_a_relative_directory_is_refused(self):
        self.assert_plugin_error("absolute", FORGE_BACKEND_PLUGIN_PATH="relative")


class PlainComfyUiEndToEndTest(unittest.TestCase):
    """The whole path with the real plain backend: configuration, registry, HTTP and file write."""

    def setUp(self):
        self.fake = FakeComfyUi()
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.config = {"FORGE_COMFY_URL": self.fake.base_url}

    def test_image_then_status_then_artifact_get(self):
        image = run_cli(IMAGE_ARGUMENTS + ["--model", "z-image-turbo"], config=self.config)
        self.assertEqual(image.exit_code, 0)
        self.assertEqual(image.document["backend"], "comfyui")
        self.assertEqual(image.result["state"], "accepted")
        job_id = image.result["job_id"]

        queued = run_cli(["job", "status", "--job-id", job_id], config=self.config)
        self.assertEqual(queued.result["state"], "accepted")
        self.assertFalse(queued.result["terminal"])

        content = b"rendered-image"
        job = self.fake.jobs[job_id]
        job.scenario = JobScenario.SUCCEEDED
        job.output_files = (FakeOutputFile("image_00001_.png", content, "forge/image"),)
        finished = run_cli(["job", "status", "--job-id", job_id], config=self.config)
        self.assertEqual(finished.result["state"], "succeeded")
        self.assertTrue(finished.result["terminal"])
        artifact_id = finished.result["artifacts"][0]["artifact_id"]

        destination = self.directory / "astrolabe.png"
        fetched = run_cli(
            ["artifact", "get", "--job-id", job_id, "--artifact-id", artifact_id, "--destination", str(destination),
             "--expected-sha256", hashlib.sha256(content).hexdigest()],
            config=self.config,
        )
        self.assertEqual(fetched.exit_code, 0)
        self.assertTrue(fetched.result["digest_verified"])
        self.assertEqual(destination.read_bytes(), content)

    def test_mode_commands_report_unsupported_on_the_plain_backend(self):
        for command_name in ("mode status", "mode on", "mode off"):
            run = run_cli(COMMAND_LINES[command_name], config=self.config)
            run.assert_failure(self, exit_code=ExitCode.UNSUPPORTED, code="unsupported", message=command_name)
        self.assertEqual(self.fake.request_log, [])

    def test_a_rejected_graph_exits_with_the_backend_error_code(self):
        self.fake.reject_next_submit = True
        run = run_cli(IMAGE_ARGUMENTS + ["--model", "z-image-turbo"], config=self.config)
        run.assert_failure(self, exit_code=ExitCode.BACKEND_ERROR, code="submit_rejected")

    def test_an_unknown_job_exits_with_the_backend_error_code(self):
        run = run_cli(["job", "status", "--job-id", "no-such-job"], config=self.config)
        run.assert_failure(self, exit_code=ExitCode.BACKEND_ERROR, code="job_not_found")


class ProcessEntryPointsTest(unittest.TestCase):
    """The module entry point and the launcher print one JSON object on stdout and exit with its code."""

    def run_process(self, command, config_path):
        environment = {"FORGE_CONFIG": str(config_path)}
        return subprocess.run(command, capture_output=True, text=True, env=environment, cwd=PLUGIN_ROOT, timeout=60)

    def test_module_and_launcher_agree_on_stdout_and_exit_code(self):
        with FakeComfyUi() as fake, tempfile.TemporaryDirectory() as directory:
            config_path = write_config_file(Path(directory), {"FORGE_COMFY_URL": fake.base_url})
            commands = (
                [sys.executable, "-m", "forge", "capabilities"],
                [sys.executable, str(PLUGIN_ROOT / "bin" / "forge"), "capabilities"],
            )
            for command in commands:
                with self.subTest(command=command[1:3]):
                    completed = self.run_process(command, config_path)
                    self.assertEqual(completed.returncode, 0, completed.stderr)
                    self.assertEqual(completed.stdout.count("\n"), 1)
                    self.assertTrue(json.loads(completed.stdout)["ok"])

    def test_a_failure_exits_non_zero_with_json_on_stdout_only(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = write_config_file(Path(directory), {"FORGE_BACKEND": "nonexistent"})
            completed = self.run_process([sys.executable, "-m", "forge", "capabilities"], config_path)
            self.assertEqual(completed.returncode, ExitCode.CONFIGURATION)
            self.assertEqual(json.loads(completed.stdout)["error"]["code"], "unknown_backend")
            self.assertEqual(completed.stderr, "")

    def test_the_launcher_is_executable(self):
        self.assertTrue(os.access(PLUGIN_ROOT / "bin" / "forge", os.X_OK))


if __name__ == "__main__":
    unittest.main()
