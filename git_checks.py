"""Bounded Git reads shared by core workspace checks and optional jobs."""
import os
import subprocess
import threading
import time


def git_probe(root, deadline, limit, *args):
    """Bound probes even when Git prints a large or ignored tree."""
    end = min(deadline, time.monotonic() + 5)
    if time.monotonic() >= end:
        raise TimeoutError
    command = ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
               '-c', 'core.untrackedCache=false', '-C', str(root), *args]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as process:
        data = bytearray()
        eof = threading.Event()

        # A pipe reader also works on Windows, where selectors cannot watch pipes.
        def read():
            try:
                while len(data) <= limit:
                    block = process.stdout.read(min(65536, limit + 1 - len(data)))
                    if not block:
                        eof.set()
                        return
                    data.extend(block)
            except (OSError, ValueError):
                return

        reader = threading.Thread(target=read, daemon=True)
        try:
            reader.start()
            reader.join(max(0, end - time.monotonic()))
            if not eof.is_set() or process.wait(timeout=max(0, end - time.monotonic())):
                raise OSError('Incomplete or oversized Git probe')
            return bytes(data)
        finally:
            if process.poll() is None:
                process.kill()


def visible_index(target):
    """Git status silently ignores skip-worktree and assume-unchanged entries."""
    if any(key in os.environ for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE',
                                         'GIT_COMMON_DIR', 'GIT_OBJECT_DIRECTORY',
                                         'GIT_ALTERNATE_OBJECT_DIRECTORIES')):
        raise ValueError('Use a workspace without Git path overrides')
    try:
        index = git_probe(target, time.monotonic() + 5, 16 * 1024 * 1024,
                          'ls-files', '-v', '--cached', '-z')
    except (OSError, subprocess.SubprocessError):
        raise ValueError('Unable to inspect Git index within 16 MiB and five seconds') from None
    if any(record and not record.startswith(b'H ') for record in index.split(b'\0')):
        raise ValueError('Inspect hidden or unmerged index entries before submitting or completing work')
