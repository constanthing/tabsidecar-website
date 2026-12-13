"""tabsidecar.com's _redirects (deploy_check.py, TabSentry#186, #584): the old account page
addresses that go to the account site, and what a rule may be."""
import re

from deploy_manifest import MANIFEST, REDIRECTS_FILE, page_paths

# The old tabsidecar.com account pages' addresses (TabSentry#186), with and without
# .html and a trailing slash, and where each now answers. Links in emails sent before
# TabSentry#578, and older TabSidecar versions' resets, still open them.
ACCOUNT_ORIGIN = 'https://account.tabsidecar.com'
REQUIRED_REDIRECTS = {f'/{page}{ending}': f'{ACCOUNT_ORIGIN}/{page}'
                      for page in ('reset-password', 'email-confirmed') for ending in ('', '.html', '/')}
REDIRECT_STATUS = 302
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
PLAIN_SOURCE = re.compile(r'/[A-Za-z0-9._/-]*')
ACCOUNT_DESTINATION = re.compile(re.escape(ACCOUNT_ORIGIN) + r'/[A-Za-z0-9._/-]*')


def read_redirects(text):
    """_redirects as {source: (destination, status)}, and its problems."""
    rules, problems = {}, []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split()
        if not words or words[0].startswith('#'):
            continue
        if len(words) not in (2, 3):
            problems.append(f'_redirects line {number}: "{line.strip()}" is not "source destination [status]"')
            continue
        source, destination = words[0], words[1]
        status = words[2] if len(words) == 3 else str(REDIRECT_STATUS)
        if not PLAIN_SOURCE.fullmatch(source):
            problems.append(f'_redirects line {number}: "{source}" is not a plain path (no splat, placeholder, query or fragment)')
        if not ACCOUNT_DESTINATION.fullmatch(destination):
            problems.append(f'_redirects line {number}: "{destination}" is not a page on {ACCOUNT_ORIGIN} without a query or fragment')
        if not status.isdigit() or int(status) not in REDIRECT_STATUSES:
            problems.append(f'_redirects line {number}: status "{status}" is not a redirect ({", ".join(map(str, REDIRECT_STATUSES))})')
        if source in rules:
            problems.append(f'_redirects line {number}: "{source}" has a rule already; the first one wins')
            continue
        rules[source] = (destination, int(status) if status.isdigit() else status)
    return rules, problems


def redirect_problems(site, read, files):
    """The site's _redirects: required on the main site with REQUIRED_REDIRECTS, refused on
    the account site, and no published page at an address it redirects."""
    if site == 'account':
        return [f'the account site publishes {REDIRECTS_FILE}; it has no redirects'] if REDIRECTS_FILE in files else []
    text = read(REDIRECTS_FILE)
    if REDIRECTS_FILE not in files or text is None:
        return [f'{MANIFEST} does not publish {REDIRECTS_FILE}, so the old account page addresses answer 404']
    rules, problems = read_redirects(text)
    for source, destination in REQUIRED_REDIRECTS.items():
        found = rules.get(source, (None,))[0]
        if found != destination:
            problems.append(f'{REDIRECTS_FILE}: {source} goes to {found or "nowhere"}, wanted {destination}')
    pages = {address: path for path in files if path.endswith('.html') for address in page_paths(path)}
    problems += [f'{REDIRECTS_FILE}: {source} redirects, and {pages[source]} is published there'
                 for source in rules if source in pages]
    return problems
