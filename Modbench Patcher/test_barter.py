from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from barter import (
    CAPS,
    NO_SALE,
    OBJECT_TYPE_ARMOR,
    SHARED_REFUSALS,
    Patched,
    Trade,
    new_records,
    plan,
)
from world import Config, Copy, Records, World, load, resolve

FOOD, WEAPON, LOOSE_MOD = 'food', 'weapon', 'loose_mod'
CLOTHING_KEYWORD = '000800:Patch.esp'
RESTOCK = {'Name': 'TimedVendorRestock'}
RULES = Config(plugin='Patch.esp', mod='Patch', built_later=(), categories=('ObjectTypeFood', 'ObjectTypeWeapon'), junk_value=8, never_junk=frozenset({'BobbyPin'}), no_restock=(), weapon_mods=(), caps_list='LL_Caps_Change', caps_count=5,
               deals_in={}, also_sells_from={}, removed_entries={}, settings={}, values={})


def record(record_type: str, form_key: str, load_order: int = 0, editor_id: str | None = None, **body: Any) -> Copy:
    return Copy(form_key, record_type, load_order, editor_id or form_key, {'FormKey': form_key, 'EditorID': editor_id or form_key, **body})


def leveled(form_key: str, *references: str) -> Copy:
    return record('lvli', form_key, Entries=[{'Data': {'Reference': reference}} for reference in references])


def container(form_key: str, items: Sequence[str], **body: Any) -> Copy:
    return record('cont', form_key, Items=[{'Item': {'Item': item, 'Count': 1}} for item in items], Flags=['Respawns'], **body)


def faction(form_key: str = 'vendor', refuses_listed: bool = True, **body: Any) -> Copy:
    return record('fact', form_key, Flags=['Vendor'], MerchantContainer='reference', VendorValues={'BuySellEverythingNotInList': refuses_listed}, **body)


BASE = (
    record('kywd', FOOD, editor_id='ObjectTypeFood'), record('kywd', WEAPON, editor_id='ObjectTypeWeapon'),
    record('kywd', LOOSE_MOD, editor_id='ObjectTypeLooseMod'), record('kywd', 'keep', editor_id='Barter_NoRestock'), record('flst', SHARED_REFUSALS, Items=[NO_SALE, 'keys']),
    record('cont', 'template', editor_id='DynamicRestock_Template', VirtualMachineAdapter={'Scripts': [RESTOCK]}),
    record('misc', CAPS, editor_id='Caps001', Value=1), record('misc', 'pin', editor_id='BobbyPin', Value=1),
    leveled('LL_Caps_Change', CAPS), record('alch', 'stew', Keywords=[FOOD]), record('weap', 'pistol', Keywords=[WEAPON]),
    record('misc', 'cup', Value=2),
)


def world(*records: Copy, placed: Mapping[str, str] | None = None, **rules: Any) -> World:
    return resolve(Records((*BASE, *records), (), placed or {'reference': 'chest'}), Config(**{**vars(RULES), **rules}))


def only_trade(patched: Patched) -> Trade:
    [trade] = patched.trades
    return trade


def test_a_vendor_refuses_each_kind_their_stock_does_not_hold() -> None:
    trade = only_trade(plan(world(faction(), container('chest', ['pantry']), leveled('pantry', 'shelf'), leveled('shelf', 'stew'))))
    assert trade.refused == ('ObjectTypeWeapon', 'ObjectTypeClothing')
    assert trade.refusals is not None and trade.refusals['Items'] == [NO_SALE, 'keys', WEAPON, CLOTHING_KEYWORD]
    assert trade.faction is not None and trade.faction['VendorBuySellList'] == trade.refusals['FormKey']


def test_a_vendor_who_stocks_clothes_deals_in_clothes() -> None:
    trade = only_trade(plan(world(faction(), container('chest', ['dress']), record('armo', 'dress', Name='Dress', Value=10))))
    assert 'ObjectTypeClothing' not in trade.refused


def test_a_vendor_keeps_what_their_own_list_refuses() -> None:
    trade = only_trade(plan(world(faction(VendorBuySellList='own'), container('chest', ['stew']), record('flst', 'own', Items=['toys']))))
    assert trade.refusals is not None and 'toys' in trade.refusals['Items']


def test_the_data_lets_a_vendor_deal_in_what_their_stock_does_not_hold() -> None:
    trade = only_trade(plan(world(faction(), container('chest', ['stew']), deals_in={'vendor': frozenset({'ObjectTypeWeapon'})})))
    assert 'ObjectTypeWeapon' not in trade.refused


def test_a_settlement_shop_deals_in_what_its_linked_chests_hold_and_the_script_restocks_them() -> None:
    held = world(faction(), record('cont', 'chest'), container('linked', ['pistol']), also_sells_from={'vendor': ('linked',)})
    assert only_trade(plan(held)).refused == ('ObjectTypeFood', 'ObjectTypeClothing')
    [chest] = plan(held).containers
    assert (chest['FormKey'], chest['VirtualMachineAdapter']['Scripts']) == ('linked', [RESTOCK])


@pytest.mark.parametrize('held', [
    world(faction(refuses_listed=False), container('chest', ['stew'])),
    world(faction(), record('cont', 'chest')),
])
def test_a_vendor_with_an_allow_list_or_an_unknown_stock_keeps_their_list(held: World) -> None:
    trade = only_trade(plan(held))
    assert (trade.faction, trade.refusals, bool(trade.kept)) == (None, None, True)


