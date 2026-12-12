#!/usr/bin/env python3
# chezmoi modify_ script for a VS Code user file (JSONC), rendered from
# .chezmoidata/vscode.json. VS Code owns the file: only the listed settings are
# set (objects merged key by key) and listed keybindings added when missing.
# Everything else, including private values, is kept. When nothing needs to
# change the file is passed through byte for byte.
import json
import sys

MODE = {{ .mode | toJson }}
WANTED = json.loads(r'''{{ .values | toJson }}''')


def strip_jsonc(text):
    """Drop comments and trailing commas outside strings."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith('//', i):
            i = text.find('\n', i)
            i = n if i < 0 else i
        elif text.startswith('/*', i):
            i = text.find('*/', i + 2)
            i = n if i < 0 else i + 2
        elif c == ',':
            j = i + 1
            while j < n and text[j] in ' \t\r\n':
                j += 1
            if j < n and text[j] in '}]':
                i += 1
            else:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def merge(current, wanted):
    result = dict(current)
    for key, value in wanted.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = value
    return result


original = sys.stdin.read()
current = json.loads(strip_jsonc(original)) if original.strip() else ([] if MODE == 'keybindings' else {})
if MODE == 'keybindings':
    proposed = list(current) + [b for b in WANTED if b not in current]
else:
    proposed = current
    for layer in WANTED:
        proposed = merge(proposed, layer)
if proposed == current and original.strip():
    sys.stdout.write(original)
else:
    sys.stdout.write(json.dumps(proposed, indent=4, ensure_ascii=False) + '\n')
