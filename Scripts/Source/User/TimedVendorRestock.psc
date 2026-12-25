Scriptname TimedVendorRestock extends ObjectReference
{Restocks a vendor's container a share at a time. The more caps the vendor holds, the larger the share of their stock that new stock replaces. An item with the keyword Barter_NoRestock stays until the player buys it.}

Form Property Caps001 Auto Const
Container Property HolderContainer Auto Const

GlobalVariable Property iAvgHoursVendorRestock Auto Const
GlobalVariable Property iAvgVendorRestockPercent Auto Const
{The percentage replaced for each time the vendor's caps hold the caps of a new stock.}

bool bTimerRunning = false

;a settlement shop's chest is in a cell that never loads
Event OnInit()
	StartTimerOnce()
EndEvent

Event OnLoad()
	StartTimerOnce()
EndEvent

Event OnTimerGameTime(int aiTimerID)
	if aiTimerID == GetBaseObject().GetFormID()
		RestockVendor()
		StartVendorRestockTimer()
	endIf
EndEvent

Function StartTimerOnce()
	if !bTimerRunning
		StartVendorRestockTimer()
	endIf
EndFunction

Function StartVendorRestockTimer()
	bTimerRunning = true
	int average = iAvgHoursVendorRestock.GetValueInt()
	StartTimerGameTime(Utility.RandomInt(average - average / 2, average + average / 2), GetBaseObject().GetFormID())
EndFunction

Function RestockVendor()
	ObjectReference keptStock = PlaceAtMe(HolderContainer, 1, false, true, false)
	ObjectReference oldStock = PlaceAtMe(HolderContainer, 1, false, true, false)
	SetAsideNoRestock(keptStock, oldStock)
	int vendorCaps = GetItemCount(Caps001)
	RemoveAllItems(oldStock)
	Reset()

	float replaced = GetShareReplaced(vendorCaps, GetItemCount(Caps001))
	RemoveShare(self, 1.0 - replaced)
	RemoveShare(oldStock, replaced)
	oldStock.RemoveAllItems(self)
	keptStock.RemoveAllItems(self)

	oldStock.Delete()
	keptStock.Delete()
EndFunction

Function SetAsideNoRestock(ObjectReference keptStock, ObjectReference oldStock)
	;Barter's newer forms are no properties: a patch made for an earlier version would leave them empty
	Keyword noRestock = Game.GetFormFromFile(0x807, "Barter.esp") as Keyword
	ObjectReference pulled = PlaceAtMe(HolderContainer, 1, false, true, false)
	bool found = GetItemCount(noRestock) > 0
	while found
		;the game may take another copy of an item, one without the keyword
		RemoveItem(noRestock, 1, true, pulled)
		found = pulled.GetItemCount() > 0
		if pulled.GetItemCount(noRestock) > 0
			pulled.RemoveAllItems(keptStock)
		else
			pulled.RemoveAllItems(oldStock)
		endIf
		found = found && GetItemCount(noRestock) > 0
	endWhile
	pulled.Delete()
EndFunction

float Function GetShareReplaced(int vendorCaps, int newCaps)
	GlobalVariable iMinVendorRestockPercent = Game.GetFormFromFile(0x805, "Barter.esp") as GlobalVariable
	GlobalVariable iMaxVendorRestockPercent = Game.GetFormFromFile(0x806, "Barter.esp") as GlobalVariable
	if newCaps < 1
		newCaps = 1
	endIf
	float percent = iAvgVendorRestockPercent.GetValue() * vendorCaps / newCaps
	return Math.Max(iMinVendorRestockPercent.GetValue(), Math.Min(iMaxVendorRestockPercent.GetValue(), percent)) / 100.0
EndFunction

Function RemoveShare(ObjectReference stock, float share)
	Form[] items = stock.GetInventoryItems()
	int i = 0
	while i < items.Length
		float exact = stock.GetItemCount(items[i]) * share
		int count = Math.Floor(exact)
		;the part of an item left over is the chance that one more goes
		if Utility.RandomFloat(0.0, 1.0) < exact - count
			count += 1
		endIf
		if count > 0
			stock.RemoveItem(items[i], count, true)
		endIf
		i += 1
	endWhile
EndFunction
