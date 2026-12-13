"""The headers Pages sends (_headers, merged as Pages merges them) and what every page's
must say (deploy_check.py, TabSentry#554, #584)."""
import re

from deploy_scripts import TURNSTILE_ORIGIN

HSTS_MIN_AGE = 300  # seconds: the first deploy's value (docs: the move checklist)
SITE_POLICY = {
    'default-src': "'self'",
    'script-src': "'self'",
    'object-src': "'none'",
    'base-uri': "'none'",
}
FRAME_ANCESTORS_SITE = ("'self'", "'none'")
ACCOUNT_POLICY = dict(SITE_POLICY, **{'form-action': "'none'", 'frame-ancestors': "'none'"})
SITE_REFERRER = ('strict-origin-when-cross-origin', 'strict-origin', 'same-origin', 'no-referrer')
FEATURES_OFF = ('camera=()', 'microphone=()', 'geolocation=()')
# What Pages sends on every answer before _headers applies (its attachHeaders).
PAGES_DEFAULTS = {'access-control-allow-origin': '*'}
CSP_META = re.compile(r'''<meta\s+http-equiv=["']?Content-Security-Policy["']?\s+content="([^"]*)"''', re.I)


def read_rules(text):
    """_headers as a list of (path pattern, {name: value} set, [names] unset), in file
    order. Refuses what this check can't evaluate as Pages does (placeholders, other hosts)."""
    rules, problems = [], []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line[0].isspace():
            if not line.startswith('/') or ':' in line:
                problems.append(f'_headers line {number}: "{line}" is not a path this check reads (a /path, * allowed)')
            if any(rule[0] == line.strip() for rule in rules):
                problems.append(f'_headers line {number}: "{line.strip()}" has a rule already; Pages keys rules by path')
            rules.append((line.strip(), {}, []))
            continue
        if not rules:
            problems.append(f'_headers line {number}: a header before any path')
            continue
        entry = line.strip()
        if entry.startswith('!'):
            rules[-1][2].append(entry[1:].strip().lower())
        elif ':' in entry:
            name, value = entry.split(':', 1)
            rules[-1][1][name.strip().lower()] = value.strip()
        else:
            problems.append(f'_headers line {number}: "{entry}" is not "Name: value" or "! Name"')
    return rules, problems


def matches(pattern, path):
    regex = '^' + '.*'.join(re.escape(part) for part in pattern.split('*')) + '$'
    return re.match(regex, path) is not None


def headers_for(rules, path, not_found=False):
    """The headers Pages sends on a path, and the names more than one rule set (which Pages
    joins with a comma). Mirrors Pages' attachHeaders: its defaults, then matching rules in
    file order, each removing its "! Name" headers, then setting its own (appending to one
    already set); on a 404 answer it removes Cache-Control."""
    headers, set_once, twice = dict(PAGES_DEFAULTS), set(), set()
    for pattern, set_headers, unset in rules:
        if not matches(pattern, path):
            continue
        for name in unset:
            headers.pop(name, None)
        for name, value in set_headers.items():
            if name in set_once and name in headers:
                headers[name] += ', ' + value
                twice.add(name)
            else:
                headers[name] = value
                set_once.add(name)
    if not_found:
        headers.pop('cache-control', None)
    return headers, twice


def policy(value):
    """A CSP header as {directive: sources}."""
    directives = (d.strip().split(None, 1) for d in value.split(';') if d.strip())
    return {d[0].lower(): (d[1] if len(d) > 1 else '') for d in directives}


def connect_problems(csp):
    loose = [s for s in csp.get('connect-src', '').split() if s != "'self'" and not re.match(r'^https://[a-z0-9.-]+$', s, re.I)]
    return [f'CSP connect-src allows {" ".join(loose)}; only \'self\' and https origins'] if loose else []


def page_problems(headers, twice, account, not_found=False, turnstile=False):
    """What one page's headers lack, as Pages would send them (not_found: a 404 answer;
    turnstile: an account page that loads Turnstile)."""
    problems = [f'{name} is set by more than one rule' for name in sorted(twice)]
    hsts = headers.get('strict-transport-security', '')
    age = re.search(r'max-age=(\d+)', hsts)
    if not age or int(age.group(1)) < HSTS_MIN_AGE or 'includesubdomains' not in hsts.lower():
        problems.append(f'HSTS is "{hsts}", wanted max-age of at least {HSTS_MIN_AGE} and includeSubDomains')
    if 'preload' in hsts.lower():
        problems.append('HSTS has preload, not wanted yet')
    if headers.get('x-content-type-options', '').lower() != 'nosniff':
        problems.append('no X-Content-Type-Options: nosniff')
    features = headers.get('permissions-policy', '').replace(' ', '')
    problems += [f'Permissions-Policy lacks {f}' for f in FEATURES_OFF if f not in features]
    csp_header = headers.get('content-security-policy', '')
    if not csp_header:
        return problems + ['no Content-Security-Policy']
    csp = policy(csp_header)
    wanted = ACCOUNT_POLICY if account else SITE_POLICY
    if account:
        wanted = account_policy(turnstile)
    for name, value in wanted.items():
        if csp.get(name) != value:
            problems.append(f'CSP {name} is "{csp.get(name, "missing")}", wanted "{value}"')
    if account and not turnstile and 'frame-src' in csp:
        problems.append(f'CSP frame-src is "{csp["frame-src"]}" on a page that loads no Turnstile, wanted none')
    if not account and csp.get('frame-ancestors') not in FRAME_ANCESTORS_SITE:
        problems.append(f'CSP frame-ancestors is "{csp.get("frame-ancestors", "missing")}", wanted one of {", ".join(FRAME_ANCESTORS_SITE)}')
    problems += connect_problems(csp)
    referrer = headers.get('referrer-policy', '')
    if account:
        if referrer != 'no-referrer':
            problems.append(f'Referrer-Policy is "{referrer}", wanted "no-referrer"')
        if not not_found and 'no-store' not in headers.get('cache-control', '').lower():
            problems.append(f'Cache-Control is "{headers.get("cache-control", "")}", wanted no-store')
        if 'access-control-allow-origin' in headers:
            problems.append(f'Access-Control-Allow-Origin is "{headers["access-control-allow-origin"]}", wanted none ("! Access-Control-Allow-Origin")')
    elif referrer not in SITE_REFERRER:
        problems.append(f'Referrer-Policy is "{referrer}", wanted one of {", ".join(SITE_REFERRER)}')
    return problems


def account_policy(turnstile):
    """ACCOUNT_POLICY, with Turnstile's origin in script-src and frame-src for a page
    that loads it."""
    if not turnstile:
        return ACCOUNT_POLICY
    return dict(ACCOUNT_POLICY, **{'script-src': f"'self' {TURNSTILE_ORIGIN}", 'frame-src': TURNSTILE_ORIGIN})


def meta_problems(path, text, header_csp):
    """A page's CSP meta tag, unless it says what its header says (frame-ancestors aside)."""
    metas = CSP_META.findall(text)
    if not metas:
        return []
    wanted = {name: value for name, value in policy(header_csp).items() if name != 'frame-ancestors'}
    if len(metas) > 1 or policy(metas[0]) != wanted:
        return [f'{path}: its CSP meta tag says "{"; ".join(metas)}", not what its header says']
    return []
