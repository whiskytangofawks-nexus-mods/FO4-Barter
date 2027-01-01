from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from barter import (
    CAPS,
    NO_SALE,
    OBJECT_TYPE_ARMOR,
    POWER_ARMOR,
    SHARED_REFUSALS,
    UNKNOWN_STOCK,
    Patched,
    Trade,
    new_records,
    plan,
)
from world import Config, Copy, Records, World, load, resolve

FOOD, WEAPON, LOOSE_MOD = 'food', 'weapon', 'loose_mod'
CLOTHING_KEYWORD = '000800:Patch.esp'
JUNK_KEYWORD, MEDICAL_KEYWORD = '000FFE:Patch.esp', '000FFF:Patch.esp'
GOODS = ('ObjectTypeJunk', 'ObjectTypeMedicalTool')
RESTOCK = {'Name': 'TimedVendorRestock'}
RULES = Config(plugin='Patch.esp', mod='Patch', built_later=(), categories=('ObjectTypeFood', 'ObjectTypeWeapon'), junk_value=8, never_junk=frozenset({'BobbyPin'}), trade_items=frozenset(), medical_component='c_MedicalEquipment',
               dealer_stock={'ObjectTypeJunk': 2, 'ObjectTypeMedicalTool': 1}, armor_rating=40, no_restock=(), weapon_mods=(), caps_list='LL_Caps_Change', caps_count=5,
               deals_in={}, also_sells_from={}, removed_entries={}, added_entries={}, settings={}, values={})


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
    record('misc', 'cup', Value=2), record('cmpo', 'medical', editor_id='c_MedicalEquipment'),
)


def world(*records: Copy, placed: Mapping[str, str] | None = None, **rules: Any) -> World:
    return resolve(Records((*BASE, *records), (), placed or {'reference': 'chest'}), Config(**{**vars(RULES), **rules}))


def only_trade(patched: Patched) -> Trade:
    [trade] = patched.trades
    return trade


def test_a_vendor_refuses_each_kind_their_stock_does_not_hold() -> None:
    trade = only_trade(plan(world(faction(), container('chest', ['pantry']), leveled('pantry', 'shelf'), leveled('shelf', 'stew'))))
    assert trade.refused == ('ObjectTypeWeapon', 'ObjectTypeClothing', *GOODS)
    assert trade.refusals is not None and trade.refusals['Items'] == [NO_SALE, 'keys', WEAPON, CLOTHING_KEYWORD, JUNK_KEYWORD, MEDICAL_KEYWORD]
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
    assert only_trade(plan(held)).refused == ('ObjectTypeFood', 'ObjectTypeClothing', *GOODS)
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


FAN, GLUE = record('misc', 'fan', Name='Desk Fan', Value=22), record('misc', 'glue', Name='Wonderglue', Value=20)
SCALPEL = record('misc', 'scalpel', Name='Scalpel', Value=10, Components=[{'Component': 'medical', 'Count': 1}])


@pytest.mark.parametrize(('stock', 'refused'), [
    (['stew', 'fan'], GOODS),
    (['stew', 'fan', 'scalpel'], ('ObjectTypeJunk',)),
    (['stew', 'fan', 'glue'], ()),
])
def test_a_vendor_deals_in_junk_when_they_stock_enough_of_it_and_then_in_medical_tools_too(stock: list[str], refused: tuple[str, ...]) -> None:
    trade = only_trade(plan(world(faction(), container('chest', stock), FAN, GLUE, SCALPEL)))
    assert tuple(name for name in trade.refused if name in GOODS) == refused


def test_what_is_worth_more_than_junk_is_marked_by_its_kind() -> None:
    patched = plan(world(FAN, SCALPEL, record('misc', 'bulk', editor_id='shipment_Steel_small', Value=100), record('misc', 'scope', Value=50, Keywords=[LOOSE_MOD]),
                         record('misc', 'quest_item')))
    assert {body['FormKey']: body['Keywords'] for body in patched.other_misc} == {'fan': [JUNK_KEYWORD], 'scalpel': [MEDICAL_KEYWORD]}


@pytest.mark.parametrize('name', ['Gold Watch', {'TargetLanguage': 'English', 'Value': 'Gold Watch'},
                                  {'Values': [{'Language': 'German', 'String': 'Golduhr'}, {'Language': 'English', 'String': 'Gold Watch'}]}])
def test_every_vendor_takes_a_trade_item(name: str | dict[str, Any]) -> None:
    assert plan(world(record('misc', 'watch', Name=name, Value=40), trade_items=frozenset({'gold watch'}))).other_misc == ()


def test_a_medical_tool_or_a_trade_item_is_no_junk_however_cheap() -> None:
    patched = plan(world(record('misc', 'saw', Value=5, Components=[{'Component': 'medical', 'Count': 1}]), record('misc', 'watch', Name='Gold Watch', Value=5),
                         trade_items=frozenset({'gold watch'})))
    assert {'saw', 'watch'}.isdisjoint(body['FormKey'] for body in patched.junk)
    assert {body['FormKey']: body['Keywords'] for body in patched.other_misc} == {'saw': [MEDICAL_KEYWORD]}


