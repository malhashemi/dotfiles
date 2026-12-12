#!/usr/bin/env python3
# chezmoi modify_ script for a VS Code user file (JSONC), rendered from
# .chezmoidata/vscode.json. VS Code owns the file, so it is edited in place:
# - settings: each listed setting is set (objects key by key); a value that
#   already matches is left as written;
# - keybindings: listed rules that are missing are inserted at the top, so
#   the user's own rules (later in the file) keep precedence.
# Comments, formatting and every other entry stay byte for byte. Anything that
# does not parse as JSONC stops the apply rather than being rewritten.
import json
import re
import sys

MODE = {{ .mode | toJson }}
WANTED = json.loads(r'''{{ .values | toJson }}''')
INDENT = '    '


class Node:
    def __init__(self, kind, start, end, value, members=None, items=None):
        self.kind, self.start, self.end, self.value = kind, start, end, value
        self.members = members or []  # (key, value node) in file order
        self.items = items or []


class Parser:
    NUMBER = re.compile(r'-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?')

    def __init__(self, text):
        self.text = text

    def skip(self, i):
        text = self.text
        while i < len(text):
            if text[i] in ' \t\r\n﻿':
                i += 1
            elif text.startswith('//', i):
                j = text.find('\n', i)
                i = len(text) if j < 0 else j
            elif text.startswith('/*', i):
                j = text.find('*/', i + 2)
                if j < 0:
                    raise ValueError('unterminated comment')
                i = j + 2
            else:
                break
        return i

    def string(self, i):
        j = i + 1
        while j < len(self.text) and self.text[j] != '"':
            j += 2 if self.text[j] == '\\' else 1
        if j >= len(self.text):
            raise ValueError('unterminated string')
        return json.loads(self.text[i:j + 1]), j + 1

    def value(self, i):
        i = self.skip(i)
        text = self.text
        if i >= len(text):
            raise ValueError('unexpected end of file')
        c = text[i]
        if c == '{':
            start, members, result = i, [], {}
            i = self.skip(i + 1)
            while text[i] != '}':
                if text[i] != '"':
                    raise ValueError('expected a key at ' + str(i))
                key, i = self.string(i)
                i = self.skip(i)
                if text[i] != ':':
                    raise ValueError('expected : at ' + str(i))
                node = self.value(i + 1)
                members.append((key, node))
                result[key] = node.value
                i = self.skip(node.end)
                if text[i] == ',':
                    i = self.skip(i + 1)
                elif text[i] != '}':
                    raise ValueError('expected , or } at ' + str(i))
            return Node('object', start, i + 1, result, members=members)
        if c == '[':
            start, items = i, []
            i = self.skip(i + 1)
            while text[i] != ']':
                node = self.value(i)
                items.append(node)
                i = self.skip(node.end)
                if text[i] == ',':
                    i = self.skip(i + 1)
                elif text[i] != ']':
                    raise ValueError('expected , or ] at ' + str(i))
            return Node('array', start, i + 1, [n.value for n in items], items=items)
        if c == '"':
            value, end = self.string(i)
            return Node('scalar', i, end, value)
        for word, value in (('true', True), ('false', False), ('null', None)):
            if text.startswith(word, i):
                return Node('scalar', i, i + len(word), value)
        match = self.NUMBER.match(text, i)
        if not match:
            raise ValueError('unexpected character at ' + str(i))
        return Node('scalar', i, match.end(), json.loads(match.group()))

    def document(self):
        root = self.value(0)
        if self.skip(root.end) != len(self.text):
            raise ValueError('trailing content after the top-level value')
        return root


def line_indent(text, i):
    start = text.rfind('\n', 0, i) + 1
    return re.match(r'[ \t]*', text[start:]).group()


def render(value, indent):
    return json.dumps(value, indent=4, ensure_ascii=False).replace('\n', '\n' + indent)


def insertion(text, node, entries):
    """Text to insert into a non-empty or empty object/array for `entries`."""
    if node.kind == 'object' and node.members:
        indent = line_indent(text, node.members[0][1].start)
        return node.members[-1][1].end, ''.join(',\n' + indent + e for e in entries)
    outer = line_indent(text, node.start)
    inner = outer + INDENT
    body = ',\n'.join(inner + e for e in entries)
    if node.kind == 'array' and node.items:
        # Before the first rule, so later (user) rules keep precedence.
        return node.start + 1, '\n' + body + ','
    return node.start + 1, '\n' + body + '\n' + outer


def settings_edits(text, node, wanted, edits):
    missing = []
    found = {key: value for key, value in node.members}  # the last duplicate wins, as in VS Code
    for key, value in wanted.items():
        current = found.get(key)
        if current is None:
            missing.append(key)
        elif isinstance(value, dict) and current.kind == 'object':
            settings_edits(text, current, value, edits)
        elif current.value != value:
            edits.append((current.start, current.end, render(value, line_indent(text, current.start))))
    if missing:
        indent = line_indent(text, node.members[0][1].start) if node.members else line_indent(text, node.start) + INDENT
        entries = [json.dumps(k, ensure_ascii=False) + ': ' + render(wanted[k], indent) for k in missing]
        at, insert = insertion(text, node, entries)
        edits.append((at, at, insert))


def merge(current, wanted):
    result = dict(current)
    for key, value in wanted.items():
        result[key] = merge(result[key], value) if isinstance(value, dict) and isinstance(result.get(key), dict) else value
    return result


def main():
    original = sys.stdin.read()
    if MODE == 'settings':
        wanted = {}
        for layer in WANTED:
            wanted = merge(wanted, layer)
    else:
        wanted = WANTED
    if not original.strip():
        sys.stdout.write(json.dumps(wanted, indent=4, ensure_ascii=False) + '\n')
        return
    root = Parser(original).document()
    edits = []
    if MODE == 'settings':
        if root.kind != 'object':
            raise ValueError('settings.json is not an object')
        settings_edits(original, root, wanted, edits)
    else:
        if root.kind != 'array':
            raise ValueError('keybindings.json is not an array')
        missing = [rule for rule in wanted if rule not in root.value]
        if missing:
            indent = line_indent(original, root.items[0].start) if root.items else line_indent(original, root.start) + INDENT
            at, insert = insertion(original, root, [render(rule, indent) for rule in missing])
            edits.append((at, at, insert))
    result = original
    for start, end, replacement in sorted(edits, key=lambda e: e[0], reverse=True):
        result = result[:start] + replacement + result[end:]
    sys.stdout.write(result)


if __name__ == '__main__':
    try:
        main()
    except ValueError as error:
        sys.exit('VS Code settings were left unchanged: ' + str(error))
