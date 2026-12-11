"""Standard field demo, performance measurements and repeated-shipment trials."""
from math import ceil
from random import Random
from time import perf_counter
import tracemalloc

from ..intake import signed


def capture(identity, i=2, q=0, *, turn=0, weight=1, state='train', generation='bench-generation'):
    return {'capture': identity, 'i': i, 'q': q, 'turn': turn, 'weight': weight,
            'state': state, 'generation': generation}


def partition(rows, width):
    return [{'key': f'recorder-{index}', 'rows': rows[base:base+width]}
            for index, base in enumerate(range(0, len(rows), width))]


def demo(desk):
    seed = [capture('bearing-a'), capture('bearing-b'), capture('quiet-mask', 0, state='pad', weight=0)]
    fit = desk.act('local-fit', {'shards': partition(seed, 3)})
    model = {'head': 'bearing-demo', 'gain': fit['gain'], 'generation': 'bench-generation'}
    proof = {'clip': 'verified-bench', 'samples': [4, 8], 'expected': ['4', '12'], 'tolerance': '0'}
    evidence = desk.act('qualify', {'candidate': model, 'witnesses': [proof]})
    if evidence['state'] != 'qualified':
        raise ValueError('demo failed the independent witness')
    desk.act('install', model)
    desk.act('activate', model)
    opening = desk.act('begin', {'clip': 'bench-long', 'sample': 4})
    closing = desk.act('continue', {'clip': 'bench-long', 'frame': 1, 'sample': 8, 'final': True})
    return {'fit': fit, 'qualification': evidence, 'clip': [opening, closing],
            'journal': desk.act('durability', {})}


def bench(desk, count, repeat):
    count = signed(count, 'capture count', 1, 2048)
    repeat = signed(repeat, 'repetitions', 1, 50)
    rows = [capture(f'scope-{i}', i % 11, i % 7, weight=i % 5 + 1) for i in range(count)]
    payload = {'shards': partition(rows, 97)}
    durations = []
    observations = None
    tracemalloc.start()
    try:
        for _ in range(repeat):
            start = perf_counter()
            observations = desk.act('inspect', payload)
            durations.append(perf_counter() - start)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    durations.sort()
    return {'capture_count': count, 'repetitions': repeat, 'files': len(observations['files']),
            'peak_bytes': peak, 'latency_p95_ms': durations[ceil(len(durations) * .95) - 1] * 1000,
            'throughput_captures_per_second': repeat * count / max(sum(durations), 1e-12)}


def fuzz(desk, rounds, seed):
    count = signed(rounds, 'rounds', 1, 200)
    source = Random(signed(seed, 'seed', 0, 2**32-1))
    equal = rejected = 0
    for step in range(count):
        rows = [capture(f'r{step}-{idx}', source.randrange(-9, 9)) for idx in range(source.randrange(4, 28))]
        standard = desk.act('intake', {'shards': partition(rows, 5)})['fingerprint']
        source.shuffle(rows)
        files = partition(rows, source.randrange(3, 11))
        files[-1]['rows'].append(dict(rows[-1]))
        source.shuffle(files)
        if desk.act('intake', {'shards': files})['fingerprint'] != standard:
            raise RuntimeError('changed fingerprint after retransmission')
        equal += 1
        bad = dict(rows[-1], turn=(rows[-1]['turn'] + 1) % 4)
        files[0]['rows'].append(bad)
        try:
            desk.act('intake', {'shards': files})
        except ValueError:
            rejected += 1
        else:
            raise RuntimeError('accepted conflicting retransmission')
    return {'seed': seed, 'verified_transports': equal, 'rejected_conflicts': rejected}
