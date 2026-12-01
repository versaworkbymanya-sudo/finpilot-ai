"""Bound native parser lifetime, output and inherited configuration."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def run_parser(mode, name, data):
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TESSDATA_PREFIX", "LANG") if k in os.environ}
    env.update(OPENBLAS_NUM_THREADS="1", OMP_THREAD_LIMIT="1")
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as output:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("parser_worker.py").resolve()), mode, name],
                                stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL,
                                cwd=work, env=env, start_new_session=os.name == "posix")
        try:
            proc.communicate(data, timeout=60)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
            proc.wait()
            raise ValueError("Document processing exceeded its time limit")
        if proc.returncode or output.tell() > 8 * 1024 * 1024:
            raise ValueError("Document could not be processed within resource limits")
        output.seek(0)
        return json.load(output)
