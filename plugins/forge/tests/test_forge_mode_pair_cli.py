"""`mode on` with a pair, the producer_busy retry, `job cancel` and the audio models in `capabilities`."""
import enum
import unittest
from unittest import mock

from forge_test_support import FAKE_JOB_ID, FakeBackend, run_cli

from forge import commands
from forge.backend import JobState, JobStatus, ModeOutcome, ModeResult, ModeSwitch
from forge.errors import ErrorCode, ExitCode, ForgeError

PAIR = "minimax-music-3/int8"


class ContractCode(str, enum.Enum):
    PRODUCER_BUSY = "producer_busy"
    PROFILE_CANDIDATE = "profile_candidate"


class ContractRefusal(ForgeError):
    """A refusal that carries a coordinator code, as the private connector's refusals do."""

    def __init__(self, contract_code, details=None):
        super().__init__(ErrorCode.SUBMIT_REJECTED, f"refused: {contract_code.value}", details)
        self.code = contract_code

    @property
    def exit_code(self):
        return ExitCode.BACKEND_UNAVAILABLE


def busy(retry_after_seconds=2):
    details = {} if retry_after_seconds is None else {"retry_after_seconds": retry_after_seconds}
    return ContractRefusal(ContractCode.PRODUCER_BUSY, details)


class ScriptedModeBackend(FakeBackend):
    """Answers each mode_set call with the next scripted outcome: an exception to raise or a result."""

    def __init__(self, *outcomes):
        super().__init__(mode_supported=True)
        self.outcomes = list(outcomes)

    def mode_set(self, switch, pair=None, allow_candidate=False):
        self.mode_set_calls.append((switch, pair, allow_candidate))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


ACCEPTED = ModeResult(ModeOutcome.ACCEPTED, {"state": "entering"})


class ModeOnPairTest(unittest.TestCase):
    def test_the_pair_and_the_candidate_flag_reach_the_backend(self):
        backend = FakeBackend(mode_supported=True)
        run = run_cli(["mode", "on", "--pair", PAIR, "--allow-candidate"], backend=backend)
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(backend.mode_set_calls, [(ModeSwitch.ON, PAIR, True)])
        self.assertEqual(run.document["command"], "mode on")

    def test_without_a_pair_the_backend_gets_none_and_no_candidate_permission(self):
        backend = FakeBackend(mode_supported=True)
        run_cli(["mode", "on"], backend=backend)
        self.assertEqual(backend.mode_set_calls, [(ModeSwitch.ON, None, False)])

    def test_a_pair_must_name_a_profile_and_a_quant(self):
        for bad_pair in ("minimax-music-3", "/int8", "minimax-music-3/", "a/b/c"):
            with self.subTest(bad_pair):
                backend = FakeBackend(mode_supported=True)
                run = run_cli(["mode", "on", "--pair", bad_pair], backend=backend)
                run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)
                self.assertEqual(backend.mode_set_calls, [])

    def test_mode_off_takes_no_pair(self):
        run = run_cli(["mode", "off", "--pair", PAIR], backend=FakeBackend(mode_supported=True))
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)

    def test_a_backend_without_a_mode_still_reports_unsupported(self):
        run = run_cli(["mode", "on", "--pair", PAIR], backend=FakeBackend(mode_supported=False))
        run.assert_failure(self, exit_code=ExitCode.UNSUPPORTED, code=ErrorCode.UNSUPPORTED.value)


