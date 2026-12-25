"""The rules of trade: what each vendor carries and refuses, and what no vendor takes."""
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cached_property

from medit import JsonRecord

from world import (
    ARMOR,
    CONTAINER,
    DATA,
    ENTRIES,
    FLAGS,
    FORM_LIST,
    ITEM,
    ITEMS,
    KEYWORD,
    KEYWORDS,
    LEVELED_LIST,
    MISC,
    OBJECT_MOD,
    REFERENCE,
    RESTOCK_TEMPLATE,
    SETTING,
    Config,
    Copy,
    Vendor,
    World,
)

CAPS = '00000F:Fallout4.esm'
NO_SALE = '022CE4:Fallout4.esm'
# The game's list of what vendors refuse, which most of them share.
SHARED_REFUSALS = '022CE5:Fallout4.esm'
OBJECT_TYPE_ARMOR = '0F4AE9:Fallout4.esm'
POWER_ARMOR = '04D8A1:Fallout4.esm'
LOOSE_MOD = 'ObjectTypeLooseMod'
CLOTHING = 'ObjectTypeClothing'
CLOTHING_KEYWORD = 0x800
NO_RESTOCK = 'Barter_NoRestock'
ARMOR_ASPIRATION = 'mod_Aspiration_Armor_'
WEAPON_ASPIRATION = 'mod_Aspiration_Weapon_IncreasedCost_10'
FIRST_LIST = 0x801
VENDOR_VALUES = 'VendorValues'
REFUSES_WHAT_IS_LISTED = 'BuySellEverythingNotInList'
REFUSALS = 'VendorBuySellList'
SCRIPTS = 'Scripts'
SCRIPT_ADAPTER = 'VirtualMachineAdapter'
RESPAWNS = 'Respawns'
NON_PLAYABLE = 'NonPlayable'
VALUE = 'Value'
ALLOW_LIST = 'an allow list of their own'
UNKNOWN_STOCK = 'a container that a script fills'


@dataclass(frozen=True)
class Trade:
    """A vendor as the patch writes them, with the reason where they keep their own list."""
    vendor: Vendor
    faction: JsonRecord | None
    refusals: JsonRecord | None
    refused: tuple[str, ...]
    kept: str = ''


@dataclass(frozen=True)
class Patched:
    """What the patch holds."""
    trades: tuple[Trade, ...]
    containers: tuple[JsonRecord, ...]
    lists: tuple[JsonRecord, ...]
    junk: tuple[JsonRecord, ...]
    clothing: tuple[JsonRecord, ...]
    no_restock: tuple[JsonRecord, ...]
    weapon_mods: tuple[JsonRecord, ...]
    settings: tuple[JsonRecord, ...]


def _keywords(held: Copy) -> list[str]:
    return held.body.get(KEYWORDS) or []


def _with_keyword(held: Copy, keyword: str) -> Copy:
    return replace(held, body={**held.body, KEYWORDS: [*_keywords(held), keyword]})


def is_clothing(armor: Copy) -> bool:
    return (bool(armor.body.get('Name')) and NON_PLAYABLE not in (armor.body.get('MajorFlags') or []) and bool(armor.body.get(VALUE))
            and not {OBJECT_TYPE_ARMOR, POWER_ARMOR}.intersection(_keywords(armor)))


@dataclass(frozen=True)
class Market:
    """The world once its lists, prices and clothes are set, from which the vendors' stock is read."""
    world: World

    @cached_property
    def lists(self) -> Mapping[str, Copy]:
        """Each leveled list that loses the entries the data removes."""
        edited = {}
        for name, removed in self.world.config.removed_entries.items():
            held = self.world.records[self.world.named(LEVELED_LIST, name)]
            gone = {self.world.named(LEVELED_LIST, each) for each in removed}
            entries = [entry for entry in held.body[ENTRIES] if entry[DATA][REFERENCE] not in gone]
            edited[held.form_key] = replace(held, body={**held.body, ENTRIES: entries})
        return edited

    @cached_property
    def clothing(self) -> Mapping[str, Copy]:
        return {held.form_key: _with_keyword(held, self.world.config.own_form_key(CLOTHING_KEYWORD)) for held in self.world.records.values() if held.record_type == ARMOR and is_clothing(held)}

    @cached_property
    def no_restock(self) -> Mapping[str, Copy]:
        """Each armor that the data keeps from a restock."""
        keyword = self.world.named(KEYWORD, NO_RESTOCK)
        named = (self.world.named(ARMOR, name) for name in self.world.config.no_restock)
        return {form_key: _with_keyword(self.clothing.get(form_key) or self.world.records[form_key], keyword) for form_key in named}

    @cached_property
    def junk(self) -> Mapping[str, Copy]:
        """Each miscellaneous item that no vendor takes, and each one whose value the data sets."""
        values = {self.world.named(MISC, name): value for name, value in self.world.config.values.items()}
        never = {self.world.named(MISC, name) for name in self.world.config.never_junk}
        loose_mod = self.world.named(KEYWORD, LOOSE_MOD)
        found = {}
        for held in self.world.records.values():
            if held.record_type != MISC or held.form_key in never or loose_mod in _keywords(held):
                continue
            is_set = held.form_key in values
            value = values.get(held.form_key, held.body.get(VALUE) or 0)
            # An item an author gave no value is a quest item or a script's own.
            if (is_set or value > 0) and value <= self.world.config.junk_value:
                priced = replace(held, body={**held.body, VALUE: value})
                found[held.form_key] = priced if NO_SALE in _keywords(priced) else _with_keyword(priced, NO_SALE)
        return found

    def goods(self, form_keys: Iterable[str]) -> frozenset[str]:
        """Every item the records give, through each leveled list."""
        found: set[str] = set()
        waiting, seen = list(form_keys), set()
        while waiting:
            form_key = waiting.pop()
            if form_key in seen:
                continue
            seen.add(form_key)
            held = self.lists.get(form_key) or self.world.records.get(form_key)
            if held is not None and held.record_type == LEVELED_LIST:
                waiting.extend(entry[DATA][REFERENCE] for entry in held.body.get(ENTRIES) or [] if entry.get(DATA))
            else:
                found.add(form_key)
        return frozenset(found)

    def chests(self, vendor: Vendor) -> tuple[str, ...]:
        """Every container the vendor sells from."""
        return vendor.container, *(self.world.named(CONTAINER, name) for name in self.world.config.also_sells_from.get(vendor.faction.editor_id or '', ()))

    def stock(self, vendor: Vendor) -> frozenset[str]:
        """Every item but caps that the vendor can sell."""
        return self.goods(item for form_key in self.chests(vendor) for item in _items(self.world.records[form_key])) - {CAPS}

    def keywords(self, stock: Iterable[str]) -> frozenset[str]:
        sold = (self.clothing.get(good) or self.world.records.get(good) for good in stock)
        return frozenset(keyword for held in sold if held is not None for keyword in _keywords(held))


