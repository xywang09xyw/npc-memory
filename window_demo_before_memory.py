import pygame

# 初始化 pygame
pygame.init()

# 创建一个宽 800、高 500 像素的窗口
screen = pygame.display.set_mode((800, 500))
pygame.display.set_caption("NPC Memory - First Window")

# 用来控制画面的刷新速度
clock = pygame.time.Clock()

# 三个 NPC 在窗口中的位置
npc_positions = [
    (200, 250),
    (400, 250),
    (600, 250),
]

running = True

while running:
    # 检查用户是否点击了窗口关闭按钮
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

    # 将背景填充为深色
    screen.fill((30, 35, 45))

    # 在三个位置分别画一个蓝色圆点
    for position in npc_positions:
        pygame.draw.circle(
            screen,
            (80, 180, 240),
            position,
            30,
        )

    # 将画好的内容显示到窗口上
    pygame.display.flip()

    # 每秒最多刷新 60 次
    clock.tick(60)

# 退出时关闭 pygame
pygame.quit()