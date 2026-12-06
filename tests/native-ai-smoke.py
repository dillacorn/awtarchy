#!/usr/bin/env python3
"""Disposable native Arch smoke: real binaries, loopback-only API, no model downloads."""
import http.server
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

assert os.geteuid() != 0
CLI = Path(__file__).resolve().parents[1] / "local/bin/awtarchy"
MODEL = "awtarchy-smoke:latest"
DETAILS = dict(format="gguf", family="qwen2", families=["qwen2"],
               parameter_size="1B", quantization_level="Q4_K_M")
seen = []

class Fixture(http.server.BaseHTTPRequestHandler):
    def reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        seen.append(("GET", self.path))
        if self.path == "/api/tags":
            self.reply({"models": [{"name": MODEL, "model": MODEL, "size": 1000000,
                                    "digest": "a" * 64, "modified_at": "2026-01-01T00:00:00Z",
                                    "details": DETAILS}]})
        elif self.path == "/api/version":
            self.reply({"version": "0.40.19"})
        elif self.path == "/v1/models":
            self.reply({"object": "list", "data": [{"id": MODEL, "object": "model"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append(("POST", self.path))
        if self.path != "/api/show" or data.get("model", data.get("name")) != MODEL:
            self.send_error(404)
            return
        self.reply({"capabilities": ["completion", "tools", "vision"],
                    "details": DETAILS, "model_info": {"general.architecture": "qwen2",
                    "qwen2.context_length": 32768, "general.parameter_count": 1000000000},
                    "template": "{{ .Prompt }}", "parameters": "", "modified_at": "2026-01-01T00:00:00Z"})

    def log_message(self, *_):
        pass

with tempfile.TemporaryDirectory() as temporary:
    home = Path(temporary)
    for directory in ("config", "data", "state", "cache", "runtime", "models", "project"):
        (home / directory).mkdir(mode=0o700)
    env = dict(PATH="/usr/bin:/bin", HOME=str(home), USER="nobody", LOGNAME="nobody",
               XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data"),
               XDG_STATE_HOME=str(home / "state"), XDG_CACHE_HOME=str(home / "cache"),
               XDG_RUNTIME_DIR=str(home / "runtime"), LANG="C.UTF-8",
               TERM="xterm-256color", OLLAMA_NO_CLOUD="1", OLLAMA_MODELS=str(home / "models"))

    def run(*args, timeout=90, input_text=None):
        inputs = {"stdin": subprocess.DEVNULL} if input_text is None else {"input": input_text}
        result = subprocess.run(args, env=env, cwd=home / "project",
                                capture_output=True, text=True, timeout=timeout, **inputs)
        if result.returncode:
            raise AssertionError((args, result.returncode, result.stdout[-4000:], result.stderr[-4000:]))
        return result.stdout

    def ai(*args):
        return run("bash", str(CLI), "ai", *args)

    print("OpenCode:", run("opencode", "--version").strip(), flush=True)
    run("opencode", "mcp", "--help")
    # Capability and configuration readback only: never enable a real tunnel.
    assert "--remote" in run("opencode", "pair", "--help")
    assert run("opencode", "service", "get", "remote").strip() == "false"
    assert run("opencode", "service", "get", "disabled").strip() == "false"
    assert "Disabled (configured)" in ai("remote", "status")
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    local = f"http://127.0.0.1:{port}"
    with (home / "ollama.log").open("w+") as logs:
        server = subprocess.Popen(["ollama", "serve"], env={**env, "OLLAMA_HOST": f"127.0.0.1:{port}"},
                                  stdout=logs, stderr=logs, start_new_session=True)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(local + "/api/version", timeout=1) as response:
                        version = json.load(response)["version"]
                    break
                except (OSError, ValueError):
                    time.sleep(0.2)
            else:
                raise AssertionError("Ollama did not become ready")
            if server.poll() is not None:
                logs.seek(0)
                raise AssertionError("Ollama exited before serving: " + logs.read()[-4000:])
            print("Ollama:", version, flush=True)
            ai("configure", "remote", local)
            assert "DOWNLOAD GiB" in ai("models", "list")
            assert "VRAM GiB" in ai("models", "loaded")
            assert "remote/custom" in ai("status")
            assert not list((home / "models").rglob("*.gguf"))
        finally:
            if server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait()
    # Real OpenCode must discover the synthetic completion model through
    # its native Ollama provider. The fixture never performs inference.
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as fixture:
        thread = threading.Thread(target=fixture.serve_forever, daemon=True)
        thread.start()
        try:
            endpoint = f"http://127.0.0.1:{fixture.server_port}"
            ai("configure", "remote", endpoint)
            ai("models", "select", MODEL)
            ai("extensions", "search", "off")
            assert "disabled" in ai("extensions", "status")
            for skill in ("awtarchy-documents", "awtarchy-research", "awtarchy-data-analysis"):
                ai("extensions", "skill", "enable", skill)
                assert (home / "config/opencode/skills" / skill / "SKILL.md").is_file()
            seen.clear()
            result = run("opencode", "models")
            assert "ollama/" + MODEL in result, result[-4000:]
            assert ("GET", "/api/tags") in seen and ("POST", "/api/show") in seen, seen
            # Plugin listing can start the native daemon; keep it after cold discovery.
            run("opencode", "plugin", "--help")
            run("opencode", "plugin", "list")
            assert "--continue" in run("opencode", "--help")
        finally:
            try:
                run("opencode", "service", "stop", timeout=15)
            except (AssertionError, subprocess.TimeoutExpired):
                pass  # Entire process namespace is disposable CI.
            fixture.shutdown()
            thread.join(timeout=5)
    print("PASS: native OpenCode discovery and actual Ollama empty-inventory API", flush=True)
    # Test the real forwarding executable with a disposable loopback target.
    # Use the same native interface-binding option as the NetBird proxy.
    # Production sharing requires an assigned private LAN or NetBird address.
    help_result = subprocess.run(["tailscale", "serve", "--help"], env=env, cwd=home / "project",
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
    help_text = help_result.stdout + help_result.stderr
    assert help_result.returncode in (0, 2) and "--tcp" in help_text and "--bg" in help_text, help_text[-4000:]
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as fixture:
        thread = threading.Thread(target=fixture.serve_forever, daemon=True)
        thread.start()
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            proxy_port = reserve.getsockname()[1]
        proxy = subprocess.Popen(["socat",
            f"TCP4-LISTEN:{proxy_port},bind=127.0.0.1,reuseaddr,fork,range=127.0.0.1/32,max-children=16,so-bindtodevice=lo",
            f"TCP4:127.0.0.1:{fixture.server_port}"], env=env, start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for attempt in range(30):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{proxy_port}/api/version", timeout=1) as response:
                        assert json.load(response)["version"] == "0.40.19"
                    break
                except OSError:
                    assert proxy.poll() is None
                    time.sleep(0.1)
            else:
                raise AssertionError("Native forwarding did not become ready")
            with socket.socket() as denied:
                denied.bind(("127.0.0.2", 0))
                denied.settimeout(3)
                try:
                    denied.connect(("127.0.0.1", proxy_port))
                    denied.sendall(b"GET /api/version HTTP/1.0\r\n\r\n")
                    assert not denied.recv(4096), "Out-of-range peer was forwarded"
                except (ConnectionResetError, BrokenPipeError):
                    pass
        finally:
            if proxy.poll() is None:
                os.killpg(proxy.pid, signal.SIGTERM)
                proxy.wait(timeout=10)
            fixture.shutdown()
            thread.join(timeout=5)
    print("PASS: native OpenCode continue flag, socat interface-bound forwarding and source restriction, Tailscale CLI flags", flush=True)
    # Real local extraction and data tools on synthetic fixtures only.
    image = home / "sample.png"
    run("magick", "-size", "1000x220", "xc:white", "-fill", "black",
        "-font", "/usr/share/fonts/TTF/DejaVuSans.ttf", "-pointsize", "70",
        "-gravity", "center", "-annotate", "+0+0", "AWTARCHY 123", str(image))
    assert "1000x220" in run("magick", "identify", str(image))
    assert "AWTARCHY 123" in run("tesseract", str(image), "stdout", "-l", "eng")
    assert "AWTARCHY" in run("tesseract", str(image), "stdout", "-l", "eng", "tsv")
    # Minimal valid one-page PDF with searchable text and exact xref offsets.
    pdf = home / "sample.pdf"
    stream = b"BT /F1 24 Tf 72 700 Td (AWTARCHY 123) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(content)
    content.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode())
    content.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    pdf.write_bytes(content)
    assert "AWTARCHY 123" in run("pdftotext", "-layout", str(pdf), "-")
    assert "AWTARCHY" in run("pdftotext", "-bbox-layout", str(pdf), "-")
    run("pdftoppm", "-f", "1", "-l", "1", "-r", "200", "-png", str(pdf), str(home / "page"))
    assert "AWTARCHY 123" in run("tesseract", str(home / "page-1.png"), "stdout", "-l", "eng")
    run("python", "-c", "import pandas as pd, openpyxl, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt; d=pd.DataFrame({'values':[1,2,3]}); d.to_excel('sample.xlsx',index=False); assert pd.read_excel('sample.xlsx').values.sum()==6; d.plot(); plt.savefig('chart.png')")
    assert (home / "project/chart.png").stat().st_size > 0
    print("PASS: local OCR, PDF coordinates/rasterization, spreadsheet/chart tools and optional configuration", flush=True)

    # Real Python SDK: handshake and scope/refusal/approval/revocation.
    import asyncio
    import hashlib
    import pty
    import select
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    def agent(*args, answer=None):
        return run("bash", str(CLI), "ai", "agent", *args, input_text=answer)

    project = home / "project"
    sample = project / "sample.txt"
    sample.write_text("original\n")
    outside = home / "outside.txt"
    outside.write_text("private fixture")
    (project / ".env").write_text("hidden fixture")
    (project / "auth.json").write_text("credential fixture")
    (project / "escape.txt").symlink_to(outside)
    os.link(outside, project / "hardlink.txt")
    agent("configure", answer=str(project) + "\nproposals\ny\n")
    assert "Enabled" in agent("status")

    def local_apply(request_id):
        master, slave = pty.openpty()
        proc = subprocess.Popen(["bash", str(CLI), "ai", "agent", "review", request_id],
                                env=env, cwd=project, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        output = bytearray()
        try:
            def wait_for(marker):
                deadline = time.monotonic() + 15
                while marker not in output:
                    assert time.monotonic() < deadline, bytes(output)
                    ready, _, _ = select.select([master], [], [], 0.1)
                    if ready:
                        chunk = os.read(master, 4096)
                        assert chunk, bytes(output)
                        output.extend(chunk)
            wait_for(b"Inspect this request")
            os.write(master, b"y\n")
            wait_for(b"Type APPLY")
            os.write(master, b"APPLY\n")
            wait_for(b"Applied and read back")
            assert proc.wait(timeout=10) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)

    async def check_mcp():
        params = StdioServerParameters(command="/usr/bin/bash",
            args=[str(CLI), "ai", "agent", "serve"], env=env)
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                assert {x.name for x in tools} == {"get_capabilities", "system_summary", "list_files", "read_text", "propose_text_edit"}
                caps = await session.call_tool("get_capabilities", {})
                assert not caps.is_error and caps.structured_content["remote_execution"] is False
                inventory = await session.call_tool("list_files", {"path": ""})
                assert not inventory.is_error
                names = {x["name"] for x in inventory.structured_content["entries"]}
                assert "sample.txt" in names
                assert not names.intersection({".env", "auth.json", "escape.txt", "hardlink.txt"})
                result = await session.call_tool("read_text", {"path": "sample.txt"})
                assert not result.is_error and result.structured_content["text"] == "original\n"
                hash_before = result.structured_content["sha256"]
                assert hash_before == hashlib.sha256(b"original\n").hexdigest()
                for path in (str(outside), "../outside.txt", "escape.txt", "hardlink.txt", ".env", "auth.json"):
                    await asyncio.sleep(0.3)
                    denied = await session.call_tool("read_text", {"path": path})
                    assert denied.is_error and "private fixture" not in str(denied)
                pending = await session.call_tool("propose_text_edit", {"path": "sample.txt",
                    "expected_sha256": hash_before, "text": "approved edit\n"})
                assert not pending.is_error and sample.read_text() == "original\n"
                rid = pending.structured_content["request_id"]
                assert pending.structured_content["file_changed"] is False
                local_apply(rid)
                assert sample.read_text() == "approved edit\n"
                await asyncio.sleep(0.3)
                stale = await session.call_tool("propose_text_edit", {"path": "sample.txt",
                    "expected_sha256": hash_before, "text": "stale\n"})
                assert stale.is_error
                agent("disable")
                await asyncio.sleep(0.3)
                assert (await session.call_tool("read_text", {"path": "sample.txt"})).is_error
                caps = await session.call_tool("get_capabilities", {})
                assert not caps.is_error and caps.structured_content["enabled"] is False
        assert outside.read_text() == "private fixture"
        state_dir = home / "state/awtarchy/desktop-agent"
        assert (state_dir.stat().st_mode & 0o777) == 0o700
        assert "original" not in (state_dir / "activity.jsonl").read_text()
        assert list(state_dir.glob("backup-*.json"))

    asyncio.run(check_mcp())
    # Synthetic tunnel binary checks the actual transport environment without
    # creating a remote tunnel, contacting OpenAI, or touching a real credential.
    agent("toggle")
    state_dir = home / "state/awtarchy/desktop-agent"
    fake = b"""#!/usr/bin/python3
import os, shlex, sys
assert sys.argv[1:] == ["doctor", "--explain"]
assert os.environ["CONTROL_PLANE_API_KEY"] == "synthetic-key"
assert os.environ["CONTROL_PLANE_TUNNEL_ID"] == "tunnel_fixture123"
assert "synthetic-key" not in os.environ["MCP_COMMAND"]
args = shlex.split(os.environ["MCP_COMMAND"])
assert args[:2] == ["/usr/bin/env", "-i"] and args[-3:] == ["ai", "agent", "serve"]
assert os.environ["MCP_MAX_CONCURRENT_REQUESTS"] == "1"
print("PASS: synthetic tunnel transport environment")
"""
    sha = hashlib.sha256(fake).hexdigest()
    binary = state_dir / ("tunnel-client-" + sha)
    binary.write_bytes(fake)
    binary.chmod(0o700)
    for name, data in (("tunnel-key", b"synthetic-key"), ("tunnel.json", json.dumps({"id": "tunnel_fixture123", "sha256": sha}).encode())):
        dest = state_dir / name
        dest.write_bytes(data)
        dest.chmod(0o600)
    assert "synthetic tunnel transport environment" in agent("tunnel-doctor")
    binary.write_bytes(fake + b"# tampered\n")
    result = subprocess.run(["bash", str(CLI), "ai", "agent", "tunnel-doctor"],
                            env=env, text=True, capture_output=True, timeout=10)
    assert result.returncode != 0 and "SHA256 mismatch" in result.stderr
    assert "synthetic-key" not in result.stdout + result.stderr
    print("PASS: actual MCP SDK, scoped reads, local edit approval, refusal, revocation and synthetic tunnel transport", flush=True)

    print("Codex:", run("codex", "--version").strip(), flush=True)
    # No provider credentials or logins. Verify real official npm packages in
    # the disposable per-user prefix, then remove each independently.
    for client in ("claude", "gemini", "copilot"):
        output = run("bash", str(CLI), "ai", "clients", "install", client,
                     input_text="y\n\ny\n", timeout=240)
        assert "native authentication" in output
        version = run("bash", str(CLI), "ai", "clients", "launch", client, "--version", timeout=45)
        assert version.strip()
        print(client + ":", version.strip()[:160], flush=True)
        run("bash", str(CLI), "ai", "clients", "uninstall", client, input_text="y\n", timeout=120)
    print("PASS: official coding client executables in isolated prefixes", flush=True)

