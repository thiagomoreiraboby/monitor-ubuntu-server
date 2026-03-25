import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = CURRENT_DIR.parent
STATIC_DIR = CURRENT_DIR / "static"
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from monitoring_core import build_summary, collect_all  # noqa: E402


def env(name, default=""):
    return os.environ.get(name, default).strip()


def load_dotenv():
    env_path = PROJECT_DIR / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        os.environ[key] = value.strip()


def resolve_default_host_root():
    if Path("/hostfs").exists():
        return "/hostfs"
    return "/"


def resolve_default_host_proc(host_root):
    if Path("/hostproc").exists():
        return "/hostproc"
    hostfs_proc = Path(host_root) / "proc"
    if host_root != "/" and hostfs_proc.exists():
        return str(hostfs_proc)
    return "/proc"


load_dotenv()


class AppConfig:
    mode = env("MONITOR_MODE", "local").lower()
    target_name = env("MONITOR_TARGET_NAME", "Ubuntu Host")
    host_root = env("HOST_ROOT", resolve_default_host_root())
    host_proc = env("HOST_PROC", resolve_default_host_proc(host_root))
    port = int(env("PORT", "8080"))
    refresh_seconds = int(env("REFRESH_SECONDS", "5"))
    ssh_host = env("SSH_HOST")
    ssh_port = env("SSH_PORT", "22")
    ssh_user = env("SSH_USER")
    ssh_key_path = env("SSH_KEY_PATH")
    ssh_extra_args = env("SSH_EXTRA_ARGS")


def build_local_payload():
    snapshot = collect_all(AppConfig.host_proc, AppConfig.host_root)
    return {
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "mode": "local",
        "target": AppConfig.target_name,
        "summary": build_summary(snapshot),
        "snapshot": snapshot,
    }


def build_ssh_command():
    if not AppConfig.ssh_host or not AppConfig.ssh_user:
        raise RuntimeError("SSH_HOST e SSH_USER sao obrigatorios no modo ssh.")

    command = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=no",
        "-p",
        AppConfig.ssh_port,
    ]
    if AppConfig.ssh_key_path:
        command.extend(["-i", AppConfig.ssh_key_path])
    if AppConfig.ssh_extra_args:
        command.extend(AppConfig.ssh_extra_args.split())
    command.extend([f"{AppConfig.ssh_user}@{AppConfig.ssh_host}", "python3", "-"])
    return command


def build_remote_script():
    core_source = (CURRENT_DIR / "monitoring_core.py").read_text(encoding="utf-8").lstrip("\ufeff")
    remote_main = '''
from datetime import datetime, timezone
import json
import os

snapshot = collect_all("/proc", "/")
payload = {
    "collected_at": datetime.now(timezone.utc).isoformat(),
    "mode": "ssh",
    "target": os.environ.get("MONITOR_TARGET_NAME", "SSH Target"),
    "summary": build_summary(snapshot),
    "snapshot": snapshot,
}
print(json.dumps(payload, ensure_ascii=True))
'''
    return core_source + "\n\n" + remote_main


def build_ssh_payload():
    completed = subprocess.run(
        build_ssh_command(),
        input=build_remote_script(),
        text=True,
        encoding="utf-8",
        capture_output=True,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "Falha ao executar probe remoto.")

    payload = json.loads(completed.stdout)
    payload["target"] = AppConfig.target_name or payload.get("target")
    return payload


def collect_payload():
    if AppConfig.mode == "ssh":
        return build_ssh_payload()
    return build_local_payload()


class MonitorHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format_string, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/config":
            return self.write_json(
                {
                    "mode": AppConfig.mode,
                    "target": AppConfig.target_name,
                    "refresh_seconds": AppConfig.refresh_seconds,
                }
            )

        if parsed.path == "/api/metrics":
            try:
                return self.write_json(collect_payload())
            except Exception as exc:
                return self.write_json(
                    {"error": str(exc), "mode": AppConfig.mode, "target": AppConfig.target_name},
                    status=HTTPStatus.BAD_GATEWAY,
                )

        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def write_json(self, payload, status=HTTPStatus.OK):
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)


def main():
    server = ThreadingHTTPServer(("0.0.0.0", AppConfig.port), MonitorHandler)
    print(f"Listening on http://0.0.0.0:{AppConfig.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()





