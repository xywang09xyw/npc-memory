"""共享的 NPC 记忆与反应规则；这一版的记录只在运行期间保存。"""


class NPCSystem:
    def __init__(self):
        self.reset()

    def reset(self):
        # 每次循环创建一个新字典，所以三个 NPC 的记录互不影响。
        self.records = {}
        for npc_id in ("A", "B", "C"):
            self.records[npc_id] = {
                "rescued": False,
                "take_count": 0,
                "last_reaction": "No interaction yet.",
            }

    def handle_event(self, npc_id, action):
        """按 NPC 编号找到记录，处理动作，并返回反应文字。"""
        if npc_id not in self.records:
            raise ValueError("Unknown NPC: " + str(npc_id))
        if action not in ("rescue", "take"):
            raise ValueError("Unknown action: " + str(action))

        record = self.records[npc_id]

        if action == "rescue":
            # 救助只改变 rescued，不清空之前的拿取记录。
            record["rescued"] = True
            if record["take_count"] > 0:
                reaction = "Thank you for helping. Please return what you took."
            else:
                reaction = "Thank you for saving me. I will remember your help."

        else:
            # 每次 Take 模拟又拿走一件普通物品。
            record["take_count"] += 1

            # 先检查重复拿取，因此救助不会带来无限次宽容。
            if record["take_count"] >= 3:
                reaction = "Stop taking my things! I will call the guards."
            elif record["take_count"] == 2:
                reaction = "I already asked you to stop. Return those items."
            elif record["rescued"]:
                reaction = "You helped me. Please return that; I will let this pass."
            else:
                reaction = "That is mine. Put it back."

        record["last_reaction"] = reaction
        return reaction
