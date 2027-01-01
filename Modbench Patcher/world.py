"""The load order as the rules read it: each vendor, their stock, and the items they may trade in.

fetch reads the load order; resolve, which is pure, makes the world from what fetch read."""
import json
import tomllib
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import medit
from medit import JsonRecord

# A record's body, a JsonRecord, is Mutagen's JSON, its shape unverified here: a field every record of its type holds is indexed, so its absence fails
# loudly, and any other is read with get and its default.

DEFAULTS = Path(__file__).with_name('barter.toml')
RESTOCK_TEMPLATE = 'DynamicRestock_Template'
FACTION = 'fact'
CONTAINER = 'cont'
LEVELED_LIST = 'lvli'
FORM_LIST = 'flst'
MISC = 'misc'
ARMOR = 'armo'
SETTING = 'gmst'
KEYWORD = 'kywd'
OBJECT_MOD = 'omod'
COMPONENT = 'cmpo'
WHOLE_TYPES = (FACTION, CONTAINER, LEVELED_LIST, FORM_LIST, MISC, ARMOR, SETTING, KEYWORD, COMPONENT)
OTHER_ITEM_TYPES = ('weap', 'ammo', 'alch', 'book', 'keym', OBJECT_MOD)
KEYWORDS = 'Keywords'
LOOSE_ITEM = 'LooseMod'
ENTRIES = 'Entries'
DATA = 'Data'
REFERENCE = 'Reference'
ITEMS = 'Items'
ITEM = 'Item'
FLAGS = 'Flags'
MERCHANT_CONTAINER = 'MerchantContainer'
VENDOR = 'Vendor'


@dataclass(frozen=True)
class Copy:
    """One plugin's copy of a record."""
    form_key: str
    record_type: str
    load_order: int
    editor_id: str | None
    body: JsonRecord

    @property
    def name(self) -> str:
        """The name in lower case, in English where the record holds several."""
        held = self.body.get('Name') or ''
        if isinstance(held, dict):
            held = held.get('Value') or next((text['String'] for text in held.get('Values') or [] if text['Language'] == 'English'), '')
        return held.casefold()


@dataclass(frozen=True)
class Records:
    """What fetch reads: each copy of every record of the types the rules reach, the keywords of each copy of any other item, with the loose item of each
    object mod, and the container that each merchant container reference places."""
    copies: tuple[Copy, ...]
    item_keywords: tuple[Copy, ...]
    placed: Mapping[str, str]


@dataclass(frozen=True)
class Config:
    plugin: str
    mod: str
    built_later: tuple[str, ...]
    categories: tuple[str, ...]
    junk_value: int
    never_junk: frozenset[str]
    trade_items: frozenset[str]
    medical_component: str
    dealer_stock: Mapping[str, int]
    armor_rating: int
    no_restock: tuple[str, ...]
    weapon_mods: tuple[str, ...]
    caps_list: str
    caps_count: int
    deals_in: Mapping[str, frozenset[str]]
    also_sells_from: Mapping[str, tuple[str, ...]]
    removed_entries: Mapping[str, frozenset[str]]
    added_entries: Mapping[str, tuple[str, ...]]
    settings: Mapping[str, float]
    values: Mapping[str, int]

    def own_form_key(self, form_id: int) -> str:
        """The FormKey of a new record of the patch."""
        return f'{form_id:06X}:{self.plugin}'


@dataclass(frozen=True)
class Vendor:
    """A vendor faction, and the container it sells from."""
    faction: Copy
    container: str


@dataclass(frozen=True)
class World:
    """Each record's winning copy, by FormKey."""
    records: Mapping[str, Copy]
    vendors: tuple[Vendor, ...]
    config: Config
    form_keys: Mapping[tuple[str, str], str]
    absent: tuple[str, ...]

    def named(self, record_type: str, editor_id: str) -> str:
        """The FormKey of the record that holds the EditorID."""
        if (form_key := self.form_keys.get((record_type, editor_id))) is None:
            raise ValueError(f'No {record_type} record has the EditorID {editor_id}.')
        return form_key


def _is_names(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value)


def _is_whole(value: object) -> bool:
    # Python counts true as an int.
    return type(value) is int


def _is_number(value: object) -> bool:
    return _is_whole(value) or isinstance(value, float)


# The tables that take any name, with what each holds for it.
OPEN_TABLES: Mapping[str, Callable[[object], bool]] = {
    'deals_in': _is_names, 'also_sells_from': _is_names, 'removed_entries': _is_names, 'added_entries': _is_names, 'settings': _is_number, 'values': _is_whole}


def _fits(shipped: object, value: object) -> bool:
    return _is_names(value) if isinstance(shipped, list) else type(value) is type(shipped)


def _changed(name: str, shipped: Any, value: Any) -> Any:
    """What the data holds under a name, once a file changes it."""
    if not _fits(shipped, value):
        raise ValueError(f'{name} cannot be {value!r}.')
    if not isinstance(shipped, dict):
        return value
    for key, held in value.items():
        if name not in OPEN_TABLES and key not in shipped:
            raise ValueError(f'The patcher has no {name}.{key} to change.')
        if not (OPEN_TABLES[name](held) if name in OPEN_TABLES else _fits(shipped[key], held)):
            raise ValueError(f'{name}.{key} cannot be {held!r}.')
    return shipped | value


