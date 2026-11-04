"""受限 Jinja2 沙箱模板校验与渲染。"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Any

from jinja2 import StrictUndefined, Template, nodes
from jinja2.exceptions import TemplateError
from jinja2.sandbox import SandboxedEnvironment

_MAX_TEMPLATE_LENGTH = 4_096
_MAX_RENDERED_LENGTH = 10_000
_MAX_CONTEXT_DEPTH = 5
_MAX_CONTEXT_ITEMS = 500
_MAX_CONTEXT_TEXT_LENGTH = 10_000
_MAX_TEMPLATE_VARIABLES = 100


class ReminderTemplateError(ValueError):
    """提醒模板语法、变量或资源限制不符合要求。"""


class _ReminderEnvironment(SandboxedEnvironment):
    """禁用调用、加载和任意模板语句的 Jinja2 沙箱。"""

    intercepted_binops = frozenset({"*", "+", "-", "/", "//", "%", "**"})

    def concat(self, values: Iterable[str]) -> str:
        """边渲染边限制模板输出，避免先分配超限字符串。"""
        parts: list[str] = []
        length = 0
        for value in values:
            part = str(value)
            length += len(part)
            if length > _MAX_RENDERED_LENGTH:
                raise ReminderTemplateError(f"提醒模板输出不能超过 {_MAX_RENDERED_LENGTH} 个字符")
            parts.append(part)
        return "".join(parts)

    def is_safe_attribute(self, obj: Any, attr: str, value: Any) -> bool:
        """禁用对象属性与方法访问，模板只读映射键与普通值。"""
        del obj, attr, value
        return False

    def call_binop(self, context: Any, operator: str, left: Any, right: Any) -> Any:
        if operator == "**":
            raise ReminderTemplateError("提醒模板不支持指数运算")
        if operator == "*":
            if isinstance(left, bool) or isinstance(right, bool):
                raise ReminderTemplateError("提醒模板不支持布尔乘法")
            if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                raise ReminderTemplateError("提醒模板不支持列表或元组重复")
            sequence: str | None = None
            repeat: int | None = None
            if isinstance(left, str) and isinstance(right, int):
                sequence, repeat = left, right
            elif isinstance(right, str) and isinstance(left, int):
                sequence, repeat = right, left
            if (
                sequence is not None
                and repeat is not None
                and len(sequence) * max(0, repeat) > _MAX_RENDERED_LENGTH
            ):
                raise ReminderTemplateError("提醒表达式的中间结果过大")
        if operator == "+":
            if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                raise ReminderTemplateError("提醒模板不支持列表或元组拼接")
            if (
                isinstance(left, str)
                and isinstance(right, str)
                and len(left) + len(right) > _MAX_RENDERED_LENGTH
            ):
                raise ReminderTemplateError("提醒表达式的中间结果过大")
        result = super().call_binop(context, operator, left, right)
        if isinstance(result, (str, list, tuple)) and len(result) > _MAX_RENDERED_LENGTH:
            raise ReminderTemplateError("提醒表达式的中间结果过大")
        if isinstance(result, int) and not isinstance(result, bool) and abs(result) > 10**100:
            raise ReminderTemplateError("提醒表达式的数字结果过大")
        if isinstance(result, float) and not math.isfinite(result):
            raise ReminderTemplateError("提醒表达式产生了非有限数字")
        return result


_ENV = _ReminderEnvironment(undefined=StrictUndefined, autoescape=False, loader=None)
_ENV.globals.clear()
_ENV.filters = {
    # 不提供 replace：替换文本可以显著扩大中间结果。
    name: _ENV.filters[name]
    for name in ("default", "lower", "upper", "title", "trim", "length")
}
_ENV.tests = {
    name: _ENV.tests[name]
    for name in (
        "defined",
        "undefined",
        "none",
        "boolean",
        "string",
        "number",
        "mapping",
        "sequence",
        "equalto",
    )
}

_ALLOWED_NODES = frozenset(
    {
        nodes.Template,
        nodes.Output,
        nodes.TemplateData,
        nodes.Name,
        nodes.Const,
        nodes.Getattr,
        nodes.Getitem,
        nodes.Filter,
        nodes.Test,
        nodes.If,
        nodes.Compare,
        nodes.Operand,
        nodes.And,
        nodes.Or,
        nodes.Not,
        nodes.Neg,
        nodes.Pos,
        nodes.Add,
        nodes.Sub,
        nodes.Mul,
        nodes.Div,
        nodes.FloorDiv,
        nodes.Mod,
        nodes.CondExpr,
        nodes.List,
        nodes.Tuple,
        nodes.Dict,
        nodes.Pair,
    }
)


def validate_template(template: str, *, allowed_variables: Sequence[str]) -> None:
    """限制模板长度、变量引用和语法节点，阻止代码执行及无界循环。"""
    if not isinstance(template, str) or len(template) > _MAX_TEMPLATE_LENGTH:
        raise ReminderTemplateError(f"提醒模板长度不能超过 {_MAX_TEMPLATE_LENGTH} 个字符")
    try:
        parsed = _ENV.parse(template)
    except TemplateError as exc:
        raise ReminderTemplateError(f"提醒模板语法错误：{exc}") from exc
    for count, node in enumerate(parsed.find_all(nodes.Node), start=1):
        if count > 256:
            raise ReminderTemplateError("提醒模板表达式过于复杂")
        if type(node) not in _ALLOWED_NODES:
            raise ReminderTemplateError(f"提醒模板不支持 {type(node).__name__}")
        if (
            isinstance(node, nodes.Name)
            and node.ctx == "load"
            and node.name not in allowed_variables
        ):
            raise ReminderTemplateError(f"提醒模板引用了未声明变量：{node.name}")
        if isinstance(node, nodes.Filter) and node.name not in _ENV.filters:
            raise ReminderTemplateError(f"提醒模板不支持过滤器：{node.name}")
        if isinstance(node, nodes.Test) and node.name not in _ENV.tests:
            raise ReminderTemplateError(f"提醒模板不支持测试：{node.name}")
        if isinstance(node, nodes.Getattr) and node.attr.startswith("_"):
            raise ReminderTemplateError("提醒模板不能访问私有属性")


@lru_cache(maxsize=512)
def _compiled_template(template: str, allowed_variables: tuple[str, ...]) -> Template:
    """校验并缓存有限数量的安全模板，避免逐条事件重复解析。"""
    validate_template(template, allowed_variables=allowed_variables)
    try:
        return _ENV.from_string(template)
    except TemplateError as exc:
        raise ReminderTemplateError(f"提醒模板语法错误：{exc}") from exc


def _plain_value(value: Any, *, depth: int, counter: list[int]) -> Any:
    """将模板变量压缩为有限深度的普通 JSON 值。"""
    counter[0] += 1
    if counter[0] > _MAX_CONTEXT_ITEMS or depth > _MAX_CONTEXT_DEPTH:
        raise ReminderTemplateError("提醒模板变量超出大小限制")
    if value is None:
        return value
    if type(value) is str:
        counter[1] += len(value)
        if len(value) > _MAX_RENDERED_LENGTH or counter[1] > _MAX_CONTEXT_TEXT_LENGTH:
            raise ReminderTemplateError("提醒模板变量字符串过长")
        return value
    if type(value) is bool:
        return value
    if type(value) is int:
        if abs(value) > 10**15:
            raise ReminderTemplateError("提醒模板变量数字过大")
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ReminderTemplateError("提醒模板变量包含非有限数字")
        return value
    if isinstance(value, Mapping):
        if len(value) > 100:
            raise ReminderTemplateError("提醒模板变量对象过大")
        plain: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or key.startswith("_") or len(key) > 256:
                raise ReminderTemplateError("提醒模板变量对象键必须为普通字符串")
            counter[1] += len(key)
            if counter[1] > _MAX_CONTEXT_TEXT_LENGTH:
                raise ReminderTemplateError("提醒模板变量字符串总长度超出限制")
            plain[key] = _plain_value(item, depth=depth + 1, counter=counter)
        return plain
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        if len(value) > 100:
            raise ReminderTemplateError("提醒模板变量列表过大")
        return [_plain_value(item, depth=depth + 1, counter=counter) for item in value]
    raise ReminderTemplateError(f"提醒模板不接受 {type(value).__name__} 类型变量")


def render_template(
    template: str,
    variables: Mapping[str, Any],
    *,
    allowed_variables: Sequence[str],
) -> str:
    """在受限沙箱中渲染已声明变量，并限制输出大小。"""
    if not isinstance(template, str) or len(template) > _MAX_TEMPLATE_LENGTH:
        validate_template(template, allowed_variables=allowed_variables)
    compiled = _compiled_template(template, tuple(allowed_variables))
    if len(variables) > _MAX_TEMPLATE_VARIABLES:
        raise ReminderTemplateError("提醒模板变量数量超出限制")
    if set(variables) - set(allowed_variables):
        raise ReminderTemplateError("传入了未声明的提醒变量")
    counter = [0, 0]
    safe_context = {
        name: _plain_value(variables[name], depth=0, counter=counter)
        for name in allowed_variables
        if name in variables
    }
    try:
        rendered = compiled.render(safe_context)
    except (TemplateError, ArithmeticError, TypeError, ValueError) as exc:
        raise ReminderTemplateError(f"提醒模板渲染失败：{exc}") from exc
    if len(rendered) > _MAX_RENDERED_LENGTH:
        raise ReminderTemplateError(f"提醒模板输出不能超过 {_MAX_RENDERED_LENGTH} 个字符")
    return rendered
