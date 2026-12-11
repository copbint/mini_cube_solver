"""演示流程里的可恢复错误。界面用 title / hint 显示给观众和操作者。"""


class RobotError(Exception):
    def __init__(self, title: str, hint: str):
        super().__init__(title)
        self.title = title
        self.hint = hint


class OperatorStop(RobotError):
    def __init__(self):
        super().__init__("已停止", "动作已中断")
