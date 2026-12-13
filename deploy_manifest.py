"""What publish.txt publishes: reading it, the addresses a page answers at, and staging
exactly those files (the allow-list part of deploy_check.py, TabSentry#554, #584)."""
import shutil
import sys

MANIFEST = 'publish.txt'
HEADERS_FILE = '_headers'
REDIRECTS_FILE = '_redirects'
ACCOUNT_MARK = 'account'
# An address no page has: the 404 page's headers are those Pages sends there.
UNKNOWN_PATH = '/no-such-page-554'


def page_paths(name):
    """The addresses Pages answers a page at: /x.html redirects to /x, both carry headers."""
    stem = name[:-len('.html')]
    paths = [f'/{name}', f'/{stem}']
    if name == 'index.html':
        paths = ['/', '/index.html']
    if name == '404.html':
        paths.append(UNKNOWN_PATH)
    return paths


def read_manifest(text):
    """publish.txt as {path: marked account}, and its problems."""
    files, problems = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split('#', 1)[0].split()
        if not words:
            continue
        path, marks = words[0], words[1:]
        parts = path.split('/')
        if path.startswith('/') or any(p in ('', '..') or p.startswith('.') for p in parts):
            problems.append(f'publish.txt line {number}: "{path}" is not a plain path inside the site')
        elif marks not in ([], [ACCOUNT_MARK]):
            problems.append(f'publish.txt line {number}: unknown mark "{" ".join(marks)}"')
        files[path] = bool(marks)
    return files, problems


def disk_reader(root):
    def read(path):
        file = root / path
        return file.read_text(encoding='utf-8', errors='replace') if file.is_file() else None
    return read


def stage(root, out):
    files, _ = read_manifest(disk_reader(root)(MANIFEST))
    if out.exists() and any(out.iterdir()):
        sys.exit(f'{out} is not empty; stage into a new folder.')
    for path in files:
        target = out / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / path, target)
    print(f'Staged {len(files)} files into {out}.')
