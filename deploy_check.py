"""Check a built TabSidecar site, then stage exactly what Cloudflare Pages publishes (TabSentry#554).

    python3 deploy_check.py main <out>      tabsidecar.com: the folder this file is in
    python3 deploy_check.py account <out>   account.tabsidecar.com: its account/ folder
    python3 deploy_check.py main --check    check only, stage nothing
    python3 deploy_check.py main --headers /a /b ...   the headers Pages would send on
                                            each path, as JSON (website-check.mjs serves them)
    python3 deploy_check.py main --redirects   the _redirects rules, as JSON
                                            {source: [destination, status]}

Each Cloudflare Pages project runs this as its build command and publishes <out>, so a
site that fails a check is never deployed. build_site.py (TabSentry/website) copies this
file into the website repo and runs the same checks before it writes anything.

The checks, on the headers Pages will send (_headers, merged as Pages merges them):
  - every page: HSTS (max-age of at least HSTS_MIN_AGE, includeSubDomains, no preload),
    X-Content-Type-Options: nosniff, a Referrer-Policy, a Permissions-Policy with the
    camera, microphone and geolocation off, and a CSP with SITE_POLICY;
  - every account page (all pages of the account site; on the main site the pages
    publish.txt marks "account", and any page with a password field, a CSP meta tag or
    the account pages' script): ACCOUNT_POLICY (frame-ancestors 'none' among it),
    Cache-Control: no-store (except on a 404 answer, where Pages removes it),
    Referrer-Policy: no-referrer, and no Access-Control-Allow-Origin (Pages sends "*"
    unless _headers removes it). A page that looks like an account page and isn't
    marked is refused;
  - no header set twice for a page (Pages would join the values with a comma), and no
    path with two rules;
  - the account site names no extension ID but TabSidecar's store IDs (STORE_EXTENSION_IDS,
    TabSentry#578): its pages hand a signed-in session to the ID they name, and an
    unpacked extension's ID comes from its folder path, so anyone can make one. An
    unpacked extension can also claim any ID, the store's included, through its
    manifest's "key" (this needs Developer mode): the list stops the site talking to an
    unknown ID, not a Developer-mode copy that claims the store's;
  - on the account site, the hand-over script's EXTENSION_IDS is exactly those IDs, no
    other file calls runtime.sendMessage or runtime.connect, and every page's first
    script is the plain hand-over tag (HANDOVER_TAG), with only <html>, <head>, <meta>,
    comments, <noscript> and <template> before it: it takes the one-time code out of the
    address before any other script can read it;
  - every account page's scripts (TabSentry#579): each a <script src> of a file the site
    publishes under assets/ (with ?v=N), or exactly TURNSTILE_SCRIPT; no inline script,
    event handler attribute or javascript: address. A page that loads Turnstile has its
    origin in script-src and frame-src, exactly; any other account page has neither. A
    page's CSP meta tag says what its header says, frame-ancestors aside (a meta tag
    can't carry it);
  - the account site's pages and scripts keep nothing and never refresh a session: no
    localStorage, sessionStorage, indexedDB, document.cookie or Cache Storage, no
    refresh-token grant or refreshSession, and a supabase-js createClient only with
    persistSession, autoRefreshToken and detectSessionInUrl false. A page that hands a
    session to TabSidecar (its scripts name handOver) never signs it out: no signOut(),
    and /logout only as /logout?scope=others. The page and TabSidecar share that
    session (docs: sign-in-hand-over.md, "The shared session");
  - only the delete page (delete-account.html) and its scripts name delete_my_account
    (TabSentry#580);
  - _redirects (TabSentry#186): the main site publishes one with REQUIRED_REDIRECTS,
    each old account page address to the same page on the account site, and the
    account site publishes none. Every rule is a plain path (no splat, placeholder,
    query or fragment) to a page on ACCOUNT_ORIGIN with no query or fragment of its own,
    so the browser keeps the link's #fragment, where Supabase puts the token; its status
    is a redirect (301, 302, 303, 307 or 308; none is 302), never a 200 rewrite; no
    path has two rules; and no published page answers at a redirected path (Pages
    follows a redirect even where a file matches).
The allow-list: publish.txt names every file the site publishes, and only those are
staged. A listed file that is missing, a dot file and a path outside the site are refused.
"""
import json
import pathlib
import re
import sys

