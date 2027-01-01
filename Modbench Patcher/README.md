# Barter's Modbench patcher

Makes a patch for your load order. Most vendors then buy only the kinds of item that they stock. Each vendor holds few caps, and restocks by Barter's script. No vendor whose list it writes takes cheap junk. Only a general trader buys and sells the rest, so other vendors no longer sell the few pieces they stock. With [Home Unimprovement](https://www.nexusmods.com/fallout4/mods/76837), doctors take medical tools.

It needs [Barter](https://www.nexusmods.com/fallout4/mods/72654) and [Modbench](https://www.nexusmods.com/skyrimspecialedition/mods/204847).

1. Unzip this folder anywhere outside the game and your mods.
2. In Modbench, create an empty mod named `Barter - Patch`, and enable it.
3. Run this in a Modbench terminal, with `python` in place of `python3` on Windows:

   ```sh
   python3 "<the folder>/patch.py"
   ```

4. Enable `Barter - Patch.esp`, load it after the mods that change vendors, leveled lists and items, and deploy.

Run it again each time those mods change.

A vendor keeps their own list when it names what they buy, or when a script fills their stock. The game no longer resets any vendor, so a shop that a mod adds to settlements needs its chests in `also_sells_from` to restock.

Luxuries such as cigarettes are in `trade_items`: no vendor whose list the patch writes refuses them.

To change the rules, write a file of your own changes to [barter.toml](barter.toml), and name it after `patch.py`. The run then also writes `report.txt` beside your file: what each vendor refuses, and every item that counts as junk, a medical tool, clothing or armor.

Use this patcher or the FO4Edit patching script, not both.
