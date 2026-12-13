"""The account site and the extension (deploy_check.py, TabSentry#578, #584): only
TabSidecar's store IDs are named, only the hand-over script talks to the extension, and
every page's first script is the hand-over tag."""
import re

from deploy_scripts import HANDOVER_FILE, HANDOVER_FIRST, keeping_problems

# TabSidecar's IDs in the browsers' stores, the only ones the account site may talk to:
# the Chrome Web Store's, its only store. A listing in another store (Edge Add-ons) adds
# its ID here and in account-handover.js.
STORE_EXTENSION_IDS = ('fcgiclcbpjeccamoihlbhcihommdfame',)
# An extension ID: 32 letters a to p, standing alone.
EXTENSION_ID = re.compile(r'(?<![A-Za-z0-9_-])[a-p]{32}(?![A-Za-z0-9_-])')
# The hand-over script (TabSentry#578), the only account site file that talks to the
# extension, and its list of the IDs it talks to, as the source writes it.
EXTENSION_IDS_LIST = re.compile(r'\bconst\s+EXTENSION_IDS\s*=\s*\[([^\]]*)\]')
QUOTED = re.compile(r"""'([^'\\]*)'|"([^"\\]*)\"""")
# Talking to the extension, however it is written: any use of the runtime API
# (chrome.runtime, chrome?.runtime, chrome['runtime'], api.runtime after an alias), and
# sendMessage by name (destructured, or as a string key). Words in a page's text don't
# match: "runtime" must follow a dot or be a quoted key.
EXTENSION_API = re.compile(r'''(?:\?\.|\.)runtime\b|\[\s*['"`]runtime['"`]\s*\]|\bsendMessage\b''')


def extension_id_problems(path, text, test_ids):
    """The extension IDs in one account site file that aren't TabSidecar's store IDs."""
    allowed = set(STORE_EXTENSION_IDS) | set(test_ids)
    found = sorted(set(EXTENSION_ID.findall(text)) - allowed)
    return [f'{path}: names the extension ID {found_id}, not one of TabSidecar\'s store IDs' for found_id in found]


def extension_list_problems(text, test_ids):
    """The hand-over script's EXTENSION_IDS, unless it is one list of exactly the store IDs
    (and test_ids), each quoted: the ID scan can't see one built some other way."""
    lists = EXTENSION_IDS_LIST.findall(text)
    if len(lists) != 1:
        return [f'{HANDOVER_FILE}: has {len(lists)} "const EXTENSION_IDS = [...]" lists, wanted exactly one']
    ids = {single or double for single, double in QUOTED.findall(lists[0])}
    unquoted = QUOTED.sub('', lists[0]).replace(',', '').strip()
    wanted = set(STORE_EXTENSION_IDS) | set(test_ids)
    if unquoted or ids != wanted:
        return [f'{HANDOVER_FILE}: EXTENSION_IDS is [{lists[0].strip()}], wanted the quoted IDs {", ".join(sorted(wanted))}']
    return []


def account_file_problems(path, text, test_ids):
    """One account site file: the extension IDs it names, whether it talks to the extension
    though it isn't the hand-over script, and for a page whether that script runs first."""
    problems = extension_id_problems(path, text, test_ids)
    if path == HANDOVER_FILE:
        return problems + extension_list_problems(text, test_ids)
    problems += keeping_problems(path, text)
    if EXTENSION_API.search(text):
        problems.append(f'{path}: talks to the extension (the runtime API or sendMessage); only {HANDOVER_FILE} may')
    if path.endswith('.html') and not HANDOVER_FIRST.match(text):
        problems.append(f'{path}: its first script must be account-handover.js, as <script src="/assets/account-handover.js?v=N"></script> '
                        'with only <html>, <head>, <meta>, comments, <noscript> and <template> before it, '
                        'so the code leaves the address before any other script runs')
    return problems
