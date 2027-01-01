"""The rules of trade: what each vendor carries and refuses, and what no vendor takes."""
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cached_property

from medit import JsonRecord

from world import (
    ARMOR,
    COMPONENT,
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
    LOOSE_ITEM,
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
JUNK = 'ObjectTypeJunk'
MEDICAL_TOOL = 'ObjectTypeMedicalTool'
# The last FormIDs of a small plugin: the vendors' lists take those from the first up.
GOODS_KEYWORDS = {JUNK: 0xFFE, MEDICAL_TOOL: 0xFFF}
SHIPMENT = 'shipment'
COMPONENTS = 'Components'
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
    """A vendor as the patch writes them, with the reason where they keep their own list, or the name of the list whose refusals the patch adds to."""
    vendor: Vendor
    faction: JsonRecord | None
    refusals: JsonRecord | None
    refused: tuple[str, ...]
    kept: str = ''
    own_list: str = ''


@dataclass(frozen=True)
class Patched:
    """What the patch holds."""
    trades: tuple[Trade, ...]
    containers: tuple[JsonRecord, ...]
    lists: tuple[JsonRecord, ...]
    junk: tuple[JsonRecord, ...]
    other_misc: tuple[JsonRecord, ...]
    apparel: tuple[JsonRecord, ...]
    weapon_mods: tuple[JsonRecord, ...]
    settings: tuple[JsonRecord, ...]


def goods_keywords(config: Config) -> dict[str, str]:
    return {name: config.own_form_key(form_id) for name, form_id in GOODS_KEYWORDS.items()}


def _keywords(held: Copy) -> list[str]:
    return held.body.get(KEYWORDS) or []


def _with_keyword(held: Copy, keyword: str) -> Copy:
    return replace(held, body={**held.body, KEYWORDS: [*_keywords(held), keyword]})


def is_unmarked(armor: Copy) -> bool:
    """Whether the player can wear and trade it, and the game does not mark it as armor."""
    return (bool(armor.body.get('Name')) and NON_PLAYABLE not in (armor.body.get('MajorFlags') or []) and bool(armor.body.get(VALUE))
            and not {OBJECT_TYPE_ARMOR, POWER_ARMOR}.intersection(_keywords(armor)))


@dataclass(frozen=True)
class Market:
    """The world once its lists, prices and clothes are set, from which the vendors' stock is read."""
    world: World

    @cached_property
    def restocked(self) -> Mapping[str, Copy]:
        """Each leveled list and chest whose entries the data changes."""
        config, changed = self.world.config, {}
        for held in self.world.records.values():
            name = held.editor_id or ''
            removed, added = config.removed_entries.get(name, frozenset()), config.added_entries.get(name, ())
            if not (removed or added):
                continue
            gone = {each.form_key for each in self.world.records.values() if each.editor_id in removed}
            if held.record_type == LEVELED_LIST:
                changed[held.form_key] = replace(held, body={**held.body, ENTRIES: [entry for entry in held.body[ENTRIES] if entry[DATA][REFERENCE] not in gone]})
            elif held.record_type == CONTAINER:
                kept = [entry for entry in held.body[ITEMS] if entry[ITEM][ITEM] not in gone]
                changed[held.form_key] = replace(held, body={**held.body, ITEMS: [*kept, *(_entry(self.world.named(LEVELED_LIST, each), 1) for each in added)]})
        return changed

    @cached_property
    def apparel(self) -> Mapping[str, Copy]:
        """Each piece that the patch marks: as clothing or armor where the game marks it as neither, and as one that a restock keeps."""
        config = self.world.config
        kept = {self.world.named(ARMOR, name) for name in config.no_restock}
        found = {}
        for held in self.world.records.values():
            if held.record_type != ARMOR:
                continue
            if is_unmarked(held):
                is_armor = (held.body.get('ArmorRating') or 0) >= config.armor_rating
                found[held.form_key] = _with_keyword(held, OBJECT_TYPE_ARMOR if is_armor else config.own_form_key(CLOTHING_KEYWORD))
            if held.form_key in kept:
                found[held.form_key] = _with_keyword(found.get(held.form_key, held), self.world.named(KEYWORD, NO_RESTOCK))
        return found

    @cached_property
    def misc(self) -> Mapping[str, Copy]:
        """Each miscellaneous item that the patch changes: one no vendor takes, one only the dealers in its kind take, and one whose value the data sets."""
        values = {self.world.named(MISC, name): value for name, value in self.world.config.values.items()}
        loose_mod = self.world.named(KEYWORD, LOOSE_MOD)
        # The game leaves the keyword off some loose mods.
        loose_items = {held.body.get(LOOSE_ITEM) for held in self.world.records.values() if held.record_type == OBJECT_MOD}
        found = {}
        for held in self.world.records.values():
            if held.record_type != MISC or held.editor_id in self.world.config.never_junk or loose_mod in _keywords(held) or held.form_key in loose_items:
                continue
            is_set = held.form_key in values
            value = values.get(held.form_key, held.body.get(VALUE) or 0)
            # An item an author gave no value is a quest item or a script's own.
            if not is_set and value <= 0:
                continue
            priced = replace(held, body={**held.body, VALUE: value})
            kind = self._kind(priced)
            if kind is not None and kind not in _keywords(priced):
                found[held.form_key] = _with_keyword(priced, kind)
            elif is_set or kind == NO_SALE:
                found[held.form_key] = priced
        return found

    def _kind(self, held: Copy) -> str | None:
        """The keyword of what an item is, or None where every vendor takes it."""
        config = self.world.config
        if held.name in config.trade_items or SHIPMENT in (held.editor_id or '').casefold():
            return None
        medical = self.world.form_keys.get((COMPONENT, config.medical_component))
        gives = {part['Component'] for part in held.body.get(COMPONENTS) or []}
        if medical in gives:
            return goods_keywords(config)[MEDICAL_TOOL]
        return NO_SALE if held.body[VALUE] <= config.junk_value else goods_keywords(config)[JUNK]

    def goods(self, form_keys: Iterable[str]) -> frozenset[str]:
        """Every item the records give, through each leveled list."""
        found: set[str] = set()
        waiting, seen = list(form_keys), set()
        while waiting:
            form_key = waiting.pop()
            if form_key in seen:
                continue
            seen.add(form_key)
            held = self.restocked.get(form_key) or self.world.records.get(form_key)
            if held is not None and held.record_type == LEVELED_LIST:
                waiting.extend(entry[DATA][REFERENCE] for entry in held.body.get(ENTRIES) or [] if entry.get(DATA))
            else:
                found.add(form_key)
        return frozenset(found)

    def chests(self, vendor: Vendor) -> tuple[Copy, ...]:
        """Every container the vendor sells from."""
        linked = (self.world.named(CONTAINER, name) for name in self.world.config.also_sells_from.get(vendor.faction.editor_id or '', ()))
        return tuple(self.restocked.get(form_key) or self.world.records[form_key] for form_key in (vendor.container, *linked))

    def stock(self, vendor: Vendor) -> frozenset[str]:
        """Every item but caps that the vendor can sell."""
        return self.goods(item for chest in self.chests(vendor) for item in _items(chest)) - {CAPS}

    def keywords(self, stock: Iterable[str]) -> frozenset[str]:
        """The keywords of the kinds the vendor deals in. A few pieces of junk or a few medical tools make no dealer, and a dealer in junk deals in medical tools."""
        sold = (self.apparel.get(good) or self.misc.get(good) or self.world.records.get(good) for good in stock)
        counted = Counter(keyword for held in sold if held is not None for keyword in _keywords(held))
        own = goods_keywords(self.world.config)
        dealt = {own[name] for name, least in self.world.config.dealer_stock.items() if counted[own[name]] >= least}
        return frozenset(counted.keys() - own.values() | dealt | ({own[MEDICAL_TOOL]} if own[JUNK] in dealt else set()))


def _entry(form_key: str, count: int) -> JsonRecord:
    return {ITEM: {ITEM: form_key, 'Count': count}}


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
    caps = _entry(world.named(LEVELED_LIST, world.config.caps_list), world.config.caps_count)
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
    kinds = {**{name: world.named(KEYWORD, name) for name in world.config.categories}, CLOTHING: world.config.own_form_key(CLOTHING_KEYWORD),
             **goods_keywords(world.config)}
    sold = market.keywords(stock)
    refused = tuple(name for name, keyword in kinds.items() if keyword not in sold and name not in world.config.deals_in.get(editor_id, ()))
    own = world.records.get(faction.body.get(REFUSALS) or '')
    # A vendor cannot sell what they refuse.
    inherited = [refusal for refusal in (own.body.get(ITEMS) or [] if own is not None else []) if refusal not in sold | stock]
    shared = world.records[SHARED_REFUSALS].body[ITEMS]
    own_list = own.editor_id or '' if own is not None and not set(inherited) <= set(shared) else ''
    listed = [*shared, *inherited, *(kinds[name] for name in refused)]
    form_key = world.config.own_form_key(list_id)
    return Trade(vendor, {**faction.body, REFUSALS: form_key},
                 {'FormKey': form_key, 'EditorID': f'Barter_{editor_id}_Refuses', ITEMS: list(dict.fromkeys(listed))}, refused, own_list=own_list)


def plan(world: World) -> Patched:
    market = Market(world)
    no_sale = {form_key for form_key, held in market.misc.items() if NO_SALE in _keywords(held)}
    # A script fills the others, so the patch leaves them to it.
    chests = {chest.form_key: chest for vendor in world.vendors for chest in market.chests(vendor) if chest.body.get(ITEMS)}
    settings = (world.records[world.named(SETTING, name)].body | {DATA: value} for name, value in world.config.settings.items())
    return Patched(trades=tuple(_trade(market, vendor, FIRST_LIST + index) for index, vendor in enumerate(world.vendors)),
                   containers=tuple(_container(market, chests[form_key]) for form_key in sorted(chests)),
                   lists=tuple(held.body for held in market.restocked.values() if held.record_type == LEVELED_LIST),
                   junk=tuple(held.body for form_key, held in market.misc.items() if form_key in no_sale),
                   other_misc=tuple(held.body for form_key, held in market.misc.items() if form_key not in no_sale),
                   apparel=tuple(held.body for held in market.apparel.values()),
                   weapon_mods=tuple(_weapon_mods(world, name) for name in world.config.weapon_mods), settings=tuple(settings))


def new_records(patched: Patched, config: Config) -> Iterator[tuple[str, JsonRecord]]:
    for name, form_id in {CLOTHING: CLOTHING_KEYWORD, **GOODS_KEYWORDS}.items():
        yield KEYWORD, {'FormKey': config.own_form_key(form_id), 'EditorID': name}
    yield from ((FORM_LIST, trade.refusals) for trade in patched.trades if trade.refusals is not None)
