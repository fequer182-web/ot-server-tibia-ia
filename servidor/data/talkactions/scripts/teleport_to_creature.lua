local function findCromeTarget(raw)
	local param = (raw or ""):gsub("^%s+", ""):gsub("%s+$", "")
	if param == "" or param:lower() == "tibinha" then
		param = "Crome Novo 001"
	end

	-- 1. Tentativa direta pelo nome exato digitado
	local target = Creature(param)
	if target then
		return target, target:getName(), false
	end

	-- 2. Se digitou apenas número (ex.: "/goto 1" ou "/goto 017"), tenta Crome Novo NNN e Crome NNN
	local num = tonumber(param)
	if not num then
		num = tonumber(param:match("(%d+)%s*$"))
	end
	if num and num >= 1 and num <= 999 then
		local cands = {
			string.format("Crome Novo %03d", num),
			string.format("Crome %03d", num),
			string.format("Aventureiro %02d", num),
		}
		for _, cname in ipairs(cands) do
			local c = Creature(cname)
			if c then
				return c, c:getName(), (cname:lower() ~= param:lower())
			end
		end
	end

	-- 3. Fallback: procura o primeiro Crome online na partida atual
	for i = 1, 100 do
		local c = Creature(string.format("Crome Novo %03d", i)) or Creature(string.format("Crome %03d", i))
		if c then
			return c, c:getName(), true
		end
	end

	return nil, nil, false
end

function onSay(player, words, param)
	if not player:getGroup():getAccess() then
		return true
	end

	local target, foundName, fallback = findCromeTarget(param)
	if target then
		player:teleportTo(target:getPosition())
		if fallback then
			player:sendTextMessage(MESSAGE_STATUS_CONSOLE_BLUE,
				string.format("Teleportado para %s (online). Dica: use /goto 1 ate /goto 50.", foundName))
		end
	else
		player:sendCancelMessage("Nenhum Crome online ainda (aguarde 3s apos abrir o servidor).")
	end
	return false
end