def load(changes: Path | None = None) -> Config:
    """The patcher's own data, with the changes a file makes to it."""
    data = tomllib.loads(DEFAULTS.read_text(encoding='utf-8'))
    changed = tomllib.loads(changes.read_text(encoding='utf-8')) if changes is not None else {}
    if unknown := changed.keys() - data.keys():
        raise ValueError(f'The patcher has no {", ".join(sorted(unknown))} to change.')
    data |= {name: _changed(name, data[name], value) for name, value in changed.items()}
    return Config(plugin=data['patch']['plugin'], mod=data['patch']['mod'], built_later=tuple(data['patch']['built_later']),
                  categories=tuple(data['categories']), junk_value=data['junk_value'], never_junk=frozenset(data['never_junk']),
                  trade_items=frozenset(name.casefold() for name in data['trade_items']), medical_component=data['medical_component'],
                  dealer_stock=data['dealer_stock'],
                  armor_rating=data['armor_rating'], no_restock=tuple(data['no_restock']), weapon_mods=tuple(data['weapon_mods']),
                  caps_list=data['caps']['list'], caps_count=data['caps']['count'],
                  deals_in={name: frozenset(kinds) for name, kinds in data['deals_in'].items()},
                  also_sells_from={name: tuple(containers) for name, containers in data['also_sells_from'].items()},
                  removed_entries={name: frozenset(entries) for name, entries in data['removed_entries'].items()},
                  added_entries={name: tuple(lists) for name, lists in data['added_entries'].items()},
                  settings=data['settings'], values=data['values'])


def _listed(texts: Iterable[str]) -> str:
    return ', '.join("'" + text.replace("'", "''") + "'" for text in texts)


def _copies(columns: str, types: Collection[str], without: Collection[str]) -> tuple[Copy, ...]:
    return tuple(Copy(row['form_key'], row['record_type'], row['load_order_idx'], row['editor_id'], json.loads(row['body'])) for row in medit.select(
        f'SELECT form_key, record_type, load_order_idx, editor_id, {columns} FROM records '
        f'WHERE is_active AND plugin NOT IN ({_listed(without)}) AND record_type IN ({_listed(types)})'))


def fetch(without: Collection[str]) -> Records:
    """Reads the active load order without the plugins named."""
    copies = _copies('body', WHOLE_TYPES, without)
    item_keywords = _copies(f"json_object('{KEYWORDS}', json_extract(body, '$.{KEYWORDS}'), '{LOOSE_ITEM}', json_extract(body, '$.{LOOSE_ITEM}'))::VARCHAR AS body", OTHER_ITEM_TYPES, without)
    references = {held.body[MERCHANT_CONTAINER] for held in copies if held.record_type == FACTION and held.body.get(MERCHANT_CONTAINER)}
    placed = {row['form_key']: row['base'] for row in medit.select(
        f'SELECT form_key, base FROM records WHERE is_active AND is_winner AND form_key IN ({_listed(sorted(references))})')}
    return Records(copies, item_keywords, placed)


def _present(config: Config, vendors: Collection[Vendor], form_keys: Collection[tuple[str, str]], misc_names: Collection[str]) -> tuple[Config, tuple[str, ...]]:
    """The data without the names that the load order lacks, and those names."""
    editor_ids = {editor_id for _, editor_id in form_keys}
    chests = {name for names in (*config.also_sells_from.values(), config.added_entries) for name in names if (CONTAINER, name) not in form_keys}
    items = {name for name in config.never_junk if (MISC, name) not in form_keys} | (config.trade_items - set(misc_names))
    components = {config.medical_component} if (COMPONENT, config.medical_component) not in form_keys else set()
    entries = {name for held, removed in config.removed_entries.items() for name in (held, *removed)} - editor_ids
    factions = (config.deals_in.keys() | config.also_sells_from.keys()) - {vendor.faction.editor_id for vendor in vendors}
    return replace(config, also_sells_from={faction: tuple(name for name in names if name not in chests) for faction, names in config.also_sells_from.items()}), tuple(
        sorted(chests | items | components | entries | factions))


def resolve(records: Records, config: Config) -> World:
    winners = {held.form_key: held for held in sorted((*records.copies, *records.item_keywords), key=lambda held: held.load_order)}
    sells_from = {held.form_key: records.placed.get(held.body.get(MERCHANT_CONTAINER) or '') for held in winners.values()
                  if held.record_type == FACTION and VENDOR in (held.body.get(FLAGS) or [])}
    vendors = tuple(Vendor(winners[faction], container) for faction, container in sorted(sells_from.items()) if container is not None and container in winners)
    form_keys = {(held.record_type, held.editor_id): held.form_key for held in winners.values() if held.editor_id}
    present, absent = _present(config, vendors, form_keys, {held.name for held in winners.values() if held.record_type == MISC})
    return World(winners, vendors, present, form_keys, absent)
