"""Publish one calibrated gain as a reviewed score head.

A publish identity (``release``) owns exactly one decision.  Re-sending the same
request returns that decision without touching the long-clip slot or creating a
review ticket; materially different evidence under the same identity is refused.
A refused decision (no training evidence, zero total energy, empty or failing
witnesses) leaves the active head, local history slot and referral queue alone.
"""
from .checks import qualify
from .checks.qualification import load_witnesses
from .heads import Head, activate, add_head, digest, exact
from .intake import Shipment, get, name
from .phasor import fit_shipment


def _release_id(body):
    for key in ('release', 'release_id', 'publish'):
        if key in body:
            return name(body[key], 'release')
    raise ValueError('missing release')


_REDUCTION_FIELDS = ('state', 'weight', 'power', 'i_sum', 'q_sum', 'numerator',
                     'denominator', 'gain', 'fingerprint', 'usable', 'turns')


def _fit_evidence(fit):
    """Only the canonical reduction, never a recorder-file layout statistic."""
    return {key: fit[key] for key in _REDUCTION_FIELDS}


def _fit_display(fit):
    return {key: fit[key] for key in (*_REDUCTION_FIELDS, 'shared_across_files')}


def _witness_wire(witness):
    return {'clip': witness.identity, 'samples': list(witness.samples),
            'expected': [str(value) for value in witness.expected],
            'tolerance': str(witness.tolerance)}


def _witnesses(body):
    return tuple(_witness_wire(witness) for witness in load_witnesses(get(body, 'witnesses')))


def _candidate_spec(body, release, generation, gain):
    head = name(body.get('head', release), 'head')
    threshold = exact(body.get('threshold', '10'), 'threshold', 0)
    if gain is None:
        return {'head': head, 'generation': generation,
                'threshold': str(threshold), 'gain': None}
    return {'head': head, 'generation': generation, 'gain': gain, 'threshold': str(threshold)}


def _request(body):
    release = _release_id(body)
    generation = name(get(body, 'generation'), 'generation')
    fit = fit_shipment(Shipment.load(get(body, 'shards')), generation)
    witnesses = _witnesses(body)
    candidate = _candidate_spec(body, release, generation, fit['gain'])
    evidence = {'release': release, 'generation': generation,
                'fit': _fit_evidence(fit), 'witnesses': list(witnesses),
                'candidate': candidate}
    return release, fit, witnesses, candidate, evidence, digest(evidence)


def _conflict(recorded, body):
    evidence = recorded['request']
    if 'generation' in body and name(body['generation'], 'generation') != evidence['generation']:
        return 'generation'
    if 'shards' in body:
        fit = fit_shipment(Shipment.load(body['shards']), evidence['generation'])
        if _fit_evidence(fit) != evidence['fit']:
            return 'training-evidence'
    if 'witnesses' in body:
        witnesses = _witnesses(body)
        if list(witnesses) != evidence['witnesses']:
            return 'witness-clips'
    written = evidence['candidate']
    if 'head' in body and name(body['head'], 'head') != written['head']:
        return 'candidate-head'
    if 'threshold' in body and str(exact(body['threshold'], 'threshold', 0)) != written['threshold']:
        return 'candidate-threshold'
    return None


def _decide(fit, witnesses, candidate, previous_active):
    decision = {'release': None, 'generation': candidate['generation'],
                'previous_active': previous_active, 'active': previous_active,
                'fit': _fit_display(fit), 'candidate': candidate, 'head': None,
                'qualification': None}
    if fit['state'] == 'empty':
        return decision, 'no-training-records', None, None
    if fit['state'] == 'quiet':
        return decision, 'zero-total-energy', None, None
    model = Head.load(candidate)
    checked = qualify(model, list(witnesses))
    decision['qualification'] = checked
    if checked['state'] == 'unverified':
        return decision, 'no-witnesses', checked, None
    if checked['state'] != 'qualified':
        return decision, 'witness-rejected', checked, None
    return decision, None, checked, model


def publish(state, body):
    release = _release_id(body)
    recorded = state.get('releases', {})
    if release in recorded:
        conflict = _conflict(recorded[release], body)
        if conflict is not None:
            raise ValueError(f'release {release} conflicts in {conflict}')
        return recorded[release]['decision']

    release, fit, witnesses, candidate, evidence, evidence_digest = _request(body)
    previous_active = state.get('active')
    decision, reason, checked, model = _decide(fit, witnesses, candidate, previous_active)
    if model is not None:
        existing = state.setdefault('heads', {}).get(model.key)
        if existing is not None and existing != model.wire():
            reason = 'candidate-head-conflict'
        else:
            if existing is None:
                add_head(state, model.wire())
            activate(state, model.key)
            decision.update(state='published', active=model.key, head=model.wire())
    if reason is not None:
        # A refusal leaves the active head, the local history slot and the
        # referral queue untouched.  The decision itself is remembered so a
        # retry returns the original outcome and later material conflicts are
        # still refused.
        decision.update(state='refused', reason=reason, active=previous_active, head=None,
                        qualification=checked, request=evidence)
    decision.update(release=release, evidence=evidence_digest)
    recorded = dict(recorded)
    recorded[release] = {'request': evidence, 'decision': decision}
    state['releases'] = recorded
    return decision


def read_release(state, body):
    release = _release_id(body)
    recorded = state.get('releases', {})
    if release not in recorded:
        raise ValueError('unknown release')
    return recorded[release]['decision']


def list_releases(state):
    rows = []
    for release in sorted(state.get('releases', {})):
        decision = state['releases'][release]['decision']
        rows.append({'release': release, 'state': decision['state'],
                     'reason': decision.get('reason'), 'head': decision.get('head'),
                     'candidate': decision['candidate'],
                     'active': (decision.get('head') or {}).get('head') == state.get('active')})
    return {'releases': rows}
