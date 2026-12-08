-- LibForeverRecipesProbe: what the client says each recipe makes (#11).
--
-- C_TradeSkillUI.GetRecipeSchematic(spell, false) gives quantityMin, quantityMax and
-- outputItemID. The library's yield comes from SpellEffect's Create Item base points
-- and is nil for 80 recipes (a Variance, or base points 0): this reads every recipe's
-- schematic, once with no profession window open and once with one open, and saves
-- them for the session to compare offline.
--
-- Saved: LibForeverRecipesProbeDB.passes[<pass>] = { done, build, at, n, schematics,
-- missing, errors, profession, firstError, rows = { [spell] = "min,max,item,type" or
-- "nil" or "error" } }.

local ADDON, NS = ...
local MAX_LOG = 2000
local CHUNK = 150            -- schematics read per poll (about one a second)

local Probe = ForeverProbe:Module("LibForeverRecipesProbe", { api = 1, cmd = "lfr" })
local function say(msg) Probe:Say(msg) end

local DB
local cursor = {}            -- [pass] = next index into NS.spells, this session only

-- Which profession the client has open, if any: the window's base profession.
local function profession()
    local frame = rawget(_G, "ProfessionsFrame")
    local shown = frame and frame.IsShown and frame:IsShown() or false
    local id = "none"
    local get = C_TradeSkillUI and C_TradeSkillUI.GetBaseProfessionInfo
    if get then
        local ok, info = pcall(get)
        if ok and type(info) == "table" then id = Probe.Show(info.professionID) end
    end
    return (shown and "window shown" or "window hidden") .. ", base profession " .. id
end

local function read(spell)
    local ok, s = pcall(C_TradeSkillUI.GetRecipeSchematic, spell, false)
    if not ok then return "error", s end
    if type(s) ~= "table" then return "nil" end
    return ("%s,%s,%s,%s"):format(Probe.Show(s.quantityMin, true), Probe.Show(s.quantityMax, true),
                                 Probe.Show(s.outputItemID, true), Probe.Show(s.recipeType, true))
end

local function reset(name)
    DB.passes[name] = nil
    cursor[name] = nil
end

-- One chunk of a pass; true when the pass is complete. The other returns are what's pending.
local function scan(name)
    local pass = DB.passes[name]
    if not pass or not cursor[name] then
        pass = { done = false, build = table.concat({ GetBuildInfo() }, " ", 1, 2), at = date("%Y-%m-%d %H:%M:%S"),
                 n = 0, schematics = 0, missing = 0, errors = 0, profession = profession(), rows = {} }
        DB.passes[name] = pass
        cursor[name] = 1
        say(name .. ": started, " .. pass.profession)
    end
    local spells = NS.spells
    local i = cursor[name]
    local last = math.min(i + CHUNK - 1, #spells)
    for k = i, last do
        local spell = spells[k]
        local row, err = read(spell)
        pass.rows[spell] = row
        pass.n = pass.n + 1
        if row == "nil" then pass.missing = pass.missing + 1
        elseif row == "error" then
            pass.errors = pass.errors + 1
            if not pass.firstError then pass.firstError = spell .. ": " .. tostring(err) end
        else pass.schematics = pass.schematics + 1 end
    end
    cursor[name] = last + 1
    if last >= #spells then
        pass.done = true
        say(("%s: %d read, %d schematics, %d nil, %d errors%s"):format(name, pass.n, pass.schematics,
            pass.missing, pass.errors, pass.firstError and (" (first: " .. pass.firstError .. ")") or ""))
        return true, pass.schematics, pass.missing, pass.errors
    end
    return false, ("%d of %d read"):format(last, #spells)
end

local function finished(name)
    local pass = DB.passes[name]
    if not (pass and pass.done) then return false, "not read" end
    return pass.errors == 0, ("%d schematics, %d nil, %d errors"):format(pass.schematics, pass.missing, pass.errors)
end

-- A pass left any way but its own completion is dropped, so Done on a later visit can't
-- pass on it (PROBES.md, pitfalls).
local function leaving(name)
    return function(outcome)
        local pass = DB.passes[name]
        if outcome ~= "done" and not (pass and pass.done) then reset(name) end
    end
end

Probe:Steps("yield", {
    title = "Recipe yields: GetRecipeSchematic for every recipe (#11)",
    { text = "Close any profession window, out of combat. Then press Start: it clears the last run.",
      button = "Start", run = function()
          reset("closed"); reset("open")
          return profession()
      end },
    { text = "Reading 2,211 recipes with no profession window open (about 15 s). Wait.",
      wait = function() return scan("closed") end, timeout = 120,
      check = function() return finished("closed") end, leave = leaving("closed") },
    { text = "Open one of your profession windows (any profession), then press Next." },
    { text = "Reading them again with the window open (about 15 s). Wait.",
      wait = function() return scan("open") end, timeout = 120,
      check = function() return finished("open") end, leave = leaving("open") },
    { text = "Type /reload (or press Reload now) to save the results.", reload = true },
})

Probe:Command("one", function(args)
    local spell = tonumber(args)
    if not spell then say("usage: /fp lfr one <spell>") return end
    local ok, s = Probe:Try("GetRecipeSchematic", C_TradeSkillUI and C_TradeSkillUI.GetRecipeSchematic, spell, false)
    say(spell .. ": " .. (ok and Probe.Describe(s) or "failed") .. "; " .. profession())
end, "one recipe's schematic, in full")

Probe:Command("clear", function() Probe:ClearLog(); say("log cleared") end, "empty the saved log")

local boot = CreateFrame("Frame")
Probe:RegisterEvents(boot, { "ADDON_LOADED" })
boot:SetScript("OnEvent", function(_, _, name)
    if name ~= ADDON then return end
    Probe:Ready()
    if type(LibForeverRecipesProbeDB) ~= "table" then LibForeverRecipesProbeDB = {} end
    DB = LibForeverRecipesProbeDB
    if type(DB.log) ~= "table" then DB.log = {} end
    if type(DB.passes) ~= "table" then DB.passes = {} end
    Probe:UseLog(DB.log, MAX_LOG)
    say("loaded, " .. #NS.spells .. " recipes. /fp steps lfr yield")
end)

NS._test = { Probe = Probe, scan = scan, read = read }
