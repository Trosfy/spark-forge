"""A loopback HTTP server that speaks the subset of ComfyUI's API that forge uses."""
from __future__ import annotations

import enum
import json
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

LOOPBACK_HOST = "127.0.0.1"
FAKE_COMFYUI_VERSION = "0.0.0-test"
OUTPUT_NODE_ID = "13"
SERVER_POLL_INTERVAL_SECONDS = 0.01


class JobScenario(enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class FakeOutputFile:
    filename: str
    content: bytes
    subfolder: str = ""


@dataclass
class FakeJob:
    job_id: str
    scenario: JobScenario
    output_files: tuple[FakeOutputFile, ...] = ()
    error_message: str = ""
    history_status_name: str | None = None  # overrides the status name derived from the scenario


@dataclass(frozen=True)
class UploadedFile:
    filename: str
    content_type: str
    content: bytes


@dataclass
class FakeComfyUi:
    submitted_graphs: list = field(default_factory=list)
    uploaded_files: list = field(default_factory=list)
    request_log: list = field(default_factory=list)
    jobs: dict = field(default_factory=dict)
    next_job_scenario: JobScenario = JobScenario.QUEUED
    reject_next_submit: bool = False
    upload_renames: dict = field(default_factory=dict)
    view_truncate_after_bytes: int | None = None
    view_omit_content_length: bool = False
    view_chunked_and_cut_short: bool = False
    redirect_system_stats_to: str | None = None
    _server: ThreadingHTTPServer | None = None

    @property
    def base_url(self) -> str:
        return f"http://{LOOPBACK_HOST}:{self._server.server_address[1]}"

    def __enter__(self) -> FakeComfyUi:
        self._server = ThreadingHTTPServer((LOOPBACK_HOST, 0), _Handler)
        self._server.daemon_threads = True
        self._server.fake = self
        threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": SERVER_POLL_INTERVAL_SECONDS}, daemon=True
        ).start()
        return self

    def __exit__(self, *exception_details) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add_job(self, scenario: JobScenario, **job_fields) -> FakeJob:
        job = FakeJob(job_id=f"job-{len(self.jobs) + 1}", scenario=scenario, **job_fields)
        self.jobs[job.job_id] = job
        return job

    def find_output(self, subfolder: str, filename: str) -> FakeOutputFile | None:
        for job in self.jobs.values():
            for output_file in job.output_files:
                if output_file.subfolder == subfolder and output_file.filename == filename:
                    return output_file
        return None

    def history_entry(self, job: FakeJob) -> dict | None:
        if job.scenario not in (JobScenario.SUCCEEDED, JobScenario.FAILED):
            return None
        succeeded = job.scenario is JobScenario.SUCCEEDED
        messages = [["execution_start", {"prompt_id": job.job_id}]]
        if not succeeded:
            messages.append(["execution_error", {"exception_message": job.error_message}])
        return {
            "status": {
                "status_str": job.history_status_name or ("success" if succeeded else "error"),
                "completed": succeeded,
                "messages": messages,
            },
            "outputs": {
                OUTPUT_NODE_ID: {
                    "images": [
                        {"filename": item.filename, "subfolder": item.subfolder, "type": "output"}
                        for item in job.output_files
                    ]
                }
            },
        }

    def queue_snapshot(self) -> dict:
        def entries(scenario):
            return [
                [number, job.job_id, {}]
                for number, job in enumerate(self.jobs.values())
                if job.scenario is scenario
            ]

        return {
            "queue_running": entries(JobScenario.RUNNING),
            "queue_pending": entries(JobScenario.QUEUED),
        }


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, message_format, *arguments):
        pass

    def do_GET(self):
        fake = self.server.fake
        fake.request_log.append(f"GET {self.path}")
        route = urlsplit(self.path)
        if route.path == "/system_stats":
            if fake.redirect_system_stats_to:
                self.send_response(302)
                self.send_header("Location", fake.redirect_system_stats_to)
                self.end_headers()
                return
            self._send_json({"system": {"comfyui_version": FAKE_COMFYUI_VERSION}})
        elif route.path == "/queue":
            self._send_json(fake.queue_snapshot())
        elif route.path.startswith("/history/"):
            job = fake.jobs.get(unquote(route.path[len("/history/"):]))
            entry = fake.history_entry(job) if job else None
            self._send_json({job.job_id: entry} if entry else {})
        elif route.path == "/view":
            self._send_view(parse_qs(route.query, keep_blank_values=True))
        else:
            self.send_error(404)

    def do_POST(self):
        fake = self.server.fake
        fake.request_log.append(f"POST {self.path}")
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/prompt":
            if fake.reject_next_submit:
                fake.reject_next_submit = False
                self._send_json({"error": {"type": "prompt_outputs_failed_validation"}, "node_errors": {}}, status=400)
                return
            fake.submitted_graphs.append(json.loads(body)["prompt"])
            job = fake.add_job(fake.next_job_scenario)
            self._send_json({"prompt_id": job.job_id, "number": len(fake.jobs), "node_errors": {}})
        elif self.path == "/upload/image":
            uploaded = _parse_upload(self.headers["Content-Type"], body)
            fake.uploaded_files.append(uploaded)
            stored_name = fake.upload_renames.get(uploaded.filename, uploaded.filename)
            self._send_json({"name": stored_name, "subfolder": "", "type": "input"})
        else:
            self.send_error(404)

    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_view(self, query):
        fake = self.server.fake
        output_file = fake.find_output(query["subfolder"][0], query["filename"][0])
        if output_file is None or query["type"][0] != "output":
            self.send_error(404)
            return
        content = output_file.content
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        if fake.view_chunked_and_cut_short:
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(f"{len(content):x}\r\n".encode("ascii") + content[: len(content) // 2])
            return
        if not fake.view_omit_content_length:
            self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        limit = fake.view_truncate_after_bytes
        self.wfile.write(content if limit is None else content[:limit])


def _parse_upload(content_type: str, body: bytes) -> UploadedFile:
    boundary = re.search(r"boundary=(\S+)", content_type).group(1).encode("ascii")
    part = body.split(b"--" + boundary)[1]
    head, _, content = part.partition(b"\r\n\r\n")
    filename = re.search(rb'filename="([^"]*)"', head).group(1).decode("utf-8")
    part_content_type = re.search(rb"Content-Type: (\S+)", head).group(1).decode("ascii")
    return UploadedFile(filename=filename, content_type=part_content_type, content=content.removesuffix(b"\r\n"))
