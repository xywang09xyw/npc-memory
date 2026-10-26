"""运行方式：在已启用项目环境的终端中执行 python window_demo.py。"""

import pygame
import pygame_gui

from npc_system import NPCSystem


def main():
    pygame.init()
    screen = pygame.display.set_mode((920, 620))
    pygame.display.set_caption("NPC Memory - Interactive Prototype")
    clock = pygame.time.Clock()
    manager = pygame_gui.UIManager((920, 620))
    font = pygame.font.Font(None, 27)
    title_font = pygame.font.Font(None, 38)

    # 只创建一个系统，三个 NPC 都使用它。
    system = NPCSystem()
    selected_id = None
    positions = {"A": (170, 180), "B": (460, 180), "C": (750, 180)}
    radius = 35

    rescue_button = pygame_gui.elements.UIButton(
        relative_rect=pygame.Rect(30, 345, 160, 45),
        text="Rescue",
        manager=manager,
    )
    take_button = pygame_gui.elements.UIButton(
        relative_rect=pygame.Rect(210, 345, 160, 45),
        text="Take",
        manager=manager,
    )
    reset_button = pygame_gui.elements.UIButton(
        relative_rect=pygame.Rect(730, 345, 160, 45),
        text="Reset",
        manager=manager,
    )
    reaction_panel = pygame_gui.elements.UITextBox(
        html_text="Select an NPC to begin.",
        relative_rect=pygame.Rect(30, 415, 860, 130),
        manager=manager,
    )

    # 选择 NPC 后，才允许对它执行动作。
    rescue_button.disable()
    take_button.disable()

    def refresh_panel():
        if selected_id is None:
            reaction_panel.set_text("Select an NPC to begin.")
        else:
            record = system.records[selected_id]
            reaction_panel.set_text(
                f"NPC {selected_id} - last reaction<br><br>"
                + record["last_reaction"]
            )

    running = True
    while running:
        time_delta = clock.tick(60) / 1000.0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                break

            # 左键点击圆点：只改变选中对象，不重新创建 NPC 记录。
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for npc_id, position in positions.items():
                    distance = pygame.Vector2(event.pos).distance_to(position)
                    if distance <= radius:
                        selected_id = npc_id
                        rescue_button.enable()
                        take_button.enable()
                        refresh_panel()
                        break

            # pygame_gui 会为按钮点击产生这个事件。
            if event.type == pygame_gui.UI_BUTTON_PRESSED:
                if event.ui_element == reset_button:
                    system.reset()
                    selected_id = None
                    rescue_button.disable()
                    take_button.disable()
                    refresh_panel()

                elif selected_id is not None:
                    if event.ui_element == rescue_button:
                        system.handle_event(selected_id, "rescue")
                        refresh_panel()
                    elif event.ui_element == take_button:
                        system.handle_event(selected_id, "take")
                        refresh_panel()

            manager.process_events(event)

        if not running:
            break

        manager.update(time_delta)
        screen.fill((30, 35, 45))
        screen.blit(title_font.render("NPC Memory", True, (240, 244, 250)), (30, 22))
        screen.blit(
            font.render("Click a circle, then choose Rescue or Take.", True, (185, 195, 210)),
            (30, 65),
        )

        for npc_id, position in positions.items():
            pygame.draw.circle(screen, (80, 180, 240), position, radius)
            if npc_id == selected_id:
                pygame.draw.circle(screen, (255, 210, 80), position, radius + 7, 3)

            name = title_font.render(npc_id, True, (20, 30, 40))
            screen.blit(name, name.get_rect(center=position))

            record = system.records[npc_id]
            rescued_text = "Yes" if record["rescued"] else "No"
            summary = f"Rescued: {rescued_text}  |  Takes: {record['take_count']}"
            label = font.render(summary, True, (225, 230, 240))
            screen.blit(label, label.get_rect(center=(position[0], 245)))

        selection = selected_id if selected_id is not None else "None"
        screen.blit(
            font.render(f"Selected NPC: {selection}", True, (255, 210, 80)),
            (30, 300),
        )
        screen.blit(
            font.render("Each Take simulates taking one more ordinary item without permission.", True, (185, 195, 210)),
            (30, 565),
        )
        screen.blit(
            font.render("Memory lasts until Reset or closing the program.", True, (185, 195, 210)),
            (30, 592),
        )

        manager.draw_ui(screen)
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