def _items(container: Copy) -> Iterator[str]:
    return (entry[ITEM][ITEM] for entry in container.body.get(ITEMS) or [])


def _weapon_mods(world: World, name: str) -> JsonRecord:
    """The mods list with the weapon's aspirational mod in place of the armor's."""
    held = world.records[world.named(FORM_LIST, name)].body
    armor = {form_key for (record_type, editor_id), form_key in world.form_keys.items() if record_type == OBJECT_MOD and ARMOR_ASPIRATION in editor_id}
    return {**held, ITEMS: [world.named(OBJECT_MOD, WEAPON_ASPIRATION) if mod in armor else mod for mod in held[ITEMS]]}


def _container(market: Market, container: Copy) -> JsonRecord:
    """The container with few caps, and restocked by the script in place of the game."""
    world = market.world
    kept = [entry for entry in container.body.get(ITEMS) or [] if market.goods([entry[ITEM][ITEM]]) != {CAPS}]
    caps = {ITEM: {ITEM: world.named(LEVELED_LIST, world.config.caps_list), 'Count': world.config.caps_count}}
    adapter = container.body.get(SCRIPT_ADAPTER) or {}
    restock = world.records[world.named(CONTAINER, RESTOCK_TEMPLATE)].body[SCRIPT_ADAPTER][SCRIPTS]
    flags = [flag for flag in container.body.get(FLAGS) or [] if flag != RESPAWNS]
    body = {field: value for field, value in container.body.items() if field != FLAGS}
    # Modbench refuses a body with an empty list where the game's plugins hold no field.
    return {**body, **({FLAGS: flags} if flags else {}), ITEMS: [*kept, caps],
            SCRIPT_ADAPTER: {**adapter, SCRIPTS: [*(adapter.get(SCRIPTS) or []), *restock]}}


def _trade(market: Market, vendor: Vendor, list_id: int) -> Trade:
    world, faction = market.world, vendor.faction
    if not (faction.body.get(VENDOR_VALUES) or {}).get(REFUSES_WHAT_IS_LISTED):
        return Trade(vendor, None, None, (), ALLOW_LIST)
    if not (stock := market.stock(vendor)):
        return Trade(vendor, None, None, (), UNKNOWN_STOCK)
    editor_id = faction.editor_id or ''
    kinds = {**{name: world.named(KEYWORD, name) for name in world.config.categories}, CLOTHING: world.config.own_form_key(CLOTHING_KEYWORD)}
    sold = market.keywords(stock)
    refused = tuple(name for name, keyword in kinds.items() if keyword not in sold and name not in world.config.deals_in.get(editor_id, ()))
    own = world.records.get(faction.body.get(REFUSALS) or '')
    listed = [*world.records[SHARED_REFUSALS].body[ITEMS], *((own.body.get(ITEMS) or []) if own is not None else []), *(kinds[name] for name in refused)]
    form_key = world.config.own_form_key(list_id)
    return Trade(vendor, {**faction.body, REFUSALS: form_key},
                 {'FormKey': form_key, 'EditorID': f'Barter_{editor_id}_Refuses', ITEMS: list(dict.fromkeys(listed))}, refused)


def plan(world: World) -> Patched:
    market = Market(world)
    # A script fills the others, so the patch leaves them to it.
    containers = sorted({chest for vendor in world.vendors for chest in market.chests(vendor) if world.records[chest].body.get(ITEMS)})
    settings = (world.records[world.named(SETTING, name)].body | {DATA: value} for name, value in world.config.settings.items())
    return Patched(tuple(_trade(market, vendor, FIRST_LIST + index) for index, vendor in enumerate(world.vendors)),
                   tuple(_container(market, world.records[form_key]) for form_key in containers),
                   tuple(held.body for held in market.lists.values()), tuple(held.body for held in market.junk.values()),
                   tuple(held.body for form_key, held in market.clothing.items() if form_key not in market.no_restock),
                   tuple(held.body for held in market.no_restock.values()), tuple(_weapon_mods(world, name) for name in world.config.weapon_mods),
                   tuple(settings))


def new_records(patched: Patched, config: Config) -> Iterator[tuple[str, JsonRecord]]:
    yield KEYWORD, {'FormKey': config.own_form_key(CLOTHING_KEYWORD), 'EditorID': CLOTHING}
    yield from ((FORM_LIST, trade.refusals) for trade in patched.trades if trade.refusals is not None)