class ProducerBusyRetryTest(unittest.TestCase):
    def run_with_sleeps(self, backend, *arguments):
        with mock.patch.object(commands.time, "sleep") as sleep:
            run = run_cli(["mode", "on", *arguments], backend=backend)
        return run, [call.args[0] for call in sleep.call_args_list]

    def test_without_a_wait_budget_a_busy_refusal_is_reported_at_once(self):
        backend = ScriptedModeBackend(busy())
        run, sleeps = self.run_with_sleeps(backend)
        run.assert_failure(self, exit_code=ExitCode.BACKEND_UNAVAILABLE, code="producer_busy")
        self.assertEqual((len(backend.mode_set_calls), sleeps), (1, []))

    def test_a_busy_refusal_is_retried_after_the_coordinators_own_pause(self):
        backend = ScriptedModeBackend(busy(2), busy(3), ACCEPTED)
        run, sleeps = self.run_with_sleeps(backend, "--pair", PAIR, "--wait-seconds", "60")
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(sleeps, [2, 3])
        self.assertEqual(backend.mode_set_calls, [(ModeSwitch.ON, PAIR, False)] * 3)

    def test_the_last_refusal_is_reported_when_the_budget_cannot_cover_another_pause(self):
        backend = ScriptedModeBackend(busy(2), busy(30), ACCEPTED)
        run, sleeps = self.run_with_sleeps(backend, "--wait-seconds", "10")
        run.assert_failure(self, exit_code=ExitCode.BACKEND_UNAVAILABLE, code="producer_busy")
        self.assertEqual((len(backend.mode_set_calls), sleeps), (2, [2]))
        self.assertEqual(run.error["details"]["retry_after_seconds"], 30)

    def test_a_busy_refusal_without_a_pause_is_not_retried(self):
        backend = ScriptedModeBackend(busy(None), ACCEPTED)
        run, sleeps = self.run_with_sleeps(backend, "--wait-seconds", "60")
        run.assert_failure(self, exit_code=ExitCode.BACKEND_UNAVAILABLE, code="producer_busy")
        self.assertEqual((len(backend.mode_set_calls), sleeps), (1, []))

    def test_another_refusal_is_never_retried(self):
        backend = ScriptedModeBackend(ContractRefusal(ContractCode.PROFILE_CANDIDATE, {"retry_after_seconds": 2}))
        run, sleeps = self.run_with_sleeps(backend, "--wait-seconds", "60")
        run.assert_failure(self, exit_code=ExitCode.BACKEND_UNAVAILABLE, code="profile_candidate")
        self.assertEqual((len(backend.mode_set_calls), sleeps), (1, []))

    def test_a_negative_wait_is_a_usage_error(self):
        run = run_cli(["mode", "on", "--wait-seconds", "-1"], backend=ScriptedModeBackend(ACCEPTED))
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)


class CancellableBackend(FakeBackend):
    def __init__(self):
        super().__init__()
        self.cancelled = []

    def cancel(self, job_id):
        self.cancelled.append(job_id)
        return JobStatus(job_id, JobState.FAILED, (), "cancelled")


class JobCancelTest(unittest.TestCase):
    def test_cancel_reads_back_the_job_the_backend_reports(self):
        backend = CancellableBackend()
        run = run_cli(["job", "cancel", "--job-id", FAKE_JOB_ID], backend=backend)
        self.assertEqual(run.exit_code, 0, run.document)
        self.assertEqual(run.document["command"], "job cancel")
        self.assertEqual(backend.cancelled, [FAKE_JOB_ID])
        self.assertEqual(
            run.result,
            {"job_id": FAKE_JOB_ID, "state": "failed", "terminal": True, "artifacts": [], "failure_summary": "cancelled"},
        )

    def test_a_backend_that_cannot_cancel_reports_unsupported(self):
        run = run_cli(["job", "cancel", "--job-id", FAKE_JOB_ID], backend=FakeBackend())
        run.assert_failure(self, exit_code=ExitCode.UNSUPPORTED, code=ErrorCode.UNSUPPORTED.value)

    def test_the_job_id_is_required(self):
        run = run_cli(["job", "cancel"], backend=CancellableBackend())
        run.assert_failure(self, exit_code=ExitCode.USAGE, code=ErrorCode.INVALID_ARGUMENT.value)

    def test_job_status_still_works(self):
        run = run_cli(["job", "status", "--job-id", FAKE_JOB_ID], backend=FakeBackend())
        self.assertEqual(run.result["job_id"], FAKE_JOB_ID)


class CapabilitiesAudioTest(unittest.TestCase):
    def test_audio_models_are_listed_with_their_modality(self):
        run = run_cli(["capabilities"], backend=FakeBackend())
        listed = {model["name"]: model for model in run.result["models"]}
        self.assertEqual(listed["z-image-turbo"]["modality"], "image")
        for name in ("ace-step-1.5", "stable-audio-3-small-sfx", "minimax-music-3"):
            self.assertEqual(listed[name]["modality"], "audio", name)
        self.assertEqual(listed["ace-step-1.5"]["default_quant"], "turbo-aio")
        self.assertTrue(listed["ace-step-1.5"]["weights_commercial_use"])
        self.assertNotIn("wan2.2-ti2v-5b", listed)


if __name__ == "__main__":
    unittest.main()
