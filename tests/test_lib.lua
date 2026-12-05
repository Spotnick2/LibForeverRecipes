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
local dis = lib:Recipe(13262)
check("Disenchant is no enchantment", dis and dis.enchant == false and dis.makes == nil)
local n, enchants = 0, 0
for spell, r in lib:Recipes() do
    n = n + 1
    if r.enchant then
        enchants = enchants + 1
        if r.line ~= 333 or r.makes then check("enchantment " .. spell .. " is Enchanting, no item", false) end
    end
end
check("every recipe iterates", n == 2211, n)
check("enchantments counted", enchants == 169, enchants)

-- 3. Results are copies: a consumer can't corrupt the shared data.
smelt.reagents[1] = 0
check("Recipe returns a copy", lib:Recipe(3308).reagents[1] == 2776)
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

-- 8. The released r1, frozen at its tag, and the current copy, in both orders
--    (EMBEDDED-LIBRARIES.md §8). r1 is the only release with the old reagents of
--    1266893 (2570, not 2589); the current copy alone says what an upgrade ends on.
local R1 = "tests/fixtures/LibForeverRecipes-r1.lua"
local function loadR1() assert(loadstring((read(R1):gsub("\r\n", "\n")), "released r1"))() end
local function same(a, b)
    if #a ~= #b then return false end
    for i = 1, #a do if a[i] ~= b[i] then return false end end
    return true
end
local alone = fresh()
local want = { revision = alone:Revision(), tsv = alone:Source().tsv,
               reagents = alone:Recipe(1266893).reagents }

-- r1 first, then the current copy: a reference taken from r1 sees the new data.
LibStub = nil
assert(loadfile("LibStub/LibStub.lua"))()
loadR1()
local held = LibStub("LibForeverRecipes-1.0")
check("r1 alone is revision 1", held:Revision() == 1, held:Revision())
check("r1 alone has the old reagents", held:Recipe(1266893).reagents[1] == 2570)
assert(loadfile("LibForeverRecipes.lua"))()
check("r1 then current: one table", LibStub("LibForeverRecipes-1.0") == held)
check("r1 then current: the current revision", held:Revision() == want.revision, held:Revision())
check("r1 then current: the current reagents", same(held:Recipe(1266893).reagents, want.reagents))
check("r1 then current: the current source", held:Source().tsv == want.tsv, held:Source().tsv)

-- The current copy first, then r1: r1 changes nothing.
held = fresh()
loadR1()
check("current then r1: one table", LibStub("LibForeverRecipes-1.0") == held)
check("current then r1: the current revision", held:Revision() == want.revision, held:Revision())
check("current then r1: the current reagents", same(held:Recipe(1266893).reagents, want.reagents))
check("current then r1: the current source", held:Source().tsv == want.tsv, held:Source().tsv)

print(("%d passed, %d failed"):format(passed, failures))
if failures > 0 then os.exit(1) end
