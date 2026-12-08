"""CR098 item projection and bounded, in-process predicate evaluation."""
import json
import operator
import re
from decimal import Decimal
from collections.abc import Callable
from typing import Any

from .exceptions import JsonPitError

_NAME = r"[^\W\d][\w-]*"
_PATH = rf"\.?{_NAME}(?:\.{_NAME}|\[[0-9]+\])*"
_NUMBER = r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?"
_TOKEN = re.compile(rf"""({_PATH}|{_NUMBER}|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|==|!=|<=|>=|[<>!()]|&&|\|\|)""")
_ORDER = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


def path_parts(path: str) -> tuple:
	if not re.fullmatch(_PATH, path):
		raise JsonPitError(f"Invalid property path: {path!r}")
	return tuple(int(index) if index else name for name, index in re.findall(rf"({_NAME})|\[([0-9]+)\]", path))


def value_at(item: dict, parts: tuple) -> Any:
	value = item
	for part in parts:
		if isinstance(part, int) and isinstance(value, list) and part < len(value):
			value = value[part]
		elif isinstance(part, str) and isinstance(value, dict):
			value = value.get(part)
		else:
			return None
	return value


def projection(expression: str | None) -> Callable[[dict], Any]:
	if expression is None:
		return lambda item: item
	paths = [path_parts(path.strip()) for path in expression.split(",")]
	if len(paths) == 1:
		return lambda item: value_at(item, paths[0])
	if any(isinstance(part, int) for path in paths for part in path):
		raise JsonPitError("Multi-field selections require dot-separated property names.")

	paths.sort(key=len, reverse=True)

	def project(item):
		result = {}
		for path in paths:
			target = result
			for key in path[:-1]:
				target = target.setdefault(key, {})
			target[path[-1]] = value_at(item, path)
		return result
	return project


def literal(token: str):
	if token.startswith(("'", '"')):
		if token.startswith("'"):
			# Translate only the quote delimiter; keep JSON escape semantics.
			content = re.sub(r'\\.|"', lambda m: "'" if m[0] == "\\'" else '\\"' if m[0] == '"' else m[0], token[1:-1])
			token = '"' + content + '"'
	elif token not in {"true", "false", "null"} and not re.fullmatch(_NUMBER, token):
		raise JsonPitError(f"Expected a literal, got {token!r}")
	try:
		return json.loads(token, parse_float=Decimal)
	except ValueError as exc:
		raise JsonPitError(f"Invalid literal: {token}") from exc


def compare(left, op, right):
	def number(value):
		return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)

	if number(left) and number(right):
		left, right = Decimal(str(left)), Decimal(str(right))
	if op in ("==", "!="):
		equal = type(left) is type(right) and left == right
		return equal if op == "==" else not equal
	if op in ("contains", "startswith"):
		if not isinstance(left, str) or not isinstance(right, str):
			return False
		return right in left if op == "contains" else left.startswith(right)
	if type(left) is type(right) and isinstance(left, (str, Decimal)):
		return _ORDER[op](left, right)
	return False


def predicate(expression: str | None) -> Callable[[dict], bool]:
	if expression is None:
		return lambda item: True
	tokens = []
	position = 0
	for match in _TOKEN.finditer(expression):
		if len(tokens) >= 256:
			raise JsonPitError("Oversized --where expression.")
		if expression[position:match.start()].strip():
			raise JsonPitError("Invalid character in --where.")
		tokens.append(match[0])
		position = match.end()
	if expression[position:].strip():
		raise JsonPitError("Invalid or oversized --where.")
	cursor = 0

	def take():
		nonlocal cursor
		if cursor == len(tokens):
			raise JsonPitError("Incomplete --where expression.")
		cursor += 1
		return tokens[cursor - 1]

	def parse(level=0):
		if level < 2:
			operators = ("or", "||") if level == 0 else ("and", "&&")
			children = [parse(level + 1)]
			while cursor < len(tokens) and tokens[cursor] in operators:
				take()
				children.append(parse(level + 1))
			if len(children) == 1:
				return children[0]
			reduce = any if level == 0 else all
			return lambda item: reduce(child(item) for child in children)
		token = take()
		if token in ("not", "!"):
			child = parse(2)
			return lambda item: not child(item)
		if token == "(":
			group = parse()
			if take() != ")":
				raise JsonPitError("Expected ')' in --where.")
			return group
		path = path_parts(token)
		op = take()
		if op not in (*_ORDER, "==", "!=", "contains", "startswith"):
			raise JsonPitError(f"Unknown comparison: {op}")
		right = literal(take())
		return lambda item: compare(value_at(item, path), op, right)

	evaluate = parse()
	if cursor != len(tokens):
		raise JsonPitError(f"Unexpected token: {tokens[cursor]}")
	return evaluate
