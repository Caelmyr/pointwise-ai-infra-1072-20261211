"""Dispatch calibration and physical inspection actions from one station."""
from ..checks import disagreement, joint_band, margins, qualify, smallest_tablet_image, station_clearance, tablet_preflight
from ..heads import accept_head_bundle, activate, add_head, cards, compare, exact, inventory, load_head, proof_of_card, read_head_bundle
from ..intake import Shipment, docket, get, pickup, revised
from ..ledger import check_links, durability, recent_actions, reviews_for, snapshot, station_board
from ..phasor import change_window, check_recorder, coherent_fit, compare_reports, detail, energy_bands, inspect, local_gain, predict_loss, residual_table
from ..radio import backlog, batch_screen, begin, compare_return, continue_conflict, double_read, proceed, reconcile, relay, review_scope, short, simulate, ticket
from ..release import list_releases, publish, read_release


class Desk:
    def __init__(self, book):
        self.book = book

    def act(self, command, body):
        if not isinstance(body, dict):
            raise ValueError('expected a command object')
        if command in STATIC:
            return STATIC[command](body)
        if command in READS:
            return READS[command](self.book.view(), body)
        if command in WRITES:
            with self.book.edit(command) as state:
                return WRITES[command](state, body)
        if command in JOURNAL:
            return JOURNAL[command](self.book, body)
        raise ValueError('unknown command')


def _register_review(book, body):
    result = reconcile(book.view(), body)
    return book.save_review(result)


def _activate_reviewed(state, body):
    model = load_head(state, get(body, 'head'))
    witnesses = get(body, 'witnesses')
    checked = qualify(model, witnesses)
    if checked['state'] != 'qualified':
        return {'active': state['active'], 'candidate': model.key,
                'state': 'qualification-refused', 'qualification': checked}
    activated = activate(state, model.key)
    return dict(activated, state='activated', qualification=checked)


STATIC = {
    'inspect': lambda b: {'files': inspect(get(b, 'shards'))},
    'local-fit': lambda b: {'gain': str(local_gain(get(b, 'shards')))},
    'coherent-fit': lambda b: coherent_fit(b['shards'], b['generation']),
    'file-detail': lambda b: detail(b['shards'], b['file'], b['generation']),
    'file-residuals': lambda b: residual_table(b['shards'], b['file'], b['generation'], b['limit']),
    'compare-recorders': lambda b: compare_reports(b['shards'], b['first'], b['second'], b['generation']),
    'recorder-check': lambda b: check_recorder(b['shards'], b['settings']),
    'recorder-drift': lambda b: change_window(b['shards'], b['former'], b['current']),
    'pickup': lambda b: pickup(b['shards'], b['captures'], b['generation']),
    'roster': lambda b: docket(b['reservations'], b['shards']),
    'recorder-influence': lambda b: predict_loss(b['shards'], b['file'], b['generation']),
    'energy-bands': lambda b: energy_bands(b['shards'], b['file'], b['generation'], b['cuts']),
    'station-clearance': lambda b: station_clearance(b['candidate'], b['stations']),
    'intake': lambda b: Shipment.load(b['shards']).receipt(),
    'generations': lambda b: Shipment.load(b['shards']).by_generation(),
    'capture': lambda b: Shipment.load(b['shards']).reading(b['capture']),
    'shipment-diff': lambda b: revised(b['previous'], b['current']),
    'qualify': lambda b: qualify(b['candidate'], b['witnesses']),
    'witness-range': lambda b: joint_band(b['witnesses']),
    'gain-margins': lambda b: margins(b['witnesses'], exact(b['gain'], 'gain', 0, 1)),
}
READS = {
    'status': lambda s, b: s,
    'short': short,
    'simulate': simulate,
    'screen-tray': batch_screen,
    'compare-tray': double_read,
    'tablet-preflight': tablet_preflight,
    'tablet-image': smallest_tablet_image,
    'head-cards': lambda s, b: cards(s, b['requests']),
    'verify-card': lambda s, b: proof_of_card(s, b['card']),
    'inventory': lambda s, b: inventory(s, b.get('generation')),
    'head-diff': lambda s, b: compare(s, b['from'], b['to']),
    'review-diff': lambda s, b: disagreement(load_head(s, b['from']), load_head(s, b['to']), b['witnesses']),
    'ticket': lambda s, b: ticket(s, b['clip']),
    'head-bundle': lambda s, b: read_head_bundle(s, b['heads']),
    'review-compare': compare_return,
    'review-queue': lambda s, b: review_scope(s, b.get('head'), b.get('first', 0), b.get('limit', 25)),
    'backlog': lambda s, b: backlog(s, b.get('head')),
    'release': read_release,
    'releases': lambda s, b: list_releases(s),
}
WRITES = {
    'import-head-bundle': lambda s, b: accept_head_bundle(s, b['bundle']),
    'install': add_head,
    'activate-reviewed': _activate_reviewed,
    'activate': lambda s, b: activate(s, b['head']),
    'publish': publish,
    'begin': begin,
    'continue': lambda s, b: proceed(s, b),
    'continue-conflict': continue_conflict,
    'relay': lambda s, b: relay(s),
}
JOURNAL = {
    'register-review': _register_review,
    'review': lambda log, b: log.individual_review(b['ticket']),
    'clip-reviews': lambda log, b: reviews_for(log, b['clip'], b.get('limit', 20)),
    'history': lambda log, b: log.history(b.get('cursor', 0), b.get('limit', 20)),
    'snapshot': lambda log, b: snapshot(log, b.get('through')),
    'audit-links': lambda log, b: check_links(log),
    'station-board': lambda log, b: station_board(log, b.get('limit', 25)),
    'clip-history': lambda log, b: recent_actions(log, b['clip'], b.get('limit', 20)),
    'durability': lambda log, b: durability(log),
}
COMMANDS = tuple(sorted(STATIC.keys() | READS.keys() | WRITES.keys() | JOURNAL.keys()))
