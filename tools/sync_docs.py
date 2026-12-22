#!/usr/bin/env python3
"""Keep the developer guides (docs/dev/) in step with the BASIC source.

    python3 tools/sync_docs.py           # update docs/dev/ in place
    python3 tools/sync_docs.py --check   # change nothing; exit 1 if out of date

The guides quote the source. This tool refreshes, from src/:

  * every ```basic block whose first line is "SUB Name" or "FUNCTION Name"
    (replaced by that routine as it is now, from SUB/FUNCTION to END);
  * every ```basic block that is a whole module (its second line is the
    module's "' name.bas - ..." header);
  * the API reference table in docs/dev/dbapp/Library-and-API.md (built
    from the routines and comments of src/dbapi.bas, grouped by its
    "' ---- section ----" headings);
  * the line counts in docs/dev/dbapp/Home.md, docs/dev/dbapp/Architecture.md
    and docs/dev/almanac/Home.md.

Other code blocks are left alone: illustrations written for the page, and
blocks quoting the merged library's renamed z_ locals.
It then checks every relative link and #anchor in all Markdown files.
It reports a quoted routine that no longer exists, and broken links, as
errors: those need a human to rewrite the text around them.
"""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC, DIST, DOCS = (os.path.join(ROOT, d) for d in ('src', 'dist', os.path.join('docs', 'dev')))
ROUTINE = re.compile(r'^(SUB|FUNCTION)\s+([A-Za-z_][A-Za-z0-9_.]*[$%!]?)')


def read(p):
    return open(p).read()


def lines(p):
    return read(p).count('\n')


def routines():
    """name -> source text of the routine, from every module in src/."""
    R = {}
    for f in sorted(os.listdir(SRC)):
        if not f.endswith('.bas'):
            continue
        L = read(os.path.join(SRC, f)).split('\n')
        for i, l in enumerate(L):
            m = ROUTINE.match(l)
            if m:
                for j in range(i, len(L)):
                    if re.match(r'^END\s+' + m.group(1) + r'\b', L[j]):
                        R[m.group(2)] = '\n'.join(L[i:j + 1])
                        break
    return R


def sync_blocks(text, R, page, errors):
    def repl(m):
        body = m.group(1)
        first = body.split('\n', 1)[0]
        r = ROUTINE.match(first)
        if r and 'z_' in first:             # shows the merged library's renamed
            return m.group(0)               # locals on purpose: leave it
        if r:
            if r.group(2) not in R:
                errors.append(f'{page}: quotes {r.group(2)}, which is no longer in src/')
                return m.group(0)
            return '```basic\n' + R[r.group(2)] + '\n```'
        second = (body.split('\n') + ['', ''])[1]
        f = re.match(r"^' ([a-z0-9_]+\.bas) - ", second)
        if f and os.path.exists(os.path.join(SRC, f.group(1))):
            return '```basic\n' + read(os.path.join(SRC, f.group(1))).rstrip('\n') + '\n```'
        return m.group(0)
    return re.sub(r'```basic\n(.*?)\n```', repl, text, flags=re.S)


def api_table():
    L = read(os.path.join(SRC, 'dbapi.bas')).split('\n')
    out, open_table = [], False
    for i, l in enumerate(L):
        m = re.match(r"^' -+ (.+?) -+$", l)
        if m:
            t = m.group(1)
            out.append(f'\n### {t[0].upper() + t[1:]}\n\n| Routine | Description |\n|---|---|')
            open_table = True
        elif ROUTINE.match(l):
            if not open_table:              # routines before the first heading
                out.append('### Errors and results\n\n| Routine | Description |\n|---|---|')
                open_table = True
            c, j = [], i - 1
            while j >= 0 and L[j].startswith("'") and not re.match(r"^' -+ ", L[j]) \
                    and not L[j].startswith("' ==="):
                c.insert(0, L[j][1:].strip()); j -= 1
            sig = l.split(None, 1)[1]
            kind = '*(SUB)* ' if l.startswith('SUB') else ''
            desc = ' '.join(c).replace('|', '\\|') or '—'
            out.append(f'| `{sig}` | {kind}{desc} |')
    return '\n'.join(out).strip()


def sync_api(text):
    a = text.find('Generated from the routines and comments in `dbapi.bas`')
    b = text.find('## Rules for programs using the library')
    if a < 0 or b < 0:
        return text
    a = text.index('\n\n', a) + 2
    return text[:a] + api_table() + '\n\n' + text[b:]


def sync_counts(page, text):
    if page == os.path.join('dbapp', 'Home.md'):
        def r(m):
            p = os.path.join(SRC, m.group(2))
            return m.group(1) + str(lines(p)) + m.group(3) if os.path.exists(p) else m.group(0)
        text = re.sub(r'(?m)^(\| `([a-z_]+\.bas)` \| [^|\n]*\| )\d+( \|)', r, text)
    if page == os.path.join('dbapp', 'Architecture.md'):
        def r(m):
            p = os.path.join(DIST, m.group(2))
            return m.group(1) + str(lines(p)) + m.group(3) if os.path.exists(p) else m.group(0)
        text = re.sub(r'(?m)^(\| `([a-z_]+\.bas)` \| .* \| )\d+( \|)$', r, text)
    if page == os.path.join('almanac', 'Home.md'):
        text = re.sub(r'(`almanac\.bas`, )\d+( lines)',
                      lambda m: m.group(1) + str(lines(os.path.join(SRC, 'almanac.bas'))) + m.group(2), text)
    return text


def check_links(errors):
    def slug(h):
        return re.sub(r'[^\w\- ]', '', h.strip().lower()).replace(' ', '-')
    strip_code = lambda t: re.sub(r'```.*?```', '', t, flags=re.S)
    pages = []
    for d, _, fs in os.walk(ROOT):
        pages += [os.path.normpath(os.path.join(d, f)) for f in fs if f.endswith('.md')]
    anchors = {p: {slug(h) for h in re.findall(r'^#+ (.+)$', strip_code(read(p)), re.M)} for p in pages}
    n = 0
    for p in pages:
        for _, link in re.findall(r'\[([^\]]+)\]\(([^)\s]+)\)', strip_code(read(p))):
            if re.match(r'[a-z]+:', link):
                continue
            n += 1
            path, _, anc = link.partition('#')
            tgt = os.path.normpath(os.path.join(os.path.dirname(p), path)) if path else p
            if not os.path.exists(tgt):
                errors.append(f'{os.path.relpath(p, ROOT)}: broken link {link}')
            elif anc and anc not in anchors.get(tgt, set()):
                errors.append(f'{os.path.relpath(p, ROOT)}: no section #{anc} in {os.path.relpath(tgt, ROOT)}')
    return n


def main():
    check = '--check' in sys.argv[1:]
    R, errors, changed = routines(), [], []
    for d, _, fs in os.walk(DOCS):
        for f in sorted(fs):
            if not f.endswith('.md'):
                continue
            p = os.path.join(d, f)
            page = os.path.relpath(p, DOCS)
            old = read(p)
            new = sync_counts(page, sync_blocks(old, R, page, errors))
            if page == os.path.join('dbapp', 'Library-and-API.md'):
                new = sync_api(new)
            if new != old:
                changed.append(page)
                if not check:
                    open(p, 'w').write(new)
    n = check_links(errors)
    verb = 'out of date' if check else 'updated'
    print(f"{len(changed)} page(s) {verb}" + (': ' + ', '.join(changed) if changed else ''))
    print(f'{n} links checked')
    for e in errors:
        print('ERROR', e)
    return 1 if errors or (check and changed) else 0


if __name__ == '__main__':
    sys.exit(main())
