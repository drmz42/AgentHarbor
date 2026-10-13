"""Opt-in real cgroup tests in disposable, bounded Docker containers. No host units."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import uuid

SOURCE = Path(__file__).resolve().parents[1]
LABEL = 'org.agentharbor.fixture=kernel-acceptance'
BASE = '''import json,sys,time,threading
sys.path.insert(0,'/source')
import resource_guard as guard
guard.verified_limits(25,64,16)
leaf=guard.cgroup_path()
'''
CPU = BASE + '''
before=dict(line.split() for line in (leaf/'cpu.stat').read_text().splitlines())
wall=time.monotonic(); cpu=time.process_time()
while time.monotonic()-wall < 3:
 sum(i*i for i in range(10000))
elapsed=time.monotonic()-wall; consumed=time.process_time()-cpu
after=dict(line.split() for line in (leaf/'cpu.stat').read_text().splitlines())
throttled=int(after['nr_throttled'])-int(before['nr_throttled'])
assert throttled>0 and consumed/elapsed<0.5
print(json.dumps({'cpu_seconds':round(consumed,3),'wall_seconds':round(elapsed,3),'throttled_periods':throttled}))
'''
PIDS = BASE + '''
event=threading.Event(); threads=[]; refused=False
before=dict(line.split() for line in (leaf/'pids.events').read_text().splitlines())
try:
 for _ in range(100):
  thread=threading.Thread(target=event.wait)
  try: thread.start()
  except RuntimeError:
   refused=True;break
  threads.append(thread)
 after=dict(line.split() for line in (leaf/'pids.events').read_text().splitlines())
 hits=int(after['max'])-int(before['max'])
 assert refused and hits>0
 print(json.dumps({'started_threads':len(threads),'kernel_pid_limit_hits':hits}))
finally:
 event.set()
 for thread in threads: thread.join(5)
'''
GATE = BASE + '''
import subprocess
result=subprocess.run([sys.executable,'/source/resource_guard.py','--gate','10','32','8','--',sys.executable,'-c','print("UNSAFE_PAYLOAD")'],capture_output=True,text=True)
assert result.returncode==78 and 'UNSAFE_PAYLOAD' not in result.stdout
print(json.dumps({'refused_exit_code':result.returncode,'payload_executed':False}))
'''
OOM = BASE + '''
blocks=[]
while True: blocks.append(bytearray(1024*1024))
'''


def docker(*args, timeout=30, check=True):
    return subprocess.run(['docker', *args], text=True, capture_output=True, timeout=timeout, check=check)


def run_case(image, name, script):
    container = 'agentharbor-kernel-' + uuid.uuid4().hex
    cid = docker('create', '--name', container, '--label', LABEL, '--network=none',
                 '--cap-drop=ALL', '--security-opt=no-new-privileges', '--read-only',
                 '--user=65534:65534', '--cpus=0.25', '--memory=64m', '--memory-swap=64m',
                 '--pids-limit=16', '--env=PYTHONDONTWRITEBYTECODE=1',
                 '--mount', f'type=bind,src={SOURCE},dst=/source,readonly',
                 image, 'python3', '-c', script).stdout.strip()
    try:
        result = docker('start', '--attach', cid, check=False)
        state = json.loads(docker('inspect', '--format', '{{json .State}}', cid).stdout)
        if name == 'oom':
            if state['ExitCode'] != 137 or state['OOMKilled'] is not True:
                raise RuntimeError('OOM isolation did not produce kernel-confirmed container OOM')
            metrics = {'exit_code': state['ExitCode'], 'container_oom_killed': state['OOMKilled']}
        else:
            if state['ExitCode'] != 0:
                raise RuntimeError(name + ' payload failed: ' + result.stderr[-500:])
            metrics = json.loads(result.stdout)
        return {'case': name, 'passed': True, 'metrics': metrics}
    finally:
        # Never touch unrelated containers. Verify exact producer identity before removal.
        labels = json.loads(docker('inspect', '--format', '{{json .Config.Labels}}', cid).stdout)
        if labels.get('org.agentharbor.fixture') != 'kernel-acceptance':
            raise RuntimeError('Fixture identity changed; container retained')
        state = json.loads(docker('inspect', '--format', '{{json .State}}', cid).stdout)
        if state['Running']:
            docker('stop', '--time=1', cid, timeout=10)
        docker('rm', cid)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--image', required=True, help='Locally available digest-pinned Python 3.12 image')
    p.add_argument('--candidate', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if '@sha256:' not in args.image or len(args.candidate) != 40:
        p.error('An immutable image digest and full candidate SHA are required')
    if args.output.exists():
        p.error('Refusing to overwrite acceptance evidence')
    report = {'schema_version': 1, 'candidate': args.candidate, 'image': args.image,
              'guard_sha256': hashlib.sha256((SOURCE/'resource_guard.py').read_bytes()).hexdigest(),
              'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'limits': {'cpu_percent': 25, 'memory_mib': 64, 'pids': 16, 'swap_mib': 0},
              'scope': 'real Linux cgroup v2 kernel via Docker; systemd launcher not exercised',
              'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'cases': []}
    try:
        for name, script in [('gate', GATE), ('cpu', CPU), ('pids', PIDS), ('oom', OOM)]:
            report['cases'].append(run_case(args.image, name, script))
        report['passed'] = True
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        report['passed'] = False
        report['failure_type'] = type(exc).__name__
        raise
    finally:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as handle:
            json.dump(report, handle, indent=2)
            handle.write('\n')
        print(json.dumps({'passed': report.get('passed', False), 'cases': len(report['cases']), 'evidence': str(args.output)}))


if __name__ == '__main__':
    main()
