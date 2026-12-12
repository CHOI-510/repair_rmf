#!/usr/bin/env python3
"""Build pinned trees in an isolated container and report Phase D outcomes."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import shlex
import subprocess as sp
import sys
import tarfile
import tempfile

from scenarios import SCENARIOS

HERE = Path(__file__).resolve().parent
DOMAIN = '156'


def git(repo, *args):
    return sp.check_output(['git', '-C', str(repo), *args], text=True).strip()


def export(repo, sha, destination):
    destination.mkdir()
    with tempfile.TemporaryFile() as archive:
        sp.run(['git', '-C', str(repo), 'archive', sha], stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tree:
            tree.extractall(destination, filter='data')


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def report(out, manifest, results):
    write_json(out / 'results.json', {'manifest': manifest, 'scenarios': results})
    lines = ['# Phase D CPU/Fake', '',
             f"- 협동3 `{manifest['coop_sha']}`", f"- repair_rmf `{manifest['rmf_sha']}`",
             f"- Domain {DOMAIN} / LOCALHOST / Docker network none",
             f"- Build: {manifest.get('build', 'not run')}",
             f"- Container cleanup exit: {manifest.get('cleanup_exit', 'not recorded')}", '',
             '| ID | 시나리오 | 판정 | 근거 |', '|---|---|---|---|']
    for item in results:
        lines.append(f"| {item['id']} | {item['name']} | {item['status']} | {item['detail']} |")
    (out / 'results.md').write_text('\n'.join(lines) + '\n')


def stop(signum, _frame):
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('coop_sha')
    parser.add_argument('rmf_sha')
    parser.add_argument('--coop-repo', required=True, type=Path)
    parser.add_argument('--rmf-repo', type=Path, default=HERE.parents[1])
    parser.add_argument('--image', default='repair-rmf:jazzy')
    parser.add_argument('--out', required=True, type=Path, help='new evidence directory')
    parser.add_argument('--scenario', choices=SCENARIOS, action='append')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--docker-group', action='store_true', help='use existing docker group membership via sg')
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    for value in (args.coop_sha, args.rmf_sha):
        if not 7 <= len(value) <= 40 or any(c not in '0123456789abcdef' for c in value):
            parser.error('provide hexadecimal commit SHAs')
    selected = list(dict.fromkeys(args.scenario or SCENARIOS))
    manifest = {
        'coop_sha': git(args.coop_repo, 'rev-parse', '--verify', args.coop_sha + '^{commit}'),
        'rmf_sha': git(args.rmf_repo, 'rev-parse', '--verify', args.rmf_sha + '^{commit}'),
        'contract': 'aa9d042', 'domain': int(DOMAIN), 'discovery': 'LOCALHOST',
        'network': 'none', 'hardware': 'fake', 'image': args.image, 'jobs': args.jobs,
        'scenarios': selected, 'started_at': datetime.now(timezone.utc).isoformat(),
        'config': {'backends': ['fsm', 'rmf'], 'rmw': 'rmw_fastrtps_cpp',
                   'dds_profile': 'config/fastdds_loopback.xml',
                   'database': 'scenario-local SQLite', 'schedule': 'scenario-local process'},
    }
    out = args.out.resolve()
    out.mkdir(parents=True)
    os.chmod(out, 0o700)

    def docker(*command):
        if args.docker_group:
            return ['sg', 'docker', '-c', 'exec ' + shlex.join(['docker', *command])]
        return ['docker', *command]

    results = []
    reason = 'Container did not emit a result'
    with tempfile.TemporaryDirectory(prefix='rmf-e2e-') as temp:
        workspace = Path(temp)
        harness = workspace / 'qa'
        shutil.copytree(HERE, harness, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        manifest['harness_sha256'] = {
            str(path.relative_to(harness)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(harness.rglob('*')) if path.suffix in ('.py', '.sh')
        }
        # Mount immutable inputs and let only the evidence directory be writable.
        export(args.coop_repo, manifest['coop_sha'], workspace / 'coop')
        export(args.rmf_repo, manifest['rmf_sha'], workspace / 'rmf')
        manifest['dds_profile_blob'] = git(args.rmf_repo, 'rev-parse',
                                          manifest['rmf_sha'] + ':config/fastdds_loopback.xml')
        manifest['coop_config_tree'] = git(args.coop_repo, 'rev-parse',
                                           manifest['coop_sha'] + ':repair_common/config')
        manifest['rmf_config_tree'] = git(args.rmf_repo, 'rev-parse', manifest['rmf_sha'] + ':config')
        write_json(out / 'manifest.json', manifest)
        try:
            lock_path = Path(tempfile.gettempdir()) / f'rmf-integration-e2e-{os.getuid()}.lock'
            with lock_path.open('a') as lock, (out / 'container.log').open('w') as log:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                inspect = sp.run(docker('image', 'inspect', '--format', '{{.Id}}', args.image),
                                 text=True, stdout=sp.PIPE, stderr=log, check=True)
                manifest['image_id'] = inspect.stdout.strip()
                cidfile = workspace / 'cid'
                command = docker(
                    'run', '--pull=never', '--network=none', '--ipc=private', '--init',
                    '--cidfile', str(cidfile), '--user', f'{os.getuid()}:{os.getgid()}',
                    '-v', f'{workspace / "coop"}:/coop:ro', '-v', f'{workspace / "rmf"}:/rmf:ro',
                    '-v', f'{harness}:/qa:ro', '-v', f'{out}:/out',
                    '--entrypoint', 'bash', manifest['image_id'], '/qa/container.sh',
                    str(args.jobs), *selected,
                )
                try:
                    code = sp.run(command, stdout=log, stderr=sp.STDOUT).returncode
                    manifest['container_exit'] = code
                finally:
                    if cidfile.exists():
                        cleanup = sp.run(docker('rm', '-f', cidfile.read_text().strip()),
                                         stdout=log, stderr=log, timeout=25, check=False)
                        manifest['cleanup_exit'] = cleanup.returncode
        except (OSError, sp.SubprocessError) as exc:
            reason = f'Container unavailable: {type(exc).__name__}. See container.log'
        finally:
            manifest['finished_at'] = datetime.now(timezone.utc).isoformat()
            if (out / 'build.status').exists():
                manifest['build'] = (out / 'build.status').read_text().strip()
                if manifest['build'] == 'FAIL':
                    reason = 'Build failed. See build.log'
            if (out / 'domain-adaptations.json').exists():
                manifest['domain_adaptations'] = json.loads((out / 'domain-adaptations.json').read_text())
            if (out / 'scenario-results.jsonl').exists():
                results = [json.loads(line) for line in (out / 'scenario-results.jsonl').read_text().splitlines()]
            observed = {item['id']: item for item in results}
            results = [
                observed.get(case) or dict(id=case, name=SCENARIOS[case][0], status='BLOCKED', detail=reason)
                for case in selected
            ]
            write_json(out / 'manifest.json', manifest)
            report(out, manifest, results)
    print(out / 'results.md')
    if any(item['status'] == 'FAIL' for item in results):
        return 1
    if (manifest.get('container_exit') != 0 or manifest.get('cleanup_exit', 0) != 0
            or any(item['status'] != 'PASS' for item in results)):
        return 2
    return 0


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, stop)
    sys.exit(main())