def test_a_loose_mod_without_the_keyword_is_no_junk() -> None:
    assert plan(world(record('misc', 'plating', Value=145), record('omod', 'lead', LooseMod='plating'))).other_misc == ()


def test_the_data_sets_the_value_of_a_medical_tool() -> None:
    patched = plan(world(record('misc', 'saw', Value=5, Components=[{'Component': 'medical', 'Count': 1}]), values={'saw': 10}))
    assert [(body['FormKey'], body['Value'], body['Keywords']) for body in patched.other_misc] == [('saw', 10, [MEDICAL_KEYWORD])]


def test_the_data_sets_the_value_of_a_trade_item() -> None:
    patched = plan(world(record('misc', 'watch', Name='Gold Watch', Value=40), trade_items=frozenset({'gold watch'}), values={'watch': 90}))
    assert [(body['Value'], 'Keywords' in body) for body in patched.other_misc] == [(90, False)]


def test_the_data_makes_an_item_worthless_and_no_vendor_takes_it() -> None:
    [money] = [body for body in plan(world(record('misc', 'money', Value=20), values={'money': 0})).junk if body['FormKey'] == 'money']
    assert (money['Value'], money['Keywords']) == (0, [NO_SALE])


def test_armor_is_no_clothing() -> None:
    patched = plan(world(record('armo', 'dress', Name='Dress', Value=10), record('armo', 'plate', Name='Plate', Value=10, Keywords=[OBJECT_TYPE_ARMOR]),
                         record('armo', 'skin', Name='Skin', Value=10, MajorFlags=['NonPlayable'])))
    assert [(body['FormKey'], body['Keywords']) for body in patched.apparel] == [('dress', [CLOTHING_KEYWORD])]


def test_clothes_with_the_rating_of_armor_are_armor() -> None:
    patched = plan(world(record('armo', 'coat', Name='Coat', Value=10, ArmorRating=39), record('armo', 'plate', Name='Plate', Value=10, ArmorRating=40)))
    assert [(body['FormKey'], body['Keywords']) for body in patched.apparel] == [('coat', [CLOTHING_KEYWORD]), ('plate', [OBJECT_TYPE_ARMOR])]


@pytest.mark.parametrize('body', [{'Value': 10}, {'Name': 'Suit'}, {'Name': 'Frame', 'Value': 10, 'Keywords': [POWER_ARMOR]}])
def test_what_has_no_name_or_value_or_is_power_armor_is_no_clothing(body: dict[str, Any]) -> None:
    assert plan(world(record('armo', 'piece', **body))).apparel == ()


def test_a_restock_keeps_the_armor_the_data_names_which_stays_clothing() -> None:
    patched = plan(world(record('armo', 'hat', Name='Hat', Value=10, Keywords=['own']), no_restock=('hat',)))
    assert [(body['FormKey'], body['Keywords']) for body in patched.apparel] == [('hat', ['own', CLOTHING_KEYWORD, 'keep'])]


def test_a_restock_keeps_armor_that_the_game_marks_too() -> None:
    patched = plan(world(record('armo', 'plate', Name='Plate', Value=10, Keywords=[OBJECT_TYPE_ARMOR]), no_restock=('plate',)))
    assert [body['Keywords'] for body in patched.apparel] == [[OBJECT_TYPE_ARMOR, 'keep']]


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


def test_a_doctor_loses_the_chems_that_their_chest_holds_and_the_patch_keeps_the_rest() -> None:
    patched = plan(world(faction(), container('chest', ['pistol', 'stew']), removed_entries={'chest': frozenset({'pistol'})}))
    assert 'ObjectTypeWeapon' in only_trade(patched).refused
    assert [entry['Item']['Item'] for entry in patched.containers[0]['Items']] == ['stew', 'LL_Caps_Change']


def test_a_chest_gains_the_lists_the_data_adds_and_their_vendor_deals_in_them() -> None:
    patched = plan(world(faction(), container('chest', ['pistol']), leveled('meals', 'stew'), added_entries={'chest': ('meals',)}))
    assert 'ObjectTypeFood' not in only_trade(patched).refused
    assert [(entry['Item']['Item'], entry['Item']['Count']) for entry in patched.containers[0]['Items']] == [('pistol', 1), ('meals', 1), ('LL_Caps_Change', 5)]


def test_a_vendor_deals_in_what_they_stock_whatever_their_own_list_refuses() -> None:
    trade = only_trade(plan(world(faction(VendorBuySellList='own'), container('chest', ['stew', 'cup']), record('flst', 'own', Items=[FOOD, 'cup', 'toys']))))
    assert trade.refusals is not None and trade.refusals['Items'] == [NO_SALE, 'keys', 'toys', WEAPON, CLOTHING_KEYWORD, JUNK_KEYWORD, MEDICAL_KEYWORD]
    assert trade.own_list == 'own'


def test_a_vendor_whose_list_is_the_shared_one_has_no_list_of_their_own() -> None:
    assert only_trade(plan(world(faction(VendorBuySellList=SHARED_REFUSALS), container('chest', ['stew'])))).own_list == ''


