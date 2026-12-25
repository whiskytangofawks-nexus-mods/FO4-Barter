"""Makes the patch that sets every vendor in the load order to the rules of trade. Argument: a file of changes to barter.toml, if any."""
import logging
import sys
from pathlib import Path

import medit

from barter import Patched, Trade, new_records, plan
from world import World, fetch, load, resolve

REPORT = 'report.txt'

log = logging.getLogger('barter')


def _name(body: medit.JsonRecord) -> str:
    return body.get('EditorID') or body['FormKey']


def _row(trade: Trade, world: World) -> str:
    refused = f'keeps {trade.kept}' if trade.kept else ' '.join(trade.refused)
    return '\t'.join([trade.vendor.faction.editor_id or '', world.records[trade.vendor.container].editor_id or '', refused])


def report(patched: Patched, world: World) -> list[str]:
    return ['# Each vendor: their faction, the container they sell from, and the kinds of item they refuse', 'faction\tcontainer\trefuses',
            *sorted(_row(trade, world) for trade in patched.trades),
            '', '# The junk no vendor takes', *sorted(_name(body) for body in patched.junk),
            '', '# The names in the data that the load order lacks', *world.absent,
            '', '# The clothing', *sorted(_name(body) for body in patched.clothing)]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    changes = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    config = load(changes)
    world = resolve(fetch((config.plugin, *config.built_later)), config)
    patched = plan(world)
    records = [*(trade.faction for trade in patched.trades if trade.faction is not None), *patched.containers, *patched.lists, *patched.junk,
               *patched.clothing, *patched.no_restock, *patched.weapon_mods, *patched.settings, *(medit.NewRecord(record_type, body) for record_type, body in new_records(patched, config))]
    plugin = medit.make_patch_plugin(config.plugin, config.mod, records, flags=['Small'], replace=True)
    for diagnostic in plugin.diagnostics:
        log.warning('%s: %s', diagnostic.form_key, diagnostic.message)
    # The patcher's own folder is a mod's, so only a run with changes leaves its report, beside them.
    if changes is not None:
        changes.with_name(REPORT).write_text('\n'.join(report(patched, world)) + '\n', encoding='utf-8')
    log.info('%d vendors, %d containers, %d junk items, %d clothes', len(patched.trades), len(patched.containers), len(patched.junk), len(patched.clothing))


if __name__ == '__main__':
    main()
