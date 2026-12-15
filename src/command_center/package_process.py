"""Own the dashboard's package manager and its verification processes."""
import asyncio
import os
import signal
import subprocess
from threading import Lock


class PackageProcess:
    def __init__(self):
        self.lock = Lock()
        self.child = None
        self.closing = False

    async def run(self, argv, *, emit, cwd, capture_output=False, text=True):
        """Run a subprocess asynchronously, streaming output via emit()."""
        proc = None
        with self.lock:
            if self.closing:
                raise OSError("Application closing")
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE if capture_output else asyncio.subprocess.STDOUT,
            )
            self.child = proc

        try:
            stdout_chunks = []
            stderr_chunks = []

            async def read_stream(stream, chunks, is_stderr=False):
                while True:
                    line = await stream.readline()
                    if not line:
                        break
                    decoded = line.decode("utf-8", errors="replace").rstrip("\n")
                    if not is_stderr:
                        emit(decoded)
                    chunks.append(decoded)

            if capture_output:
                await asyncio.gather(
                    read_stream(proc.stdout, stdout_chunks),
                    read_stream(proc.stderr, stderr_chunks, is_stderr=True),
                )
                out = "\n".join(stdout_chunks)
                err = "\n".join(stderr_chunks)
            else:
                await read_stream(proc.stdout, stdout_chunks)
                out = "\n".join(stdout_chunks)
                err = None

            returncode = await proc.wait()
            return subprocess.CompletedProcess(argv, returncode, out, err)
        finally:
            with self.lock:
                self.child = None

    async def shutdown(self):
        with self.lock:
            self.closing = True
            proc = self.child
        if proc is None:
            return
        if proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()