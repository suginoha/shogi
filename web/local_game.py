"""GitHub Pages 用。各タブの Web Worker 内で対局処理を実行する。"""

import json

from app import BUILTIN_MODES, LanternMatches, BUILTIN_ENGINES, update

matches = LanternMatches()
modes = {key: label for key, (label, _) in BUILTIN_MODES.items()}
fog_modes = [key for key, (_, rules) in BUILTIN_MODES.items() if rules.fog]
ai_modes = [key for key, (_, rules) in BUILTIN_MODES.items() if BUILTIN_ENGINES[rules]]


def play(payload):
    data = json.loads(payload)
    mode = data["mode"] if data.get("mode") in modes else "hoshiwatari"
    rules = BUILTIN_MODES[mode][1]
    if rules.fog:
        state = matches.update(data, rules, BUILTIN_ENGINES[rules])
    else:
        state = update(data, None, rules)
    state.update(mode=mode, modes=modes, aiModes=ai_modes, fogModes=fog_modes)
    return json.dumps(state, ensure_ascii=False)