def test_a_vendor_carries_few_caps_in_place_of_their_caps_lists_and_keeps_the_rest() -> None:
    [chest] = plan(world(faction(), container('chest', ['purse', 'mixed', 'stew']), leveled('purse', CAPS), leveled('mixed', CAPS, 'cup'))).containers
    assert [(entry['Item']['Item'], entry['Item']['Count']) for entry in chest['Items']] == [('mixed', 1), ('stew', 1), ('LL_Caps_Change', 5)]


def test_the_script_restocks_a_vendor_in_place_of_the_game_and_keeps_their_own_scripts() -> None:
    own = {'Name': 'lock'}
    [chest] = plan(world(faction(), container('chest', ['stew'], VirtualMachineAdapter={'Scripts': [own]}))).containers
    assert 'Flags' not in chest
    assert chest['VirtualMachineAdapter']['Scripts'] == [own, RESTOCK]


def test_no_vendor_takes_junk() -> None:
    patched = plan(world(record('misc', 'cigarettes', Value=12), record('misc', 'quest_item'), record('misc', 'scope', Value=5, Keywords=[LOOSE_MOD]),
                         never_junk=frozenset({'BobbyPin', 'Caps001'})))
    assert [(body['FormKey'], body['Keywords']) for body in patched.junk] == [('cup', [NO_SALE])]


def test_the_data_makes_an_item_worthless_and_no_vendor_takes_it() -> None:
    [money] = [body for body in plan(world(record('misc', 'money', Value=20), values={'money': 0})).junk if body['FormKey'] == 'money']
    assert (money['Value'], money['Keywords']) == (0, [NO_SALE])


def test_armor_is_no_clothing() -> None:
    patched = plan(world(record('armo', 'dress', Name='Dress', Value=10), record('armo', 'plate', Name='Plate', Value=10, Keywords=[OBJECT_TYPE_ARMOR]),
                         record('armo', 'skin', Name='Skin', Value=10, MajorFlags=['NonPlayable'])))
    assert [body['FormKey'] for body in patched.clothing] == ['dress']


def test_a_restock_keeps_the_armor_the_data_names_which_stays_clothing() -> None:
    patched = plan(world(record('armo', 'hat', Name='Hat', Value=10, Keywords=['own']), no_restock=('hat',)))
    assert [(body['FormKey'], body['Keywords']) for body in patched.no_restock] == [('hat', ['own', CLOTHING_KEYWORD, 'keep'])]
    assert patched.clothing == ()


def test_an_aspirational_weapon_gets_the_weapon_mod_in_place_of_the_armor_mod() -> None:
    patched = plan(world(record('omod', 'for_armor', editor_id='mod_Aspiration_Armor_IncreasedCostHeavy'),
                         record('omod', 'for_weapon', editor_id='mod_Aspiration_Weapon_IncreasedCost_10'),
                         record('flst', 'mods', Items=['stagger', 'for_armor']), weapon_mods=('mods',)))
    assert [body['Items'] for body in patched.weapon_mods] == [['stagger', 'for_weapon']]


def test_doctors_lose_the_chems_the_data_removes_and_so_refuse_them() -> None:
    held = world(faction(), container('chest', ['doctor']), leveled('doctor', 'chems', 'stew'), leveled('chems', 'pistol'),
                 removed_entries={'doctor': frozenset({'chems'})})
    assert 'ObjectTypeWeapon' in only_trade(plan(held)).refused
    assert [entry['Data']['Reference'] for entry in plan(held).lists[0]['Entries']] == ['stew']


def test_the_winning_copy_is_the_latest() -> None:
    held = world(faction(), container('chest', ['stew']), record('cont', 'chest', 5, Items=[{'Item': {'Item': 'pistol', 'Count': 1}}]))
    assert only_trade(plan(held)).refused == ('ObjectTypeFood', 'ObjectTypeClothing')


def test_a_vendor_a_chest_or_a_list_that_the_load_order_lacks_is_left_out_and_named() -> None:
    held = world(faction(), container('chest', ['stew']), container('linked', ['pistol']), deals_in={'other vendor': frozenset()},
                 also_sells_from={'vendor': ('linked', 'other chest')}, removed_entries={'other list': frozenset({'chems'})}, no_restock=('other hat',), weapon_mods=('other mods',))
    assert held.absent == ('chems', 'other chest', 'other hat', 'other list', 'other mods', 'other vendor')
    assert only_trade(plan(held)).refused == ('ObjectTypeClothing',)


def test_an_item_in_the_data_that_no_record_holds_fails() -> None:
    with pytest.raises(ValueError, match='EditorID typo'):
        plan(world(values={'typo': 0}))


def test_each_new_record_has_its_own_form_key() -> None:
    patched = plan(world(faction(), faction('other'), container('chest', ['stew'])))
    form_keys = [body['FormKey'] for _, body in new_records(patched, RULES)]
    assert len(form_keys) == len(set(form_keys)) == 3


def test_a_file_of_changes_adds_to_the_tables_and_replaces_the_rest(tmp_path: Path) -> None:
    changes = tmp_path / 'changes.toml'
    changes.write_text('junk_value = 3\n[patch]\nplugin = "Mine.esp"\n[settings]\nfBarterMax = 2.0\n', encoding='utf-8')
    changed, shipped = load(changes), load()
    assert (changed.junk_value, changed.plugin, changed.mod) == (3, 'Mine.esp', shipped.mod)
    assert changed.settings == {**shipped.settings, 'fBarterMax': 2.0}


def test_a_change_to_what_the_data_lacks_fails(tmp_path: Path) -> None:
    changes = tmp_path / 'changes.toml'
    changes.write_text('junk = 3\n', encoding='utf-8')
    with pytest.raises(ValueError, match='no junk to change'):
        load(changes)
