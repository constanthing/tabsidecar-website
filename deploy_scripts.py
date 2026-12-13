"""The account pages' scripts and where they start (deploy_check.py, TabSentry#578, #579,
#580, #584): the hand-over script runs first, only the site's own files and Turnstile's
script run, nothing keeps anything or refreshes a session, a hand-over page never signs
the session out, and only the delete page names the account deletion."""
import re

# An account page's start: what may come before the hand-over tag, which must follow.
# Anything else there (another script, defer or async, a <title>, <style> or attribute
# the tag could hide in, which would keep it from running first) is refused. Comments,
# <noscript> and <template> (none nested) never run, so they may hold anything. Each part
# ends where the browser ends it (a comment at its first --> or --!>), and only one way
# of reading the start fits, so a page that fails is refused at once.
PAGE_START_PARTS = [
    r'<!doctype html>',
    r'<!--(?:-?>|(?:(?!--!?>).)*--!?>)',
    r'<noscript\b[^>]*>(?:(?!<noscript\b|</noscript\b).)*</noscript\s*>',
    r'<template\b[^>]*>(?:(?!<template\b|</template\b).)*</template\s*>',
    r'</?(?:html|head|meta)(?:\s+[a-z-]+(?:="[^"<>]*")?)*\s*/?>',
]
HANDOVER_TAG = r'<script src="/assets/account-handover\.js\?v=\d+"></script>'
# Cloudflare Turnstile (TabSentry#579): the one script an account page may load from
# elsewhere, exactly this tag's src, and the origin its CSP then allows.
TURNSTILE_ORIGIN = 'https://challenges.cloudflare.com'
TURNSTILE_SCRIPT = f'{TURNSTILE_ORIGIN}/turnstile/v0/api.js?render=explicit'
# An account page's scripts: every <script> tag, and the srcs it may have (a file of the
# site's own, from the root or the page, with its build version).
SCRIPT_TAG = re.compile(r'<script\b[^>]*>', re.I)
SCRIPT_SRC = re.compile(r'''\ssrc\s*=\s*["']([^"']*)["']''', re.I)
OWN_SCRIPT = re.compile(r'/?(assets/[\w.-]+\.js)\?v=\d+')
INLINE_HANDLER = re.compile(r'<[^>]+\son[a-z]+\s*=', re.I)
SCRIPT_URL = re.compile(r'''(?:href|src|action|formaction)\s*=\s*["']?\s*javascript:''', re.I)
# What would keep something on the device, or refresh the shared session.
STORAGE = re.compile(r'\b(?:localStorage|sessionStorage|indexedDB)\b|\bdocument\s*\.\s*cookie\b|\bcaches\s*\.')
REFRESH = re.compile(r'grant_type=refresh_token|\brefreshSession\b')
CREATE_CLIENT = re.compile(r'\bcreateClient\s*\(')
CLIENT_SETTINGS = ('persistSession', 'autoRefreshToken', 'detectSessionInUrl')
# On a page that hands a session over: a sign-out of it.
HANDS_OVER = re.compile(r'\bhandOver\b')
SIGN_OUT = re.compile(r'(?<![\w$])signOut\s*\(|/logout(?!\?scope=others(?![\w&=]))')
# Deleting the account (TabSentry#580): only the delete page's scripts may name it, so a
# bug or a stray script on any other account page can't reach it.
DELETES_ACCOUNT = re.compile(r'\bdelete_my_account\b')
DELETE_PAGE = 'delete-account.html'
HANDOVER_FIRST = re.compile(rf'(?i:\s*(?:{"|".join(PAGE_START_PARTS)}))*\s*{HANDOVER_TAG}', re.S)
# The hand-over script (TabSentry#578), the only account site file that talks to the
# extension.
HANDOVER_FILE = 'assets/account-handover.js'


def loads_turnstile(text):
    return any(SCRIPT_SRC.search(tag) and SCRIPT_SRC.search(tag).group(1) == TURNSTILE_SCRIPT
               for tag in SCRIPT_TAG.findall(text))


def script_problems(path, text, files):
    """An account page's scripts that aren't the site's own published files or Turnstile's,
    and anything that runs script inline."""
    problems = []
    for tag in SCRIPT_TAG.findall(text):
        src = SCRIPT_SRC.search(tag)
        if not src:
            problems.append(f'{path}: an inline <script>; an account page runs only files')
            continue
        own = OWN_SCRIPT.fullmatch(src.group(1))
        if src.group(1) != TURNSTILE_SCRIPT and not (own and own.group(1) in files):
            problems.append(f'{path}: loads the script "{src.group(1)}", neither a published assets/ file (?v=N) nor {TURNSTILE_SCRIPT}')
    if INLINE_HANDLER.search(text):
        problems.append(f'{path}: an inline event handler attribute (on...=)')
    if SCRIPT_URL.search(text):
        problems.append(f'{path}: a javascript: address')
    return problems


def keeping_problems(path, text):
    """An account site file that keeps something or refreshes a session."""
    problems = []
    if STORAGE.search(text):
        problems.append(f'{path}: uses storage ({STORAGE.search(text).group(0)}); an account page keeps nothing')
    if REFRESH.search(text):
        problems.append(f'{path}: refreshes a session ({REFRESH.search(text).group(0)}); TabSidecar refreshes the shared session')
    for call in CREATE_CLIENT.finditer(text):
        settings = text[call.end():call.end() + 600]
        unset = [name for name in CLIENT_SETTINGS if not re.search(rf'\b{name}\s*:\s*false\b', settings)]
        if unset:
            problems.append(f'{path}: createClient without {", ".join(unset)} false')
    return problems


def handover_problems(path, scripts):
    """A page that hands a session over (scripts: {path: text} of the page and its own
    scripts, the hand-over script aside) and signs a session out."""
    if not any(HANDS_OVER.search(text) for text in scripts.values()):
        return []
    return [f'{path}: hands a session to TabSidecar, and {name} signs out ({SIGN_OUT.search(text).group(0)}); '
            'only /logout?scope=others before the hand-over'
            for name, text in sorted(scripts.items()) if SIGN_OUT.search(text)]


def delete_problems(path, scripts):
    """A page other than the delete page whose own text or scripts name the account
    deletion (scripts: {path: text})."""
    if path == DELETE_PAGE:
        return []
    return [f'{path}: {name} names delete_my_account; only {DELETE_PAGE} may'
            for name, text in sorted(scripts.items()) if DELETES_ACCOUNT.search(text)]


def account_page_problems(path, text, read, files):
    """An account page's scripts, on a hand-over page its sign-outs, and the account
    deletion anywhere but the delete page."""
    problems = script_problems(path, text, files)
    scripts = {path: text}
    for tag in SCRIPT_TAG.findall(text):
        src = SCRIPT_SRC.search(tag)
        own = src and OWN_SCRIPT.fullmatch(src.group(1))
        if own and own.group(1) in files and own.group(1) != HANDOVER_FILE:
            scripts[own.group(1)] = read(own.group(1)) or ''
    return problems + handover_problems(path, scripts) + delete_problems(path, scripts)
