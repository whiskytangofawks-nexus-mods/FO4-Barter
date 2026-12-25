# Barter's Modbench patcher

Makes a patch for your load order. Each vendor buys only the kinds of item that they stock, holds few caps, and restocks by Barter's script. No vendor takes junk.

Install Barter first. Then, in Modbench:

1. Create an empty mod named `Barter - Patch`, and enable it.
2. Run this in a Modbench terminal, from the instance's folder:

   ```sh
   python3 "mods/Barter/Modbench Patcher/patch.py"
   ```

3. Enable `Barter - Patch.esp`, load it after the mods that change vendors, leveled lists and items, and deploy.

Run it again each time those mods change.

To change the rules, write a file of your own changes to [barter.toml](barter.toml), and name it after `patch.py`. The run then also writes `report.txt` beside your file: what each vendor refuses, and every item that counts as junk or clothing.

Use this patcher or the FO4Edit patching script, not both.
