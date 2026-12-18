#!/usr/bin/env python3
"""Verify the integrated S1/S2 v18 release and reproduce recorded analyses.

The default action reads existing records. It never starts an optimization run.
All outputs and staged copies are written outside both publication directories.
"""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def equivalent(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if a == b:
        return True
    if isinstance(a, float):
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-15)
    if isinstance(a, str) and any(c in a.lower() for c in ('.', 'e')):
        try:
            x, y = float(a), float(b)
        except ValueError:
            return False
        return math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=1e-12, abs_tol=1e-15)
    return False


def structured(path):
    if path.suffix == '.json':
        return json.loads(path.read_bytes())
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def compare_file(expected, actual):
    require(actual.is_file(), 'Missing generated output: ' + actual.name)
    identical = sha(expected) == sha(actual)
    if expected.suffix in ('.json', '.csv'):
        require(identical or equivalent(structured(expected), structured(actual)),
                'Generated values differ: ' + expected.name)
    return {'byte_identical': identical, 'expected_sha256': sha(expected),
            'generated_sha256': sha(actual),
            'comparison': 'structured_values' if expected.suffix in ('.json', '.csv') else 'file_exists_and_hash_recorded'}


def manifest_check(root):
    manifest = json.loads((root / 'MANIFEST_SHA256.json').read_bytes())
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
    require(actual == set(manifest) | {'MANIFEST_SHA256.json'}, 'Manifest coverage differs: ' + root.name)
    for rel, expected in manifest.items():
        require(sha(root / rel) == expected, 'Package checksum differs: ' + root.name + '/' + rel)
    baseline = json.loads((root / 'provenance/v16_release/preservation.json').read_bytes())
    for item in baseline['members']:
        require(sha(root / item['preserved_path']) == item['sha256'],
                'Original v16 member changed: ' + item['original_path'])
    return {'files_verified': len(manifest), 'v16_members_preserved': len(baseline['members'])}


def stage_evidence(results, out, metadata):
    staged = {}
    for item in metadata['evidence']:
        archive_path = results / item['s2_archive_path']
        require(sha(archive_path) == item['archive_sha256'], 'Evidence ZIP differs: ' + item['original_filename'])
        target = out / 'staged_evidence' / item['id']
        target.mkdir(parents=True)
        with ZipFile(archive_path) as archive:
            require(archive.testzip() is None, 'Evidence ZIP failed CRC check')
            members = archive.namelist()
            require(len(members) == len(set(members)), 'Duplicate evidence ZIP members')
            for name in members:
                rel = PurePosixPath(name)
                require(not rel.is_absolute() and '..' not in rel.parts and '\\' not in name,
                        'Unsafe evidence path: ' + name)
            original_manifest = json.loads(archive.read('MANIFEST_SHA256.json'))
            require(set(members) == set(original_manifest) | {'MANIFEST_SHA256.json'},
                    'Evidence manifest coverage differs: ' + item['id'])
            for name, expected in original_manifest.items():
                require(hashlib.sha256(archive.read(name)).hexdigest() == expected,
                        'Evidence member checksum differs: ' + name)
            archive.extractall(target)
        for rel, expected in item['code_files'].items():
            source = ROOT / item['s1_code_path'] / rel
            require(sha(source) == expected == sha(target / rel), 'S1 evidence code differs: ' + rel)
            shutil.copyfile(source, target / rel)
        staged[item['id']] = target
    return staged


def run_step(name, argv, out, env, results):
    log = out / 'logs' / (name + '.log')
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('w', encoding='utf-8') as stream:
        process = subprocess.run([str(x) for x in argv], stdout=stream, stderr=subprocess.STDOUT, env=env)
    require(process.returncode == 0, 'Step failed: ' + name + '; inspect logs/' + log.name)
    print('PASS: ' + name, flush=True)
    return {'status': 'passed', 'log': log.relative_to(out).as_posix()}


