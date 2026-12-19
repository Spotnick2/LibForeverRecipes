-- The library's Lua tests: plain Lua 5.1, from the repo root.
--   lua tests/test_lib.lua
-- The library touches no client API, so it needs no WoW mock: only the
-- globals LibStub uses (strmatch) and the files the XML lists, loaded in order.

strmatch = string.match

local failures, passed = 0, 0
local function check(name, ok, detail)
    if ok then passed = passed + 1
    else failures = failures + 1 print("FAIL " .. name .. (detail and (": " .. tostring(detail)) or "")) end
end

local function read(path)
    local f = assert(io.open(path, "rb"))
    local s = f:read("*a")
    f:close()
    return s
end

-- The XML's Script files, in order: a file it names and lacks fails here as in game.
local function xmlScripts()
    local list = {}
    for file in read("LibForeverRecipes-1.0.xml"):gmatch('<Script%s+file="([^"]+)"') do
        list[#list + 1] = (file:gsub("\\", "/"))
    end
    return list
end

local function fresh()
    LibStub = nil
    for _, file in ipairs(xmlScripts()) do assert(loadfile(file))() end
    return LibStub("LibForeverRecipes-1.0")
end

-- A copy of the library with its MINOR and its data replaced: an older or newer embed.
local SOURCE = read("LibForeverRecipes.lua")
local MARKER = "-- GENERATED DATA: everything below this line is written by Tools/gen.py."
local function variant(minor, data, stopBeforeReady)
    local head = SOURCE:sub(1, assert(SOURCE:find(MARKER, 1, true)) - 1)
    head = head:gsub('local MAJOR, MINOR = "LibForeverRecipes%-1%.0", %d+',
                     'local MAJOR, MINOR = "LibForeverRecipes-1.0", ' .. minor, 1)
    local body = head .. "refill({ tsv = \"t" .. minor .. "\" }, " .. data .. ")\n"
    if not stopBeforeReady then body = body .. "lib.ready = MINOR\n" end
    return assert(loadstring(body, "variant r" .. minor))
end

-- 1. Loads through the XML; the real data is there.
local lib = fresh()
check("loads", lib ~= nil)
local _, active = LibStub:GetLibrary("LibForeverRecipes-1.0")
check("revision is the active MINOR", lib:Revision() == active, lib:Revision())
local src = lib:Source()
check("source names its inputs", src.tsv and src.spellEffect and src.itemSparse)

-- 2. Real records: Gold Bar is made by two recipes in two professions.
local makers = lib:Makers(3577)
check("Gold Bar has two makers", makers and #makers == 2, makers and #makers)
check("makers sorted", makers and makers[1] == 3308 and makers[2] == 11479)
local smelt = lib:Recipe(3308)
check("Smelt Gold is Mining", smelt and smelt.line == 186, smelt and smelt.line)
check("Smelt Gold makes Gold Bar", smelt and smelt.makes == 3577)
check("Smelt Gold takes Gold Ore", smelt and smelt.reagents[1] == 2776 and smelt.reagents[2] == 1)
check("not an enchantment", smelt and smelt.enchant == false)
-- A level Blizzard's server hotfix gave (#18): the build's ItemSparse lacks 16667's item.
local hotfixed = lib:Recipe(16667)
check("a hotfixed item level", hotfixed and hotfixed.level == 52, hotfixed and hotfixed.level)
check("source names the hotfix it read", src.itemSparseHotfix == 115213, src.itemSparseHotfix)
local oil = lib:Recipe(25124)
check("Minor Wizard Oil is Enchanting, no enchantment", oil and oil.line == 333 and oil.enchant == false)
-- The client files these under no trade-skill category, so no profession window lists
-- them (#24): the old Basic Campfire, Smelt Obsidian-Infused Thorium Bar, Disenchant,
-- Find Fish, and Mining's, Herbalism's and Engineering's own spells.
for _, spell in ipairs({ 818, 1213638, 13262, 43308, 1235230, 1235236, 1235244 }) do
    check("no recipe " .. spell, lib:Recipe(spell) == nil)
end
local n, enchants = 0, 0
for spell, r in lib:Recipes() do
    n = n + 1
    if r.enchant then
        enchants = enchants + 1
        if r.line ~= 333 or r.makes then check("enchantment " .. spell .. " is Enchanting, no item", false) end
    end
end
check("every recipe iterates", n == 2184, n)
check("enchantments counted", enchants == 170, enchants)

-- Stations and tools: Explosive Sheep needs an anvil (spell focus 1) and two
-- tools (totem categories 162, 14) in the client's order; Basic Campfire needs
-- Flint and Tinder (item 4471); Smelt Copper needs a forge (3) and no tool.
local sheep = lib:Recipe(3955)
check("Explosive Sheep's station", sheep and sheep.station == 1, sheep and sheep.station)
check("Explosive Sheep's tools", sheep and sheep.tools and #sheep.tools == 2
      and sheep.tools[1] == 162 and sheep.tools[2] == 14)
check("Explosive Sheep needs no tool item", sheep and sheep.toolitems == nil)
local fire = lib:Recipe(1229737)
check("Basic Campfire's tool item", fire and fire.toolitems and #fire.toolitems == 1
      and fire.toolitems[1] == 4471)
check("Basic Campfire needs no station or tool", fire and fire.station == nil and fire.tools == nil)
local copper = lib:Recipe(2657)
check("Smelt Copper's station", copper and copper.station == 3 and copper.tools == nil)
local stations, tooled, itemed = 0, 0, 0
for _, r in lib:Recipes() do
    if r.station then stations = stations + 1 end
    if r.tools then tooled = tooled + 1 end
    if r.toolitems then itemed = itemed + 1 end
end
check("stations counted", stations == 984, stations)
check("tools counted", tooled == 796, tooled)
check("tool items counted", itemed == 3, itemed)

-- Yields, as GetRecipeSchematic gave them on 71309 (docs/FOREVER-PROBE.md): Smelt
-- Gold makes 1 bar; Crafted Light Shot (3920) makes 200; Minor Wizard Oil (25124),
-- base points 0, makes 1; Coarse Dynamite (3931) makes 1 to 3 and 3946 makes 1
-- to 5, each with no yield; 2365 makes no item the TSV names.
check("Smelt Gold makes one", smelt and smelt.yield == 1 and smelt.yieldrange == nil, smelt and smelt.yield)
local shot = lib:Recipe(3920)
check("Crafted Light Shot makes 200", shot and shot.yield == 200, shot and shot.yield)
check("base points 0 make one", lib:Recipe(25124).makes == 20744 and lib:Recipe(25124).yield == 1)
local dyn = lib:Recipe(3931)
check("a varying count has no yield", dyn.makes == 4365 and dyn.yield == nil)
check("a varying count's range", dyn.yieldrange and #dyn.yieldrange == 2
      and dyn.yieldrange[1] == 1 and dyn.yieldrange[2] == 3)
local wide = lib:Recipe(3946).yieldrange
check("a wider range", wide and wide[1] == 1 and wide[2] == 5)
local bare = lib:Recipe(2365)
check("no item, no yield", bare and bare.makes == nil and bare.yield == nil and bare.yieldrange == nil)
local yielded, many, ranged, stray = 0, 0, 0, 0
for _, r in lib:Recipes() do
    if r.yield then
        yielded = yielded + 1
        if r.yield > 1 then many = many + 1 end
        if not r.makes or r.yield < 1 or r.yield ~= math.floor(r.yield) or r.yieldrange then
            stray = stray + 1
        end
    elseif r.yieldrange then
        ranged = ranged + 1
        local lo, hi = r.yieldrange[1], r.yieldrange[2]
        if not r.makes or #r.yieldrange ~= 2 or lo < 1 or lo >= hi then stray = stray + 1 end
    elseif r.makes then
        stray = stray + 1          -- every recipe that makes an item has one or the other
    end
end
check("yields counted", yielded == 1999, yielded)
check("yields above one counted", many == 88, many)
check("ranges counted", ranged == 7, ranged)
check("each item made has a whole count or a range, never both", stray == 0, stray)

-- What teaches a recipe, its price and its cooldown (#20): 7153 is taught by two items,
-- 5974 asking for 160 itself, not the recipe's 125; Elixir of Lesser Spirit (1250794)
-- costs 45 Merchant's Favor; Transmute: Iron to Gold (11479) has its own cooldown and
-- 17187 shares the transmutes'.
local taught = lib:Recipe(7153)
check("a recipe's items", taught and taught.items and #taught.items == 2
      and taught.items[1] == 4295 and taught.items[2] == 5974)
check("an item's own skill", taught and taught.learn == 125 and taught.ilearn and #taught.ilearn == 2
      and taught.ilearn[1] == 5974 and taught.ilearn[2] == 160)
check("no favor, no cooldown", taught and taught.favor == nil and taught.cd == nil)
local bought = lib:Recipe(1250794)
check("a price in Merchant's Favor", bought and bought.favor == 45, bought and bought.favor)
check("one item, no skill of its own", bought and bought.items and #bought.items == 1
      and bought.items[1] == 250381 and bought.ilearn == nil)
check("a cooldown of its own", lib:Recipe(11479).cd == "Iron to Gold", lib:Recipe(11479).cd)
check("the transmutes' cooldown", lib:Recipe(17187).cd == "Transmutes", lib:Recipe(17187).cd)
check("no item, no items list", smelt and smelt.items == nil and smelt.ilearn == nil)
local withItems, several, ranked, priced, onCooldown, loose = 0, 0, 0, 0, 0, 0
for _, r in lib:Recipes() do
    if r.items then
        withItems = withItems + 1
        if #r.items > 1 then several = several + 1 end
    end
    if r.ilearn then ranked = ranked + 1 end
    if r.favor then
        priced = priced + 1
        if not (r.src and r.src:find("v", 1, true)) then loose = loose + 1 end
    end
    if r.cd then onCooldown = onCooldown + 1 end
end
check("items counted", withItems == 1664, withItems)
check("recipes with several items counted", several == 8, several)
check("ilearn counted", ranked == 7, ranked)
check("favor counted", priced == 314, priced)
check("every favor recipe has a vendor", loose == 0, loose)
check("cooldowns counted", onCooldown == 14, onCooldown)

-- 3. Results are copies: a consumer can't corrupt the shared data.
smelt.reagents[1] = 0
check("Recipe returns a copy", lib:Recipe(3308).reagents[1] == 2776)
sheep.tools[1] = 0
check("Recipe copies tools", lib:Recipe(3955).tools[1] == 162)
fire.toolitems[1] = 0
check("Recipe copies tool items", lib:Recipe(1229737).toolitems[1] == 4471)
dyn.yieldrange[1] = 0
check("Recipe copies the yield range", lib:Recipe(3931).yieldrange[1] == 1)
taught.items[1], taught.ilearn[2] = 0, 0
check("Recipe copies items", lib:Recipe(7153).items[1] == 4295)
check("Recipe copies ilearn", lib:Recipe(7153).ilearn[2] == 160)
makers[1] = 0
check("Makers returns a copy", lib:Makers(3577)[1] == 3308)

-- 4. Every Makers entry agrees with its recipe's makes, and back.
local ok = true
for spell, r in lib:Recipes() do
    if r.makes then
        local found = false
        for _, s in ipairs(lib:Makers(r.makes)) do if s == spell then found = true end end
        ok = ok and found
    end
end
check("Makers agrees with makes", ok)

-- 5. An equal or older copy loading later is a no-op.
local holder = lib.data
variant(active, "{ [1] = {164} }")()
check("equal copy changes nothing", lib:Recipe(1) == nil and lib.data == holder)

-- 6. A real upgrade after Makers was built: one recipe dropped, one moved.
-- The versions are relative to the real MINOR, which grows with each release.
fresh()
lib = LibStub("LibForeverRecipes-1.0")
check("Makers built", lib:Makers(3577) ~= nil)
local data = lib.data
variant(active + 1, "{ [3308] = {186,1,1,1,1,1,9999}, [99] = {171} }")()
check("upgrade keeps the table", lib.data == data)
check("upgrade revision", lib:Revision() == active + 1, lib:Revision())
check("dropped recipe gone", lib:Recipe(11479) == nil)
check("moved recipe moved", lib:Recipe(3308).makes == 9999)
check("old item has no makers", lib:Makers(3577) == nil)
check("new item has its maker", lib:Makers(9999) and lib:Makers(9999)[1] == 3308)
check("source follows", lib:Source().tsv == "t" .. (active + 1))
local count = 0
for _ in lib:Recipes() do count = count + 1 end
check("only the new data iterates", count == 2, count)

-- 7. A copy that stopped before its last line: every call refuses.
fresh()
lib = LibStub("LibForeverRecipes-1.0")
variant(active + 1, "{}", true)()
check("incomplete load refuses", not pcall(lib.Recipe, lib, 3308))
check("incomplete load refuses Revision", not pcall(lib.Revision, lib))

-- 8. Each released copy, frozen at its tag, and the current copy, in both orders
--    (EMBEDDED-LIBRARIES.md §8). Each release is checked on a record only it has:
--    r1 alone has 1266893's old reagents (2570, not 2589); r2 has Runecloth Bag
--    (18405) learned at 260, before the client's numbers lowered it to 215; r3
--    has Explosive Sheep (3955) with no station; r4 has Crafted Light Shot (3920)
--    with no yield; r5 has 2159 (makes 2308) learned at 70, before Wowhead's
--    trainer levels lowered it to 50; r6 has 3174 with no source, which AltStable#666
--    restored to a drop; r7 has Flask of the Titans (17635) at 30 Black Lotus (8846),
--    before Blizzard's server hotfix lowered it to 20 (AltStable#668); r8 has 16667
--    with no level, which the hotfixed ItemSparse gives (#18); r9 has 7153 with no
--    items or ilearn (#20); r10 has the old Basic Campfire (818), which the current
--    copy drops (#24). The current copy alone says what an upgrade ends on.
local RELEASES = {
    { minor = 1, spell = 1266893, what = "the old reagents",
      old = function(r) return r.reagents[1] == 2570 end },
    { minor = 2, spell = 18405, what = "the old learn",
      old = function(r) return r.learn == 260 end },
    { minor = 3, spell = 3955, what = "no station",
      old = function(r) return r.station == nil and r.tools == nil end },
    { minor = 4, spell = 3920, what = "no yield",
      old = function(r) return r.yield == nil and r.makes == 8067 end },
    { minor = 5, spell = 2159, what = "the old learn",
      old = function(r) return r.learn == 70 end },
    { minor = 6, spell = 3174, what = "no source",
      old = function(r) return r.src == nil and r.makes == 3386 end },
    { minor = 7, spell = 17635, what = "the pre-hotfix reagents",
      old = function(r) return r.reagents[1] == 8846 and r.reagents[2] == 30 end },
    { minor = 8, spell = 16667, what = "no level",
      old = function(r) return r.level == nil and r.makes == 12628 end },
    { minor = 9, spell = 7153, what = "no items",
      old = function(r) return r.items == nil and r.ilearn == nil and r.learn == 125 end },
    { minor = 10, spell = 818, what = "the old Basic Campfire",
      old = function(r) return r.line == 185 and r.toolitems[1] == 4471 end },
}
local function same(a, b)
    if #a ~= #b then return false end
    for i = 1, #a do if a[i] ~= b[i] then return false end end
    return true
end
local function sameRecipe(a, b)
    if a == nil or b == nil then return a == b end   -- a recipe the current copy dropped
    for k, v in pairs(a) do
        if type(v) == "table" then
            if type(b[k]) ~= "table" or not same(v, b[k]) then return false end
        elseif b[k] ~= v then return false end
    end
    for k in pairs(b) do if a[k] == nil then return false end end
    return true
end
local alone = fresh()
local want = { revision = alone:Revision(), tsv = alone:Source().tsv }

for _, rel in ipairs(RELEASES) do
    local tag = "r" .. rel.minor
    local file = "tests/fixtures/LibForeverRecipes-" .. tag .. ".lua"
    local function loadRelease()
        assert(loadstring((read(file):gsub("\r\n", "\n")), "released " .. tag))()
    end
    local current = alone:Recipe(rel.spell)

    -- The release first, then the current copy: a reference taken from it sees the new data.
    LibStub = nil
    assert(loadfile("LibStub/LibStub.lua"))()
    loadRelease()
    local held = LibStub("LibForeverRecipes-1.0")
    check(tag .. " alone is revision " .. rel.minor, held:Revision() == rel.minor, held:Revision())
    check(tag .. " alone has " .. rel.what, rel.old(held:Recipe(rel.spell)))
    check(tag .. " differs from the current copy", not sameRecipe(held:Recipe(rel.spell), current))
    local kept = held.Recipe   -- an addon's `local recipe = lib.Recipe`, kept across the upgrade
    assert(loadfile("LibForeverRecipes.lua"))()
    check(tag .. " then current: one table", LibStub("LibForeverRecipes-1.0") == held)
    -- The kept function still runs: what it returns must not be the shared lists.
    local seen = kept(held, 3955)
    for _, list in pairs(seen) do if type(list) == "table" then list[1] = 0 end end
    local sheepNow = held:Recipe(3955)
    check(tag .. " then current: a kept Recipe can't change the data",
          sheepNow.tools[1] == 162 and sheepNow.reagents[1] == 4382)
    for _, list in pairs(kept(held, 3931)) do if type(list) == "table" then list[1] = 0 end end
    check(tag .. " then current: a kept Recipe can't change a yield range",
          held:Recipe(3931).yieldrange[1] == 1)
    for _, list in pairs(kept(held, 7153)) do if type(list) == "table" then list[1] = 0 end end
    check(tag .. " then current: a kept Recipe can't change the items",
          held:Recipe(7153).items[1] == 4295 and held:Recipe(7153).ilearn[1] == 5974)
    check(tag .. " then current: the current revision", held:Revision() == want.revision, held:Revision())
    check(tag .. " then current: the current record", sameRecipe(held:Recipe(rel.spell), current))
    check(tag .. " then current: the current source", held:Source().tsv == want.tsv, held:Source().tsv)

    -- The current copy first, then the release: it changes nothing.
    held = fresh()
    loadRelease()
    check("current then " .. tag .. ": one table", LibStub("LibForeverRecipes-1.0") == held)
    check("current then " .. tag .. ": the current revision", held:Revision() == want.revision, held:Revision())
    check("current then " .. tag .. ": the current record", sameRecipe(held:Recipe(rel.spell), current))
    check("current then " .. tag .. ": the current source", held:Source().tsv == want.tsv, held:Source().tsv)
end

print(("%d passed, %d failed"):format(passed, failures))
if failures > 0 then os.exit(1) end
