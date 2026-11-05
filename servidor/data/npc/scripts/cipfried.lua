local keywordHandler = KeywordHandler:new()
local npcHandler = NpcHandler:new(keywordHandler)

NpcSystem.parseParameters(npcHandler)

function onCreatureAppear(cid)
	npcHandler:onCreatureAppear(cid)
end

function onCreatureDisappear(cid)
	npcHandler:onCreatureDisappear(cid)
end

function onCreatureSay(cid, type, msg)
	npcHandler:onCreatureSay(cid, type, msg)
end

function onThink()
	npcHandler:onThink()
end

local function creatureSayCallback(cid, type, msg)
	if not npcHandler:isFocused(cid) then
		return false
	end

	local player = Player(cid)

	if not player then
		return false
	end

	if msgcontains(msg, "heal") then

		if player:getHealth() < 65 then

			local healAmount =
				65 - player:getHealth()

			player:addHealth(
				healAmount
			)

			player:getPosition():sendMagicEffect(
				CONST_ME_MAGIC_BLUE
			)

			npcHandler:say(
				"You are looking really bad. Let me heal your wounds.",
				cid
			)

		else

			npcHandler:say(
				"You aren't looking that bad. Sorry, I can't help you.",
				cid
			)
		end

		return true
	end

	return true
end

npcHandler:setCallback(
	CALLBACK_MESSAGE_DEFAULT,
	creatureSayCallback
)

npcHandler:addModule(
	FocusModule:new()
)