def csv_projection(expected, actual):
    with expected.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f); fields = reader.fieldnames; a = list(reader)
    with actual.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f); b = list(reader); generated_fields = reader.fieldnames
    require(set(fields) <= set(generated_fields), 'Generated CSV lost columns: ' + expected.name)
    archival_columns = {'host', 'fingerprint'}
    if expected.name == 'archive_evidence.csv':
        archival_columns.add('archive')
    if expected.name == 'repetition_group_outcomes.csv':
        archival_columns.add('environments')
    require(set(generated_fields) - set(fields) <= archival_columns,
            'Unexpected projection columns: ' + expected.name)
    require(equivalent(a, [{k: row[k] for k in fields} for row in b]),
            'CSV measurement values differ: ' + expected.name)
    return {'rows': len(a), 'published_columns_verified': fields,
            'additional_archival_columns': sorted(set(generated_fields)-set(fields))}


def evidence_checks(staged, results, out, env):
    checks = {}
    repro = staged['reproducibility']
    checks['reproducibility'] = run_step('evidence_reproducibility',
        [sys.executable, repro/'reproduce_tables.py', '--results', results, '--out', out/'derived_evidence'],
        out, env, results)
    checks['reproducibility']['comparison'] = json.loads((out/'derived_evidence/comparison.json').read_bytes())
    stress = staged['highs_unit_gap']
    checks['highs_unit_gap'] = run_step('evidence_highs_unit_gap',
        [sys.executable, stress/'archive.py', '--table', out/'Table_D5.csv'], out, env, results)
    checks['highs_unit_gap']['coverage'] = {'configurations': 288, 'terminal_records': 864, 'recorded_solver_calls': 1008}
    kp = staged['kp40_kp50']
    references = {}
    for directory in ('analysis', 'prior/analysis'):
        for path in sorted((kp/directory).glob('*')):
            if path.is_file() and path.suffix in ('.json', '.csv'):
                references[path.relative_to(kp).as_posix()] = path.read_bytes()
    extracts = json.loads((kp/'other_inputs/source_manifest.json').read_bytes())
    extract_checks = {}
    for name, item in extracts.items():
        local = kp/'other_inputs'/name
        original = results/item['S2_path']
        require(sha(local) == item['sha256'], 'Historical KP extract differs: ' + name)
        if sha(original) == item['sha256']:
            extract_checks[name] = {'comparison': 'byte_identical_to_S2'}
        else:
            require(name in ('cells.csv', 'pairs.csv'), 'KP input differs from S2: ' + name)
            extract_checks[name] = csv_projection(original, local)
    checks['kp40_prior'] = run_step('evidence_kp40_prior',
        [sys.executable, kp/'prior/analyze_diagnostic.py'], out, env, results)
    checks['kp40_first_stage'] = run_step('evidence_kp40_first_stage',
        [sys.executable, kp/'analyze_first_stage.py'], out, env, results)
    checks['kp50_and_panel'] = run_step('evidence_kp50_and_panel',
        [sys.executable, kp/'compare_other_problems.py'], out, env, results)
    expected_dir = out/'expected_kp'
    comparisons = {}
    for rel, payload in references.items():
        expected = expected_dir/rel; expected.parent.mkdir(parents=True, exist_ok=True); expected.write_bytes(payload)
        comparisons[rel] = compare_file(expected, kp/rel)
    checks['kp40_kp50_outputs'] = {'status': 'passed', 'comparisons': comparisons, 'S2_extracts': extract_checks,
        'controlled_first_stage_calls': json.loads((kp/'analysis/summary.json').read_bytes())['controlled']['controlled_calls']}
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', nargs='?', default='all', choices=('all', 'evidence', 'manifests', 'stage'))
    p.add_argument('--results', type=Path, default=ROOT.parent/'Supplementary_S2')
    p.add_argument('--out', required=True, type=Path)
    args = p.parse_args()
    if not __debug__ or os.environ.get('PYTHONOPTIMIZE'):
        p.error('Use ordinary Python with assertions enabled')
    results, out = args.results.resolve(), args.out.resolve()
    if out.exists() or out.is_relative_to(ROOT) or out.is_relative_to(results):
        p.error('--out must be a new directory outside both publication directories')
    metadata = json.loads((ROOT/'provenance/integrated_evidence.json').read_bytes())
    report = {'release': metadata['release'], 'action': args.action, 'optimization_runs_started': 0,
              'python': platform.python_version(), 'system': platform.system(), 'machine': platform.machine(),
              'dependencies': {}}
    for name in ('numpy', 'scipy', 'matplotlib', 'pandas'):
        try: report['dependencies'][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: report['dependencies'][name] = None
    report['manifests'] = {'S1': manifest_check(ROOT), 'S2': manifest_check(results)}
    out.mkdir(parents=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLBACKEND='Agg', MPLCONFIGDIR=str(out/'matplotlib_cache'))
    for name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        env[name] = '1'
    checks = {}
    try:
        if args.action == 'all':
            for action in ('verify', 'analyze', 'test'):
                checks['primary_'+action] = run_step('primary_'+action,
                    [sys.executable, ROOT/'reproduce.py', action, '--results', results, '--out', out/('primary_'+action)],
                    out, env, results)
            timing_out = out/'repeated_timing'
            archives = sorted((results/'revision_timing/archives').glob('*.zip'))
            hard = sorted((results/'revision_timing/hard_repeat_archives').glob('*.zip'))
            require(len(archives) == 85 and len(hard) == 2, 'Incomplete timing archive coverage')
            checks['repeated_timing'] = run_step('repeated_timing',
                [sys.executable, ROOT/'revision_timing.py', *archives, '--hard-archives', *hard, '--out', timing_out],
                out, env, results)
            checks['repeated_timing']['tables'] = {}
            for generated in sorted(timing_out.glob('*.csv')):
                expected = results/'revision_timing'/generated.name
                if expected.is_file():
                    checks['repeated_timing']['tables'][generated.name] = csv_projection(expected, generated)
            with (timing_out/'coverage.csv').open(newline='') as stream: coverage = list(csv.DictReader(stream))
            require(len(coverage) == 85 and all(r['status']=='verified' for r in coverage), 'Incomplete timing verification')
            checks['repeated_timing']['coverage'] = {'instances': len(coverage),
                'primary_runs': sum(int(r['available_primary_runs']) for r in coverage),
                'matched_pairs': sum(int(r['available_primary_runs']) for r in coverage)//2}
            checks['figure_2'] = run_step('figure_2',
                [sys.executable, ROOT/'plot_solver_elapsed.py', '--results', results, '--out', out/'figures/Figure_2.png'],
                out, env, results)
            checks['figure_3'] = run_step('figure_3',
                [sys.executable, ROOT/'plot_tsp12_progress.py', '--results', results, '--out', out/'figures/figure_3'],
                out, env, results)
            checks['figure_3']['checkpoints'] = compare_file(results/'tables/tsp12_progress_checkpoints.csv',
                out/'figures/figure_3/tsp12_progress_checkpoints.csv')
        if args.action in ('all', 'evidence', 'stage'):
            staged = stage_evidence(results, out, metadata)
            checks['evidence_staged'] = {'status': 'passed', 'archives': len(staged)}
            if args.action != 'stage':
                checks.update(evidence_checks(staged, results, out, env))
        report.update(status='passed', checks=checks)
    except Exception as error:
        report.update(status='failed', checks=checks, error=str(error))
        write_json(out/'verification_report.json', report)
        raise
    write_json(out/'verification_report.json', report)
    print('PASS: integrated ' + metadata['release'] + ' verification; no optimization runs started.', flush=True)


if __name__ == '__main__':
    main()
