"""个人访问令牌的宿主权限。冒号无法出现在插件 ID 或局部权限键中。"""

from __future__ import annotations

HOST_SCOPES: dict[str, tuple[str, str]] = {
    "host:calendar.read": ("读取日历", "查看日历和日程。"),
    "host:calendar.write": ("写入日程", "创建和修改日程。"),
    "host:calendar.delete": ("删除日程", "删除日程。"),
    "host:tasks.read": ("读取待办", "查看待办。"),
    "host:tasks.write": ("写入待办", "创建和修改待办。"),
    "host:tasks.delete": ("删除待办", "删除待办。"),
    "host:contacts.read": ("读取联系人", "查看通讯录和联系人。"),
    "host:contacts.write": ("写入联系人", "创建和修改联系人。"),
    "host:contacts.delete": ("删除联系人", "删除联系人。"),
    "host:time.read": ("读取工时", "查看工时记录。"),
    "host:time.write": ("写入工时", "创建和修改工时记录。"),
    "host:time.delete": ("删除工时", "删除工时记录。"),
}