def test_caps_are_no_stock() -> None:
    assert only_trade(plan(world(faction(), container('chest', ['LL_Caps_Change'])))).kept == UNKNOWN_STOCK


def test_two_vendors_who_share_a_chest_get_one_copy_of_it() -> None:
    assert len(plan(world(faction(), faction('other'), container('chest', ['stew']))).containers) == 1


def test_lists_that_hold_each_other_end() -> None:
    held = world(faction(), container('chest', ['one']), leveled('one', 'two', 'stew'), leveled('two', 'one'))
    assert 'ObjectTypeFood' not in only_trade(plan(held)).refused


def test_a_chest_keeps_its_other_flags() -> None:
    held = world(faction(), record('cont', 'chest', Items=[{'Item': {'Item': 'stew', 'Count': 1}}], Flags=['ShowOwner', 'Respawns']))
    assert plan(held).containers[0]['Flags'] == ['ShowOwner']


def test_a_faction_without_the_vendor_flag_is_no_vendor() -> None:
    assert plan(world(record('fact', 'gang', MerchantContainer='reference'), container('chest', ['stew']))).trades == ()


def test_only_misc_items_worth_the_junk_value_or_less_are_junk_and_keep_their_keywords() -> None:
    patched = plan(world(record('misc', 'cheap', Value=8, Keywords=['own']), record('misc', 'dear', Value=9), record('misc', 'unsold', Value=1, Keywords=[NO_SALE]),
                         record('ammo', 'round', Value=1), never_junk=frozenset({'BobbyPin', 'Caps001'})))
    assert {body['FormKey']: body['Keywords'] for body in patched.junk} == {'cup': [NO_SALE], 'cheap': ['own', NO_SALE], 'unsold': [NO_SALE]}


def test_a_setting_gets_its_new_value() -> None:
    patched = plan(world(record('gmst', 'fBarterMax', Data=1.2), settings={'fBarterMax': 1.65}))
    assert [body['Data'] for body in patched.settings] == [1.65]


def test_the_winning_copy_is_the_latest() -> None:
    held = world(faction(), container('chest', ['stew']), record('cont', 'chest', 5, Items=[{'Item': {'Item': 'pistol', 'Count': 1}}]))
    assert only_trade(plan(held)).refused == ('ObjectTypeFood', 'ObjectTypeClothing', *GOODS)


def test_a_vendor_a_chest_or_a_list_that_the_load_order_lacks_is_left_out_and_named() -> None:
    held = world(faction(), container('chest', ['stew']), container('linked', ['pistol']), deals_in={'other vendor': frozenset()},
                 also_sells_from={'vendor': ('linked', 'other chest')}, removed_entries={'other list': frozenset({'chems'})}, never_junk=frozenset({'BobbyPin', 'token'}), added_entries={'added chest': ('chems',)},
                 trade_items=frozenset({'gold watch'}), medical_component='c_Other')
    assert held.absent == ('added chest', 'c_Other', 'chems', 'gold watch', 'other chest', 'other list', 'other vendor', 'token')
    assert only_trade(plan(held)).refused == ('ObjectTypeClothing', *GOODS)


def test_an_item_in_the_data_that_no_record_holds_fails() -> None:
    with pytest.raises(ValueError, match='EditorID typo'):
        plan(world(values={'typo': 0}))


def test_each_new_record_has_its_own_form_key() -> None:
    patched = plan(world(faction(), faction('other'), container('chest', ['stew'])))
    form_keys = [body['FormKey'] for _, body in new_records(patched, RULES)]
    assert len(form_keys) == len(set(form_keys)) == 5


def test_a_file_of_changes_adds_to_the_tables_and_replaces_the_rest(tmp_path: Path) -> None:
    changes = tmp_path / 'changes.toml'
    changes.write_text('junk_value = 3\n[patch]\nplugin = "Mine.esp"\n[settings]\nfBarterMax = 2.0\n', encoding='utf-8')
    changed, shipped = load(changes), load()
    assert (changed.junk_value, changed.plugin, changed.mod) == (3, 'Mine.esp', shipped.mod)
    assert changed.settings == {**shipped.settings, 'fBarterMax': 2.0}


@pytest.mark.parametrize(('text', 'message'), [
    ('junk = 3', 'no junk to change'),
    ('[patch]\nplugn = "Mine.esp"', 'no patch.plugn to change'),
    ('junk_value = "3"', 'junk_value cannot be'),
    ('junk_value = true', 'junk_value cannot be'),
    ('categories = [1]', 'categories cannot be'),
    ('caps = 5', 'caps cannot be'),
    ('[caps]\ncount = "5"', 'caps.count cannot be'),
    ('[deals_in]\nvendor = "ObjectTypeArmor"', 'deals_in.vendor cannot be'),
    ('[settings]\nfBarterMax = "2"', 'settings.fBarterMax cannot be'),
    ('[values]\nmoney = 0.5', 'values.money cannot be'),
])
def test_a_change_the_data_does_not_take_fails(tmp_path: Path, text: str, message: str) -> None:
    changes = tmp_path / 'changes.toml'
    changes.write_text(text, encoding='utf-8')
    with pytest.raises(ValueError, match=message):
        load(changes)