# The checks live in modules beside this file, which the website repo carries (and
# build_site.py copies in) but doesn't publish. No __pycache__ in the website repo.
sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
# build_site.py and the tests read these names from this module.
from deploy_manifest import (  # noqa: E402
    MANIFEST, HEADERS_FILE, REDIRECTS_FILE, ACCOUNT_MARK, UNKNOWN_PATH,
    page_paths, read_manifest, disk_reader, stage,
)
from deploy_scripts import (  # noqa: E402
    HANDOVER_FILE, TURNSTILE_ORIGIN, TURNSTILE_SCRIPT, loads_turnstile, account_page_problems,
)
from deploy_extension import account_file_problems  # noqa: E402
from deploy_headers import read_rules, headers_for, page_problems, meta_problems  # noqa: E402
from deploy_redirects import (  # noqa: E402
    REQUIRED_REDIRECTS, REDIRECT_STATUS, read_redirects, redirect_problems,
)

HERE = pathlib.Path(__file__).resolve().parent
SITES = {'main': HERE, 'account': HERE / 'account'}

# What makes a page an account page, whatever publish.txt says.
ACCOUNT_SIGNS = [
    re.compile(r'<input[^>]*\stype=["\']?password', re.I),
    re.compile(r'http-equiv=["\']?Content-Security-Policy', re.I),
    re.compile(r'account-page\.js'),
]
# A page's link to one of the site's own files under assets/ (from the root or the page).
ASSET_LINK = re.compile(r'''(?:src|href)=["']/?(assets/[^"'?#]+)''', re.I)


def check(site, read, test_ids=()):
    """Every problem with a site, where read(path) gives a file's text (None when missing).
    site is 'main' or 'account'. test_ids: extension IDs a local test build may name
    (build_site.py --test-extension-id); the Pages build command never passes any."""
    manifest, headers_text = read(MANIFEST), read(HEADERS_FILE)
    if manifest is None or headers_text is None:
        return [f'no {MANIFEST} or {HEADERS_FILE}: not a built site']
    files, problems = read_manifest(manifest)
    rules, rule_problems = read_rules(headers_text)
    problems += rule_problems
    if HEADERS_FILE not in files:
        problems.append(f'{MANIFEST} does not list {HEADERS_FILE}')
    for path, marked in files.items():
        text = read(path)
        if text is None:
            problems.append(f'{path}: listed in {MANIFEST} and missing')
            continue
        if site == 'account':
            problems += account_file_problems(path, text, test_ids)
        if not path.endswith('.html'):
            continue
        problems += [f'{path}: links {asset}, which {MANIFEST} does not publish'
                     for asset in sorted(set(ASSET_LINK.findall(text))) if asset not in files]
        looks_account = any(sign.search(text) for sign in ACCOUNT_SIGNS)
        if looks_account and not marked and site == 'main':
            problems.append(f'{path}: an account page (password field, CSP meta tag or account-page.js) that {MANIFEST} does not mark "{ACCOUNT_MARK}"')
        account = marked or looks_account or site == 'account'
        turnstile = account and loads_turnstile(text)
        for address in page_paths(path):
            not_found = address == UNKNOWN_PATH
            headers, twice = headers_for(rules, address, not_found)
            problems += [f'{address}: {p}' for p in page_problems(headers, twice, account, not_found, turnstile)]
            if account:
                problems += [f'{address}: {p}' for p in meta_problems(path, text, headers.get('content-security-policy', ''))]
        if account:
            problems += account_page_problems(path, text, read, files)
    problems += redirect_problems(site, read, files)
    if site == 'account' and '404.html' not in files:
        problems.append('no 404.html: Pages would answer every unknown address with index.html')
    if site == 'account' and HANDOVER_FILE not in files:
        problems.append(f'{MANIFEST} does not list {HANDOVER_FILE}, which every account page loads first')
    return problems


def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in SITES:
        sys.exit(__doc__)
    site, root = args[0], SITES[args[0]]
    if args[1] == '--headers':
        rules, _ = read_rules(disk_reader(root)(HEADERS_FILE) or '')
        print(json.dumps({path: headers_for(rules, path)[0] for path in args[2:]}))
        return
    if args[1] == '--redirects':
        rules, _ = read_redirects(disk_reader(root)(REDIRECTS_FILE) or '')
        print(json.dumps(rules))
        return
    problems = check(site, disk_reader(root))
    if problems:
        sys.exit(f'Refused: the {site} site fails its checks:\n  ' + '\n  '.join(problems))
    print(f'The {site} site passes its checks.')
    if args[1] != '--check':
        stage(root, pathlib.Path(args[1]).resolve())


if __name__ == '__main__':
    main()
